"""Envolve o comando websocket update/release_notes do componente update.

Não é API oficial do Home Assistant. Por isso o handler original continua
fazendo tudo (permissão, erros, avisos) e só o campo release_notes do
resultado é trocado. Se o comando não for mais o que conhecemos, nada é feito.
"""

from collections.abc import Callable
import inspect
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, ISSUE_INCOMPATIBLE, WS_COMMAND
from .enrich import PORTUGUESE
from .manager import Manager

_LOGGER = logging.getLogger(__name__)


def _is_core_handler(handler: Callable[..., Any]) -> bool:
    original = inspect.unwrap(handler)
    return (
        getattr(original, "__module__", "") == "homeassistant.components.update"
        and getattr(original, "__name__", "") == "websocket_release_notes"
    )


class _TranslatingConnection:
    """A conexão original, exceto pelo resultado deste pedido."""

    def __init__(
        self, hass: HomeAssistant, connection: Any, msg_id: int, manager: Manager
    ) -> None:
        self._hass = hass
        self._connection = connection
        self._msg_id = msg_id
        self._manager = manager

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)

    @callback
    def send_result(self, msg_id: int, result: Any | None = None) -> None:
        notes = result.get("release_notes") if isinstance(result, dict) else None
        if msg_id != self._msg_id or not isinstance(notes, str) or not notes.strip():
            self._connection.send_result(msg_id, result)
            return
        self._hass.async_create_background_task(
            self._async_send(msg_id, result, notes), f"{DOMAIN}_resposta"
        )

    async def _async_send(
        self, msg_id: int, result: dict[str, Any], notes: str
    ) -> None:
        text = notes
        try:
            text = await self._manager.async_dialog_text(notes)
        except Exception:
            _LOGGER.exception("Erro inesperado ao traduzir")
        finally:
            # O pedido sempre tem resposta, mesmo se a tarefa for cancelada.
            self._connection.send_result(msg_id, {**result, "release_notes": text})


@callback
def async_install(hass: HomeAssistant, manager: Manager) -> Callable[[], None]:
    """Instala a tradução e devolve a função que desfaz."""
    manager.installed = False
    handlers = hass.data.get("websocket_api", {})
    current = handlers.get(WS_COMMAND)

    if current is None or not _is_core_handler(current[0]):
        _LOGGER.warning(
            "O comando %s não é o esperado; nada foi alterado", WS_COMMAND
        )
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_INCOMPATIBLE,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_INCOMPATIBLE,
        )
        return lambda: None

    ir.async_delete_issue(hass, DOMAIN, ISSUE_INCOMPATIBLE)
    original, schema = current
    active = True
    manager.installed = True

    @callback
    def handler(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
        language = msg.get("language")
        if not (
            active and isinstance(language, str) and language.lower().startswith("pt")
        ):
            original(hass, connection, msg)
            return
        connection = _TranslatingConnection(hass, connection, msg["id"], manager)
        # A tarefa criada pelo core copia o contexto com a marca.
        token = PORTUGUESE.set(True)
        try:
            original(hass, connection, msg)
        finally:
            PORTUGUESE.reset(token)

    handlers[WS_COMMAND] = (handler, schema)

    @callback
    def restore() -> None:
        nonlocal active
        # Se outra integração envolveu a nossa, ficamos na corrente sem agir.
        active = False
        if handlers.get(WS_COMMAND, (None,))[0] is handler:
            handlers[WS_COMMAND] = current

    return restore
