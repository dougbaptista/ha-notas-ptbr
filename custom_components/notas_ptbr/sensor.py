"""Sensores de diagnóstico."""

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change

from . import NotasConfigEntry
from .const import DOMAIN, SIGNAL_STATS

SENSORS = (
    SensorEntityDescription(key="translations", translation_key="traducoes_mes"),
    SensorEntityDescription(key="failures", translation_key="falhas_mes"),
    SensorEntityDescription(key="chars", translation_key="caracteres_mes"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(NotasSensor(entry, description) for description in SENSORS)


class NotasSensor(SensorEntity):
    """Um contador do mês."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(
        self, entry: NotasConfigEntry, description: SensorEntityDescription
    ) -> None:
        self.entity_description = description
        self._manager = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Notas em Português",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> int:
        return self._manager.stat(self.entity_description.key)

    async def async_added_to_hass(self) -> None:
        @callback
        def refresh(*_: object) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_STATS, refresh)
        )
        # Virada do mês sem nenhuma tradução.
        self.async_on_remove(
            async_track_time_change(self.hass, refresh, hour=0, minute=0, second=5)
        )
