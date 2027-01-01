"""Opção "traduzir antes": traduz em segundo plano quando surge uma atualização."""

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components.update import DOMAIN as UPDATE_DOMAIN, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started

from .const import DOMAIN
from .enrich import FAILED, PORTUGUESE
from .manager import DailyLimitReached, Manager

_LOGGER = logging.getLogger(__name__)

# De quanto em quanto tempo o que falhou ou passou do limite é tentado de novo.
RETRY_INTERVAL = timedelta(hours=1)
# Depois disso a versão só é tentada quando alguém abre a janela.
MAX_ATTEMPTS = 3
NOTES_TIMEOUT = 60


@callback
def async_setup_pretranslate(
    hass: HomeAssistant, entry: ConfigEntry, manager: Manager
) -> None:
    """Observa as entidades update.* e traduz uma de cada vez."""
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    seen: set[tuple[str, Any]] = set()
    failures: dict[tuple[str, Any], int] = {}

    @callback
    def consider(state: State | None) -> None:
        if state is None or state.state != STATE_ON:
            return
        features = state.attributes.get("supported_features", 0)
        if not features & UpdateEntityFeature.RELEASE_NOTES:
            return
        version = (state.entity_id, state.attributes.get("latest_version"))
        if version not in seen:
            seen.add(version)
            queue.put_nowait(version)

    @callback
    def state_changed(event: Event) -> None:
        consider(event.data["new_state"])

    @callback
    def is_update(data: Any) -> bool:
        return data["entity_id"].startswith(f"{UPDATE_DOMAIN}.")

    async def worker() -> None:
        PORTUGUESE.set(True)
        while True:
            version = await queue.get()
            entity_id = version[0]
            try:
                component = hass.data["entity_components"][UPDATE_DOMAIN]
                entity = component.get_entity(entity_id)
                if entity is None or not entity.available:
                    seen.discard(version)
                    continue
                async with asyncio.timeout(NOTES_TIMEOUT):
                    notes = await entity.async_release_notes()
                if notes:
                    await manager.async_translate(notes, None)
                if entity.__dict__.get(FAILED):
                    raise RuntimeError("busca falhou")
            except DailyLimitReached:
                seen.discard(version)
                _LOGGER.debug("Limite diário atingido; tradução antecipada adiada")
            except Exception as err:  # noqa: BLE001 - uma nota ruim não para a fila
                failures[version] = failures.get(version, 0) + 1
                if failures[version] < MAX_ATTEMPTS:
                    seen.discard(version)
                _LOGGER.debug("Tradução antecipada falhou: %s", type(err).__name__)

    @callback
    def scan(_: datetime | None = None) -> None:
        for state in hass.states.async_all(UPDATE_DOMAIN):
            consider(state)

    @callback
    def start(_: HomeAssistant) -> None:
        entry.async_create_background_task(hass, worker(), f"{DOMAIN}_antecipada")
        entry.async_on_unload(
            hass.bus.async_listen(
                EVENT_STATE_CHANGED, state_changed, event_filter=is_update
            )
        )
        entry.async_on_unload(async_track_time_interval(hass, scan, RETRY_INTERVAL))
        scan()

    entry.async_on_unload(async_at_started(hass, start))
