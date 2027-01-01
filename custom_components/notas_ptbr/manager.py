"""Cache, limite diário, contadores e a tradução em si."""

import asyncio
import hashlib
import logging
import time
from typing import Any

from homeassistant.components.ai_task import async_generate_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import translator
from .const import (
    AI_TIMEOUT,
    CACHE_MAX_BYTES,
    CACHE_MAX_ITEMS,
    CONF_AI_TASK,
    CONF_DAILY_LIMIT,
    CONF_SHOW_ORIGINAL,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_SHOW_ORIGINAL,
    DIALOG_TIMEOUT,
    DOMAIN,
    FAILURE_COOLDOWN,
    HEADER_TRANSLATED,
    ISSUE_NO_AI_TASK,
    LANGUAGE,
    MAX_NOTE_CHARS,
    NOTICE_FAILED,
    NOTICE_LIMIT,
    NOTICE_PENDING,
    NOTICE_TOO_LONG,
    ORIGINAL_SUMMARY,
    PROMPT_VERSION,
    SIGNAL_STATS,
    STORAGE_KEY,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)


class DailyLimitReached(Exception):
    """O limite diário de chamadas não permite traduzir esta nota."""


def get_option(entry: ConfigEntry, key: str, default: Any = None) -> Any:
    """Opção do usuário, com o valor da configuração inicial como reserva."""
    return entry.options.get(key, entry.data.get(key, default))


