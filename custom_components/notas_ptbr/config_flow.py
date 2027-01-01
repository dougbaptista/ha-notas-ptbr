"""Telas de adicionar e configurar."""

from typing import Any

import voluptuous as vol

from homeassistant.components.ai_task import AITaskEntityFeature
from homeassistant.components.ai_task.const import DATA_PREFERENCES
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_AI_TASK,
    CONF_DAILY_LIMIT,
    CONF_PRETRANSLATE,
    CONF_SCOPE,
    CONF_SHOW_ORIGINAL,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_PRETRANSLATE,
    DEFAULT_SCOPE,
    DEFAULT_SHOW_ORIGINAL,
    DOMAIN,
    SCOPES,
)
from .manager import get_option

_AI_TASK_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(
        filter=selector.EntityFilterSelectorConfig(
            domain="ai_task",
            supported_features=["ai_task.AITaskEntityFeature.GENERATE_DATA"],
        )
    )
)


_SCOPE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=list(SCOPES),
        translation_key=CONF_SCOPE,
        mode=selector.SelectSelectorMode.LIST,
    )
)


def _usable_entities(hass: HomeAssistant) -> list[str]:
    return [
        state.entity_id
        for state in hass.states.async_all("ai_task")
        if state.attributes.get("supported_features", 0)
        & AITaskEntityFeature.GENERATE_DATA
    ]


def _preferred_entity(hass: HomeAssistant) -> str | None:
    """O AI Task preferido do Home Assistant, se houver."""
    preferences = hass.data.get(DATA_PREFERENCES)
    preferred = getattr(preferences, "gen_data_entity_id", None)
    usable = _usable_entities(hass)
    if preferred in usable:
        return preferred
    return usable[0] if usable else None


class NotasConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adicionar a integração."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if not _usable_entities(self.hass):
            return self.async_abort(reason="sem_ai_task")
        if user_input is not None:
            return self.async_create_entry(title="Notas em Português", data=user_input)
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_AI_TASK, default=_preferred_entity(self.hass)
                ): _AI_TASK_SELECTOR,
                vol.Required(CONF_SCOPE, default=DEFAULT_SCOPE): _SCOPE_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "NotasOptionsFlow":
        return NotasOptionsFlow()


class NotasOptionsFlow(OptionsFlowWithReload):
    """Configurar."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_DAILY_LIMIT] = int(user_input[CONF_DAILY_LIMIT])
            return self.async_create_entry(data=user_input)
        entry = self.config_entry
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_AI_TASK, default=get_option(entry, CONF_AI_TASK)
                ): _AI_TASK_SELECTOR,
                vol.Required(
                    CONF_SCOPE,
                    default=get_option(entry, CONF_SCOPE, DEFAULT_SCOPE),
                ): _SCOPE_SELECTOR,
                vol.Required(
                    CONF_PRETRANSLATE,
                    default=get_option(entry, CONF_PRETRANSLATE, DEFAULT_PRETRANSLATE),
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_DAILY_LIMIT,
                    default=get_option(entry, CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, max=500, step=1, mode=selector.NumberSelectorMode.BOX
                    )
                ),
                vol.Required(
                    CONF_SHOW_ORIGINAL,
                    default=get_option(entry, CONF_SHOW_ORIGINAL, DEFAULT_SHOW_ORIGINAL),
                ): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
