"""Set up an appliance: which entities belong to it."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector
import voluptuous as vol

from .const import (
    CONF_AFTER,
    CONF_NAME,
    CONF_NOTIFY,
    CONF_POWER,
    CONF_PRICE,
    CONF_REMOTE,
    CONF_START,
    CONF_START_OPTION,
    DEFAULT_START_OPTION,
    DOMAIN,
)

START_DOMAINS = [
    "select",
    "button",
    "switch",
    "script",
    "input_select",
    "input_button",
    "input_boolean",
]


def _entity(
    domain: str | list[str], device_class: str | None = None
) -> selector.EntitySelector:
    config = selector.EntitySelectorConfig(domain=domain)
    if device_class:
        config["device_class"] = device_class
    return selector.EntitySelector(config)


ENTITIES = vol.Schema(
    {
        vol.Required(CONF_POWER): _entity("sensor", "power"),
        vol.Required(CONF_PRICE): _entity("sensor"),
        vol.Required(CONF_START): _entity(START_DOMAINS),
        vol.Optional(
            CONF_START_OPTION, default=DEFAULT_START_OPTION
        ): selector.TextSelector(),
        vol.Optional(CONF_REMOTE): _entity(["binary_sensor", "input_boolean"]),
        vol.Optional(CONF_NOTIFY): _entity("notify"),
        vol.Optional(CONF_AFTER): selector.ConfigEntrySelector(
            selector.ConfigEntrySelectorConfig(integration=DOMAIN)
        ),
    }
)
USER = vol.Schema({vol.Required(CONF_NAME): selector.TextSelector()}).extend(
    ENTITIES.schema
)


class ApplianceSchedulerConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per appliance."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the name and the entities."""
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_POWER])
            self._abort_if_unique_id_configured()
            title = user_input.pop(CONF_NAME)
            return self.async_create_entry(title=title, data=user_input)
        return self.async_show_form(step_id="user", data_schema=USER)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the entities."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_POWER])
            if entry.unique_id != self.unique_id:
                self._abort_if_unique_id_configured()
            return self.async_update_reload_and_abort(
                entry, unique_id=user_input[CONF_POWER], data=user_input
            )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(ENTITIES, entry.data),
        )
