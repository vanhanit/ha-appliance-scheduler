"""Actions: read the log of runs, and fill it from the history."""

from __future__ import annotations

from datetime import date
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import DOMAIN
from .coordinator import SchedulerCoordinator

ATTR_ENTRY = "config_entry_id"
ATTR_START = "start"
SCHEMA = vol.Schema({vol.Required(ATTR_ENTRY): cv.string})
FILL_SCHEMA = SCHEMA.extend({vol.Required(ATTR_START): cv.date})


def _coordinator(call: ServiceCall) -> SchedulerCoordinator:
    entry = call.hass.config_entries.async_get_entry(call.data[ATTR_ENTRY])
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_entry"
        )
    coordinator: SchedulerCoordinator = entry.runtime_data
    return coordinator


async def _async_get_runs(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call)
    report = coordinator.report
    rows: list[Any] = [coordinator.row_dict(r) for r in report.rows] if report else []
    return {"hours": coordinator.hours, "runs": rows}


async def _async_fill_log(call: ServiceCall) -> ServiceResponse:
    start: date = call.data[ATTR_START]
    count = await _coordinator(call).async_fill_log(dt_util.start_of_local_day(start))
    return {"runs": count}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN,
        "get_runs",
        _async_get_runs,
        schema=SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "fill_log",
        _async_fill_log,
        schema=FILL_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
