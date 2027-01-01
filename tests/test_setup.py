"""Telas, sensores, ação de limpar, tradução antecipada e remoção."""

import asyncio
from datetime import datetime, timedelta

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.notas_ptbr import const, manager as manager_module
from custom_components.notas_ptbr.pretranslate import RETRY_INTERVAL

from .conftest import AI_ENTITY, NOTES, TRANSLATED, add_integration, wait_for


def async_fire_time_changed(hass: HomeAssistant, now: datetime) -> None:
    """Dispara já os temporizadores que venceriam até o horário pedido."""
    seconds = (now - dt_util.utcnow()).total_seconds()
    for handle in list(hass.loop._scheduled):  # noqa: SLF001
        if not handle.cancelled() and handle.when() <= hass.loop.time() + seconds + 1:
            handle._run()  # noqa: SLF001
            handle.cancel()


def _start_flow(hass: HomeAssistant):
    return hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )


async def test_config_flow(hass: HomeAssistant, ai) -> None:
    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["data_schema"]({}) == {
        const.CONF_AI_TASK: AI_ENTITY,
        const.CONF_SCOPE: const.SCOPE_DELIVERED,
    }
    entry = await add_integration(hass)
    assert entry.data == {
        const.CONF_AI_TASK: AI_ENTITY,
        const.CONF_SCOPE: const.SCOPE_DELIVERED,
    }
    assert (await _start_flow(hass))["reason"] == "single_instance_allowed"


async def test_config_flow_without_ai_task(hass: HomeAssistant) -> None:
    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "sem_ai_task"


async def test_options_flow(hass: HomeAssistant, setup) -> None:
    entry = await setup()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            const.CONF_AI_TASK: AI_ENTITY,
            const.CONF_SCOPE: const.SCOPE_ALL,
            const.CONF_PRETRANSLATE: False,
            const.CONF_DAILY_LIMIT: 5,
            const.CONF_SHOW_ORIGINAL: False,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.daily_limit == 5


def _sensor(hass: HomeAssistant, entry, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", const.DOMAIN, f"{entry.entry_id}_{key}"
    )
    return hass.states.get(entity_id).state


async def test_sensors_and_clear(hass, setup, ask, ai, device, stored) -> None:
    entry = await setup()
    await ask()
    await hass.async_block_till_done()
    assert _sensor(hass, entry, "translations") == "1"
    assert _sensor(hass, entry, "failures") == "0"
    assert _sensor(hass, entry, "chars") == str(len(NOTES.strip()))

    await hass.services.async_call(
        const.DOMAIN, const.SERVICE_CLEAR_CACHE, blocking=True
    )
    assert (await stored())["cache"] == []
    await ask()
    assert len(ai.calls) == 2


async def test_pretranslate(hass, setup, ask, ai, device) -> None:
    device.async_write_ha_state()
    entry = await setup(traduzir_antes=True)
    await wait_for(lambda: entry.runtime_data.stat("translations") == 1)
    # Mesma versão não é traduzida de novo, e o diálogo sai do cache.
    device.async_write_ha_state()
    assert TRANSLATED.strip() in (await ask())["result"]["release_notes"]
    assert len(ai.calls) == 1

    device.notes = NOTES + "\nnew\n"
    ai.reply = TRANSLATED + "\nnovo\n"
    device._attr_latest_version = "3.0"
    device.async_write_ha_state()
    await wait_for(lambda: len(ai.calls) == 2)


async def test_pretranslate_retries(
    hass, setup, ai, device, monkeypatch
) -> None:
    monkeypatch.setattr(manager_module, "FAILURE_COOLDOWN", 0)
    ai.reply = RuntimeError("x")
    device.async_write_ha_state()
    entry = await setup(traduzir_antes=True)
    await wait_for(lambda: entry.runtime_data.stat("failures") == 1)
    ai.reply = TRANSLATED
    async_fire_time_changed(hass, dt_util.utcnow() + RETRY_INTERVAL)
    await wait_for(lambda: entry.runtime_data.stat("translations") == 1)


async def test_pretranslate_gives_up(hass, setup, ai, device, monkeypatch) -> None:
    monkeypatch.setattr(manager_module, "FAILURE_COOLDOWN", 0)
    ai.reply = RuntimeError("x")
    device.async_write_ha_state()
    entry = await setup(traduzir_antes=True)
    await wait_for(lambda: entry.runtime_data.stat("failures") == 1)
    for hour in range(1, 6):
        async_fire_time_changed(hass, dt_util.utcnow() + hour * RETRY_INTERVAL)
        if hour < 3:
            await wait_for(lambda: entry.runtime_data.stat("failures") == hour + 1)
        await hass.async_block_till_done(wait_background_tasks=False)
    assert len(ai.calls) == 3


async def test_no_pretranslate_by_default(setup, ai, device) -> None:
    device.async_write_ha_state()
    await setup()
    await asyncio.sleep(0.2)
    assert ai.calls == []


async def test_remove_while_translating(
    hass, setup, ask, ai, device, stored
) -> None:
    entry = await setup()
    ai.gate = asyncio.Event()
    pending = asyncio.create_task(ask())
    await wait_for(lambda: ai.calls)
    await hass.config_entries.async_remove(entry.entry_id)
    await pending
    ai.gate.set()
    # Nenhuma gravação atrasada recria o arquivo.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5))
    await hass.async_block_till_done()
    assert await stored() is None


async def test_remove_deletes_cache(hass, setup, ask, ai, device, stored) -> None:
    entry = await setup()
    await ask()
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert await stored() is None
