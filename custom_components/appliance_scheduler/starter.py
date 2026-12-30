"""Start the appliance, whatever kind of entity does it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_START,
    CONF_START_OPTION,
    CONF_WAKE_OPTION,
    DEFAULT_START_OPTION,
    DEFAULT_WAKE_OPTION,
)

_LOGGER = logging.getLogger(__name__)

SERVICES = {"button": "press", "input_button": "press"}


class Starter:
    """Sends the start command."""

    def __init__(self, hass: HomeAssistant, conf: Mapping[str, Any]) -> None:
        """Use the configured entity."""
        self._hass = hass
        self._entity: str = conf[CONF_START]
        self._domain = self._entity.split(".", 1)[0]
        self._start = conf.get(CONF_START_OPTION) or DEFAULT_START_OPTION
        self._wake = conf.get(CONF_WAKE_OPTION) or DEFAULT_WAKE_OPTION

    async def _async_call(self, service: str, **data: Any) -> bool:
        try:
            await self._hass.services.async_call(
                self._domain,
                service,
                {"entity_id": self._entity, **data},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("%s did not accept %s: %s", self._entity, service, err)
            return False
        return True

    async def _async_send(self) -> bool:
        if self._domain in ("select", "input_select"):
            return await self._async_call("select_option", option=self._start)
        return await self._async_call(SERVICES.get(self._domain, "turn_on"))

    async def _async_wake(self) -> None:
        state = self._hass.states.get(self._entity)
        options = state.attributes.get("options") if state else None
        if options and self._wake in options:
            await self._async_call("select_option", option=self._wake)

    async def async_start(
        self,
        started: Callable[[], Awaitable[bool]],
        pause: Callable[[], Awaitable[None]],
    ) -> bool:
        """Start, and once more after waking it if it did not run.

        ``started`` waits for the appliance to run and says whether it does.
        """
        if await self._async_send() and await started():
            return True
        await self._async_wake()
        await pause()
        return await self._async_send() and await started()
