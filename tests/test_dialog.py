"""O diálogo de atualização, pelo websocket de verdade."""

import asyncio
from datetime import timedelta

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.notas_ptbr import const, manager as manager_module

from .conftest import NOTES, TRANSLATED, UPDATE_ENTITY, note_of, wait_for

FAILED = f"{const.NOTICE_FAILED}\n\n{NOTES}"


def _issue(hass: HomeAssistant, issue: str):
    return ir.async_get(hass).async_get_issue(const.DOMAIN, issue)


async def test_translates_in_dialog(setup, ask, ai, device) -> None:
    await setup()
    response = await ask()
    assert response["success"]
    text = response["result"]["release_notes"]
    assert text.startswith(const.HEADER_TRANSLATED)
    assert TRANSLATED.strip() in text
    assert "<details><summary>Ver original em inglês</summary>" in text
    assert NOTES in text
    assert response["result"]["messages"] == []
    # Sem ferramentas, e só o texto da nota vai para o provedor.
    assert ai.llm_apis == [None]
    assert note_of(ai.calls[0]) == NOTES.strip()
    assert UPDATE_ENTITY not in ai.calls[0]
    assert "Aparelho falso" not in ai.calls[0]


async def test_without_original(setup, ask, device) -> None:
    await setup(mostrar_original=False)
    text = (await ask())["result"]["release_notes"]
    assert text.startswith(const.HEADER_TRANSLATED)
    assert "<details>" not in text


@pytest.mark.parametrize("language", ["en", "es", None])
async def test_other_languages_untouched(setup, ask, ai, device, language) -> None:
    await setup()
    assert (await ask(language))["result"]["release_notes"] == NOTES
    assert ai.calls == []


async def test_non_admin_still_blocked(setup, ask, ai, device) -> None:
    await setup()
    response = await ask(group="system-users")
    assert response["error"]["code"] == "unauthorized"
    assert ai.calls == []


async def test_core_errors_untouched(setup, ask, ai, device) -> None:
    await setup()
    assert (await ask(entity_id="update.nao_existe"))["error"]["code"] == "not_found"
    device._attr_available = False
    device.async_write_ha_state()
    assert (await ask())["error"]["code"] == "home_assistant_error"
    assert ai.calls == []


async def test_error_inside_release_notes(setup, ask, device) -> None:
    await setup()

    async def broken():
        raise RuntimeError("x")

    device.async_release_notes = broken
    assert not (await ask())["success"]


async def test_no_notes(setup, ask, ai, device) -> None:
    await setup()
    device.notes = None
    assert (await ask())["result"]["release_notes"] is None
    assert ai.calls == []


async def test_cache_and_reload(hass, setup, ask, ai, device, stored) -> None:
    entry = await setup()
    first = (await ask())["result"]["release_notes"]
    assert (await ask("pt"))["result"]["release_notes"] == first
    assert len(ai.calls) == 1

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await ask())["result"]["release_notes"] == first
    assert len(ai.calls) == 1
    assert len((await stored())["cache"]) == 1

    device.notes = NOTES + "\n- One more (#124)\n"
    ai.reply = TRANSLATED + "\n- Mais um (#124)\n"
    assert "Mais um" in (await ask())["result"]["release_notes"]
    assert len(ai.calls) == 2


@pytest.mark.parametrize(
    "reply",
    [
        RuntimeError("cota estourada"),
        "",
        TRANSLATED + "\n[clique](https://evil.example)",
    ],
)
async def test_failure_shows_original(
    setup, ask, ai, device, monkeypatch, reply, caplog
) -> None:
    await setup()
    ai.reply = reply
    assert (await ask())["result"]["release_notes"] == FAILED
    # Sem nova tentativa logo em seguida.
    assert (await ask())["result"]["release_notes"] == FAILED
    assert len(ai.calls) == 1
    # A mensagem do provedor não vai para o log da integração.
    ours = [r for r in caplog.records if r.name.startswith("custom_components")]
    assert ours and all("cota" not in r.getMessage() for r in ours)

    monkeypatch.setattr(manager_module, "FAILURE_COOLDOWN", 0)
    ai.reply = TRANSLATED
    assert TRANSLATED.strip() in (await ask())["result"]["release_notes"]


async def test_slow_translation(setup, ask, ai, device, monkeypatch) -> None:
    monkeypatch.setattr(manager_module, "DIALOG_TIMEOUT", 0.05)
    entry = await setup()
    ai.gate = asyncio.Event()
    text = (await ask())["result"]["release_notes"]
    assert text == f"{const.NOTICE_PENDING}\n\n{NOTES}"

    ai.gate.set()
    await wait_for(lambda: entry.runtime_data.stat("translations") == 1)
    assert TRANSLATED.strip() in (await ask())["result"]["release_notes"]
    assert len(ai.calls) == 1


