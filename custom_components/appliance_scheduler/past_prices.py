"""The prices of the past, for what the runs did and could have cost."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .domain.prices import Slot, price_scale

_LOGGER = logging.getLogger(__name__)

COST_TRACKER = "electricity_cost"  # Electricity Cost Tracker keeps every quarter
CHUNK = timedelta(days=60)
HOUR = timedelta(hours=1)
QUARTER = timedelta(minutes=15)


def _until_next(rows: list[tuple[datetime, float]], usual: timedelta) -> list[Slot]:
    """Let each price last until the next one, at most an hour."""
    result = []
    for index, (start, price) in enumerate(rows):
        end = rows[index + 1][0] if index + 1 < len(rows) else start + usual
        if end - start > HOUR:
            end = start + usual
        result.append(Slot(start, end, price))
    return result


async def _async_tracked(
    hass: HomeAssistant, entry_id: str, start: datetime, end: datetime
) -> list[Slot]:
    found: dict[datetime, float] = {}
    at = start
    while at < end:
        stop = min(at + CHUNK, end)
        response: Any = await hass.services.async_call(
            COST_TRACKER,
            "get_prices",
            {
                "config_entry_id": entry_id,
                "start": dt_util.as_local(at).date(),
                "end": dt_util.as_local(stop).date() + timedelta(days=1),
            },
            blocking=True,
            return_response=True,
        )
        for row in response["prices"]:
            found[dt_util.as_utc(datetime.fromisoformat(row["start"]))] = row["buy"]
        at = stop
    return _until_next(sorted(found.items()), QUARTER)


async def _async_recorded(
    hass: HomeAssistant, entity: str, start: datetime, end: datetime
) -> list[Slot]:
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, end, {entity}, "hour", None, {"mean"}
    )
    state = hass.states.get(entity)
    scale = price_scale(state.attributes) if state else 1.0
    prices = [
        (dt_util.utc_from_timestamp(row["start"]), mean * scale)
        for row in rows.get(entity, [])
        if (mean := row.get("mean")) is not None
    ]
    return _until_next(prices, HOUR)


async def async_past_prices(
    hass: HomeAssistant, entity: str, start: datetime, end: datetime
) -> list[Slot]:
    """Return the prices of a period.

    They are of every quarter if the price sensor is Electricity Cost
    Tracker's, otherwise the recorded mean of each hour. Empty if they cannot be had
    now.
    """
    source = er.async_get(hass).async_get(entity)
    if source and source.platform == COST_TRACKER and source.config_entry_id:
        try:
            return await _async_tracked(hass, source.config_entry_id, start, end)
        except HomeAssistantError as err:
            _LOGGER.debug("No past prices yet: %s", err)
            return []
    return await _async_recorded(hass, entity, start, end)
