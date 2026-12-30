"""Find the cheapest start for a program inside a time window."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import accumulate

from .prices import Slot

MINUTE = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class Plan:
    """A start, and what the run is expected to cost."""

    start: datetime
    end: datetime
    cost: float | None  # None: no prices
    forecast: bool  # some of its prices are only a forecast


def next_minute(moment: datetime) -> datetime:
    """Return the first whole minute that is not before ``moment``."""
    floor = moment.replace(second=0, microsecond=0)
    return floor if floor == moment else floor + MINUTE


class Costs:
    """What a program costs, depending on when it starts."""

    def __init__(self, watts: Sequence[float], slots: Sequence[Slot]) -> None:
        """Prepare for many starts."""
        self._slots = slots
        self._starts = [slot.start for slot in slots]
        self._used = [0.0, *accumulate(value / 60000 for value in watts)]
        self.length = timedelta(minutes=len(watts))

    def _kwh_until(self, elapsed: timedelta) -> float:
        minutes = min(max(elapsed / MINUTE, 0.0), len(self._used) - 1.0)
        whole = int(minutes)
        if whole == len(self._used) - 1:
            return self._used[-1]
        step = self._used[whole + 1] - self._used[whole]
        return self._used[whole] + step * (minutes - whole)

    def mean_watts(self, start: datetime, begin: datetime, end: datetime) -> float:
        """Return the mean power in a period, for a run from ``start``."""
        kwh = self._kwh_until(end - start) - self._kwh_until(begin - start)
        return kwh * 1000 / ((end - begin) / timedelta(hours=1))

    def at(self, start: datetime) -> Plan | None:
        """Return the run from ``start``, or None if a price is missing."""
        end = start + self.length
        index = bisect_right(self._starts, start) - 1
        if index < 0:
            return None
        cost, forecast, at, used = 0.0, False, start, 0.0
        while at < end:
            if index >= len(self._slots):
                return None
            slot = self._slots[index]
            if not slot.start <= at < slot.end:
                return None
            at = min(end, slot.end)
            now_used = self._kwh_until(at - start)
            cost += (now_used - used) * slot.price
            forecast = forecast or slot.forecast
            used = now_used
            index += 1
        return Plan(start, end, cost, forecast)

    def cheapest(self, earliest: datetime, finish_by: datetime) -> Plan | None:
        """Return the cheapest run inside the window; the first if equal."""
        best: Plan | None = None
        lowest = float("inf")
        start = next_minute(earliest)
        while start + self.length <= finish_by:
            plan = self.at(start)
            if plan and plan.cost is not None and plan.cost < lowest - 1e-6:
                best, lowest = plan, plan.cost
            start += MINUTE
        return best
