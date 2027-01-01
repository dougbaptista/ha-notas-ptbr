"""Notas em Português: notas de atualização traduzidas no próprio diálogo."""

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_PRETRANSLATE,
    CONF_SCOPE,
    DEFAULT_PRETRANSLATE,
    DEFAULT_SCOPE,
    DOMAIN,
    ISSUE_INCOMPATIBLE,
    ISSUE_NO_AI_TASK,
    SCOPE_ALL,
    SCOPE_OFFICIAL,
    SERVICE_CLEAR_CACHE,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .enrich import Enricher
from .manager import Manager, get_option
from .pretranslate import async_setup_pretranslate
from .websocket import async_install

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]

type NotasConfigEntry = ConfigEntry[Manager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registra a ação de limpar o cache."""

    async def clear_cache(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                await entry.runtime_data.async_clear_cache()

    async_register_admin_service(hass, DOMAIN, SERVICE_CLEAR_CACHE, clear_cache)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NotasConfigEntry) -> bool:
    manager = Manager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    restore = async_install(hass, manager)
    entry.async_on_unload(restore)

    # Com "só o que o HA entrega", nenhuma entidade é tocada e nada é buscado.
    # Sem a tradução instalada não há quem peça em português.
    scope = get_option(entry, CONF_SCOPE, DEFAULT_SCOPE)
    if manager.installed and scope in (SCOPE_OFFICIAL, SCOPE_ALL):
        enricher = Enricher(hass, scope)
        enricher.async_start(entry)
        entry.async_on_unload(enricher.async_stop)

    # Só depois de tudo carregado: o AI Task pode subir depois de nós.
    @callback
    def check_ai_task(_: HomeAssistant) -> None:
        manager.async_check_ai_task()

    entry.async_on_unload(async_at_started(hass, check_ai_task))

    if get_option(entry, CONF_PRETRANSLATE, DEFAULT_PRETRANSLATE):
        async_setup_pretranslate(hass, entry, manager)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NotasConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_close()
    for issue in (ISSUE_INCOMPATIBLE, ISSUE_NO_AI_TASK):
        ir.async_delete_issue(hass, DOMAIN, issue)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remover a integração apaga as traduções guardadas."""
    await Store(hass, STORAGE_VERSION, STORAGE_KEY).async_remove()