class Manager:
    """Estado da integração."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        # A ordem do dicionário é a ordem de uso: o primeiro é o mais antigo.
        self._cache: dict[str, str] = {}
        self._stats: dict[str, Any] = {}
        self._inflight: dict[str, asyncio.Task[str]] = {}
        self._failures: dict[str, float] = {}
        self._closed = False
        # A tradução está instalada no websocket (ver websocket.py).
        self.installed = False

    @property
    def ai_task_entity_id(self) -> str:
        return get_option(self.entry, CONF_AI_TASK)

    @property
    def daily_limit(self) -> int:
        return int(get_option(self.entry, CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT))

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self._cache = dict(data.get("cache", []))
        self._stats = data.get("stats", {})
        self._roll()

    async def async_save(self) -> None:
        await self._store.async_save(self._data())

    async def async_close(self) -> None:
        """Para as traduções e grava uma última vez.

        Depois disso nada mais é agendado: uma gravação atrasada recriaria o
        arquivo de uma integração removida ou passaria por cima da recarregada.
        """
        self._closed = True
        tasks = list(self._inflight.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
        await self.async_save()

    def _data(self) -> dict[str, Any]:
        # Lista de pares para a ordem de uso sobreviver à gravação em JSON.
        return {"cache": list(self._cache.items()), "stats": self._stats}

    @callback
    def _changed(self) -> None:
        if self._closed:
            return
        self._store.async_delay_save(self._data, 10)
        async_dispatcher_send(self.hass, SIGNAL_STATS)

    def _roll(self) -> None:
        """Zera os contadores quando muda o dia ou o mês."""
        today = dt_util.now().date().isoformat()
        if self._stats.get("month") != today[:7]:
            self._stats.update(month=today[:7], translations=0, failures=0, chars=0)
        if self._stats.get("day") != today:
            self._stats.update(day=today, calls=0)

    def stat(self, key: str) -> int:
        self._roll()
        return self._stats[key]

    async def async_clear_cache(self) -> None:
        self._cache.clear()
        self._failures.clear()
        await self.async_save()

    def _key(self, text: str) -> str:
        raw = "\0".join((text, LANGUAGE, self.ai_task_entity_id, str(PROMPT_VERSION)))
        return hashlib.sha256(raw.encode()).hexdigest()

    def _put(self, key: str, value: str) -> None:
        self._cache.pop(key, None)
        self._cache[key] = value
        size = sum(len(item.encode()) for item in self._cache.values())
        while self._cache and (
            len(self._cache) > CACHE_MAX_ITEMS or size > CACHE_MAX_BYTES
        ):
            size -= len(self._cache.pop(next(iter(self._cache))).encode())

    @callback
    def async_check_ai_task(self) -> bool:
        """Confere se o AI Task escolhido existe e abre ou fecha o aviso."""
        state = self.hass.states.get(self.ai_task_entity_id)
        if state is not None and state.state != "unavailable":
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_NO_AI_TASK)
            return True
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_NO_AI_TASK,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_NO_AI_TASK,
            translation_placeholders={"entity_id": self.ai_task_entity_id},
        )
        return False

    async def _async_run(
        self, key: str, blocks: list[tuple[str, str, str | None]]
    ) -> str:
        """Traduz o que falta, um bloco por vez. As chamadas já estão reservadas.

        Cada item é (bloco, chave do bloco, tradução já guardada ou None).
        """
        made = 0
        reserved = sum(1 for *_, cached in blocks if cached is None)
        try:
            translated: list[str] = []
            for block, block_key, cached in blocks:
                if cached is not None:
                    translated.append(cached)
                    continue
                made += 1
                self._stats["chars"] += len(block)
                async with asyncio.timeout(AI_TIMEOUT):
                    result = await async_generate_data(
                        self.hass,
                        task_name=DOMAIN,
                        entity_id=self.ai_task_entity_id,
                        instructions=translator.build_instructions(block),
                    )
                translated.append(translator.validate(block, result.data))
                # Se um bloco adiante falhar, este não é pago de novo.
                if len(blocks) > 1:
                    self._put(block_key, translated[-1])
        except Exception as err:
            self._failures[key] = time.monotonic()
            self._stats["failures"] += 1
            # Só o tipo e o motivo da validação: a mensagem do provedor pode
            # trazer o texto enviado ou dados da conta.
            reason = err if isinstance(err, translator.InvalidTranslation) else ""
            _LOGGER.warning("Falha ao traduzir: %s %s", type(err).__name__, reason)
            raise
        else:
            result_text = "\n\n".join(translated)
            self._put(key, result_text)
            self._failures.pop(key, None)
            self._stats["translations"] += 1
            return result_text
        finally:
            self._stats["calls"] = max(0, self._stats["calls"] - (reserved - made))
            self._inflight.pop(key, None)
            self._changed()

    @callback
    def _async_start(self, key: str, text: str) -> asyncio.Task[str]:
        """Devolve a tradução em andamento desta nota ou começa uma."""
        if task := self._inflight.get(key):
            return task
        parts = translator.split_blocks(text)
        blocks = []
        for block in parts:
            block_key = self._key(f"bloco\0{block}")
            cached = self._cache.get(block_key) if len(parts) > 1 else None
            blocks.append((block, block_key, cached))
        calls = sum(1 for *_, cached in blocks if cached is None)
        self._roll()
        if self._stats["calls"] + calls > self.daily_limit:
            raise DailyLimitReached
        self._stats["calls"] += calls
        task = self.entry.async_create_background_task(
            self.hass,
            self._async_run(key, blocks),
            f"{DOMAIN}_traducao",
            eager_start=False,
        )
        # Ninguém precisa esperar a tarefa; a falha já foi registrada.
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        self._inflight[key] = task
        return task

    async def async_translate(self, notes: str, wait: float | None) -> str | None:
        """Tradução da nota, do cache ou nova. None se ainda não terminou.

        Levanta exceção quando não há tradução para mostrar.
        """
        if self._closed:
            raise translator.InvalidTranslation("integração descarregada")
        # Nota gigante é recusada antes das expressões regulares, que travariam o HA.
        if len(notes) > 4 * MAX_NOTE_CHARS:
            raise translator.InvalidTranslation(NOTICE_TOO_LONG)
        text = translator.strip_comments(notes.replace("\r\n", "\n"))
        if not text:
            return notes
        key = self._key(text)
        if (cached := self._cache.pop(key, None)) is not None:
            self._cache[key] = cached
            self._store.async_delay_save(self._data, 60)
            return cached
        if len(text) > MAX_NOTE_CHARS:
            raise translator.InvalidTranslation(NOTICE_TOO_LONG)
        failed = self._failures.get(key)
        if failed is not None and time.monotonic() - failed < FAILURE_COOLDOWN:
            raise translator.InvalidTranslation("falha recente")
        if key not in self._inflight and not self.async_check_ai_task():
            raise translator.InvalidTranslation("sem AI Task")
        task = self._async_start(key, text)
        # wait() não cancela a tarefa quando o prazo acaba.
        done, _ = await asyncio.wait({task}, timeout=wait)
        if not done:
            return None
        if task.cancelled():
            raise translator.InvalidTranslation("cancelada")
        return task.result()

    async def async_dialog_text(self, notes: str) -> str:
        """O que o diálogo mostra. Nunca levanta exceção."""
        try:
            translated = await self.async_translate(notes, DIALOG_TIMEOUT)
        except DailyLimitReached:
            return f"{NOTICE_LIMIT}\n\n{notes}"
        except translator.InvalidTranslation as err:
            notice = NOTICE_TOO_LONG if str(err) == NOTICE_TOO_LONG else NOTICE_FAILED
            return f"{notice}\n\n{notes}"
        except Exception:  # noqa: BLE001 - qualquer falha volta ao original
            return f"{NOTICE_FAILED}\n\n{notes}"
        if translated is None:
            return f"{NOTICE_PENDING}\n\n{notes}"
        if translated == notes:
            return notes
        parts = [HEADER_TRANSLATED, translated]
        if get_option(self.entry, CONF_SHOW_ORIGINAL, DEFAULT_SHOW_ORIGINAL):
            parts.append(
                f"<details><summary>{ORIGINAL_SUMMARY}</summary>\n\n{notes}\n\n</details>"
            )
        return "\n\n".join(parts)