async def test_two_dialogs_pay_once(setup, connect, ai, device) -> None:
    await setup()
    ai.gate = asyncio.Event()
    clients = [await connect(), await connect()]
    tasks = [asyncio.create_task(client.release_notes()) for client in clients]
    await wait_for(lambda: ai.calls)
    await asyncio.sleep(0.1)
    ai.gate.set()
    first, second = await asyncio.gather(*tasks)
    assert first["result"] == second["result"]
    assert len(ai.calls) == 1


async def test_unload_while_translating(hass, setup, ask, ai, device) -> None:
    entry = await setup()
    ai.gate = asyncio.Event()
    pending = asyncio.create_task(ask())
    await wait_for(lambda: ai.calls)
    assert await hass.config_entries.async_unload(entry.entry_id)
    response = await pending
    assert response["result"]["release_notes"].endswith(NOTES)


async def test_daily_limit(setup, ask, ai, device, monkeypatch) -> None:
    await setup(limite_diario=1)
    await ask()
    device.notes = NOTES + "\nextra\n"
    assert (await ask())["result"]["release_notes"] == (
        f"{const.NOTICE_LIMIT}\n\n{device.notes}"
    )
    assert len(ai.calls) == 1

    real_now = dt_util.now
    monkeypatch.setattr(dt_util, "now", lambda *a: real_now(*a) + timedelta(days=1))
    ai.reply = TRANSLATED + "\nmais\n"
    assert "mais" in (await ask())["result"]["release_notes"]


def _long_note(parts: int) -> str:
    return "\n\n".join(
        f"## Part {n}\n\n" + "Some plain words here. " * 150 for n in range(parts)
    )


async def test_long_note_in_blocks(setup, ask, ai, device) -> None:
    await setup()
    device.notes = _long_note(4)
    ai.reply = lambda note: note
    text = (await ask())["result"]["release_notes"]
    assert text.startswith(const.HEADER_TRANSLATED)
    assert len(ai.calls) == 4


async def test_failure_returns_unused_calls(setup, ask, ai, device) -> None:
    entry = await setup(limite_diario=4)
    device.notes = _long_note(4)
    ai.reply = RuntimeError("x")
    await ask()
    assert entry.runtime_data.stat("calls") == 1


async def test_too_long(setup, ask, ai, device) -> None:
    await setup()
    device.notes = "word " * 7000
    text = (await ask())["result"]["release_notes"]
    assert text.startswith(const.NOTICE_TOO_LONG)
    assert ai.calls == []


async def test_missing_ai_task(hass, setup, ask, ai, device) -> None:
    await setup(ai_task_entity_id="ai_task.sumiu")
    assert _issue(hass, const.ISSUE_NO_AI_TASK)
    assert (await ask())["result"]["release_notes"] == FAILED
    assert ai.calls == []


async def test_unload_restores_core(hass, setup, ask, ai, device) -> None:
    handlers = hass.data["websocket_api"]
    original = handlers[const.WS_COMMAND]
    entry = await setup()
    assert handlers[const.WS_COMMAND] != original
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert handlers[const.WS_COMMAND] == original
    assert (await ask())["result"]["release_notes"] == NOTES
    assert ai.calls == []


async def test_wrapped_by_someone_else(hass, setup, ask, ai, device) -> None:
    entry = await setup()
    handlers = hass.data["websocket_api"]
    ours, schema = handlers[const.WS_COMMAND]

    def other(hass, connection, msg):
        ours(hass, connection, msg)

    handlers[const.WS_COMMAND] = (other, schema)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert handlers[const.WS_COMMAND][0] is other
    assert (await ask())["result"]["release_notes"] == NOTES
    assert ai.calls == []


async def test_incompatible_core(hass, setup, device) -> None:
    handlers = hass.data["websocket_api"]
    schema = handlers[const.WS_COMMAND][1]

    def changed(hass, connection, msg):
        connection.send_result(msg["id"], {"release_notes": "x"})

    handlers[const.WS_COMMAND] = (changed, schema)
    await setup()
    assert handlers[const.WS_COMMAND][0] is changed
    assert _issue(hass, const.ISSUE_INCOMPATIBLE)


async def test_core_handler_is_recognized(hass, setup) -> None:
    """Falha aqui é o aviso de que o core mudou."""
    await setup()
    assert not _issue(hass, const.ISSUE_INCOMPATIBLE)
    assert not _issue(hass, const.ISSUE_NO_AI_TASK)
