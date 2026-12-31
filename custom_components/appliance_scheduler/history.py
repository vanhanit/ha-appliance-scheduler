"""Read the measured power from the recorder."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
import math

from homeassistant.components.recorder.history import state_changes_during_period
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .domain.asked import asked_at
from .domain.runs import ON_W, Found, Run, Sample, find_runs

HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
ASKED_BEFORE = timedelta(days=7)  # how long a start can have been scheduled
WATTS = {"w": 1.0, "kw": 1000.0}


def to_watts(state: State | None, unit: str | None = None) -> float | None:
    """Return a power sensor's value in W, or None without a reading."""
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    unit = unit or state.attributes.get("unit_of_measurement") or "W"
    return value * WATTS.get(unit.lower(), 1.0) if math.isfinite(value) else None


def _busy(
    hass: HomeAssistant, entity: str, start: datetime, end: datetime
) -> list[tuple[datetime, datetime]]:
    """Return the periods that can hold a run.

    The hourly statistics tell which hours to read, so months of readings
    every few seconds need not be read. An hour without statistics is read.
    """
    first = start.replace(minute=0, second=0, microsecond=0)
    rows = statistics_during_period(
        hass, first, end, {entity}, "hour", {"power": "W"}, {"max"}
    ).get(entity, [])
    quiet = {
        dt_util.utc_from_timestamp(row["start"])
        for row in rows
        if (row.get("max") or 0.0) < ON_W
    }
    if not rows:  # nothing recorded, or no statistics: only look at the last day
        first = max(first, end.replace(minute=0, second=0, microsecond=0) - 24 * HOUR)
    recorded_from = dt_util.utc_from_timestamp(rows[0]["start"]) if rows else first
    periods: list[tuple[datetime, datetime]] = []
    hour = max(first, recorded_from)
    while hour < end:
        if hour not in quiet:
            # the hour after shows that the run has ended
            begin, stop = max(hour, start), min(hour + 2 * HOUR, end)
            if periods and begin <= periods[-1][1]:
                periods[-1] = (periods[-1][0], stop)
            else:
                periods.append((begin, stop))
        hour += HOUR
    return periods


def _samples(
    hass: HomeAssistant, entity: str, unit: str | None, start: datetime, end: datetime
) -> list[Sample]:
    states = state_changes_during_period(
        hass,
        start,
        end,
        entity,
        no_attributes=True,
        include_start_time_state=True,
    ).get(entity, [])
    return [
        (max(state.last_updated, start), to_watts(state, unit or "W"))
        for state in states
    ]


def _read(
    hass: HomeAssistant, entity: str, unit: str | None, start: datetime, end: datetime
) -> Found:
    runs: list[Run] = []
    read_from = end
    for begin, stop in _busy(hass, entity, start, end):
        found = find_runs(_samples(hass, entity, unit, begin, stop), stop)
        runs.extend(found.runs)
        if stop == end:
            read_from = found.read_from
    return Found(tuple(runs), read_from)


def _asked(
    hass: HomeAssistant, entities: Mapping[str, str], runs: Sequence[Run]
) -> dict[datetime, datetime]:
    begin, stop = runs[0].start - ASKED_BEFORE, runs[-1].start + MINUTE
    states: dict[str, list[tuple[datetime, str]]] = {
        key: [
            (state.last_updated, state.state)
            for state in state_changes_during_period(
                hass, begin, stop, entity, no_attributes=True
            ).get(entity, [])
        ]
        for key, entity in entities.items()
    }
    return {
        run.start: asked
        for run in runs
        if (asked := asked_at(run.start, **states)) is not None
    }


async def async_read_asked(
    hass: HomeAssistant, entities: Mapping[str, str], runs: Sequence[Run]
) -> dict[datetime, datetime]:
    """Return when each run the scheduler started could have started at once.

    ``entities`` are its own status, switch and earliest start.
    """
    if not runs:
        return {}
    return await get_instance(hass).async_add_executor_job(_asked, hass, entities, runs)


async def async_read_runs(
    hass: HomeAssistant, entity: str, start: datetime, end: datetime
) -> Found:
    """Return the runs that ended in the period."""
    state = hass.states.get(entity)
    unit = state.attributes.get("unit_of_measurement") if state else None
    return await get_instance(hass).async_add_executor_job(
        _read, hass, entity, unit, dt_util.as_utc(start), dt_util.as_utc(end)
    )
