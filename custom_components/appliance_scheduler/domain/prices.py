"""Read the coming prices from a Nord Pool style price sensor."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any


@dataclass(frozen=True, slots=True)
class Slot:
    """A period with one price."""

    start: datetime
    end: datetime
    price: float  # per kWh, in the currency's main unit
    forecast: bool = False


def _moment(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value
    return None


def _slots(rows: Any, scale: float, forecast: bool) -> list[Slot]:
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, Mapping):
            continue
        start, end = _moment(row.get("start")), _moment(row.get("end"))
        value = row.get("value")
        if start is None or end is None or not isinstance(value, int | float):
            continue
        if end > start and math.isfinite(value):
            result.append(Slot(start, end, value * scale, forecast))
    return result


def price_scale(attributes: Mapping[str, Any]) -> float:
    """Return what makes a price sensor's values whole currency units."""
    unit = str(attributes.get("unit_of_measurement") or "").lower()
    return 0.01 if unit.startswith(("c/", "¢", "cent", "snt", "öre")) else 1.0


def read_prices(attributes: Mapping[str, Any]) -> list[Slot]:
    """Return the known prices, followed by the forecast after them."""
    scale = price_scale(attributes)
    known = sorted(
        _slots(attributes.get("raw_today"), scale, False)
        + _slots(attributes.get("raw_tomorrow"), scale, False),
        key=lambda slot: slot.start,
    )
    ahead = sorted(
        _slots(attributes.get("forecast"), scale, True), key=lambda slot: slot.start
    )
    result: list[Slot] = []
    for slot in (*known, *ahead):
        start = max(slot.start, result[-1].end) if result else slot.start
        if start < slot.end:
            result.append(Slot(start, slot.end, slot.price, slot.forecast))
    return result
