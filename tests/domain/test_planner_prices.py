from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.appliance_scheduler.domain.planner import Costs, next_minute
from custom_components.appliance_scheduler.domain.prices import Slot, read_prices

T0 = datetime(2026, 12, 31, 0, 0, tzinfo=UTC)
QUARTER = timedelta(minutes=15)


def slots(*prices: float, start: datetime = T0) -> list[Slot]:
    return [
        Slot(start + n * QUARTER, start + (n + 1) * QUARTER, price)
        for n, price in enumerate(prices)
    ]


def test_heating_lands_in_the_cheap_quarter() -> None:
    # 8 minutes at 0 W, 15 minutes of heating, 20 minutes at 0 W
    costs = Costs(
        (0.0,) * 8 + (2000.0,) * 15 + (0.0,) * 20, slots(*[0.2] * 6, 0.1, *[0.2] * 9)
    )
    plan = costs.cheapest(T0, T0 + timedelta(hours=4))
    assert plan
    assert plan.start == T0 + timedelta(minutes=90 - 8)
    assert plan.cost == pytest.approx(0.5 * 0.1)
    assert plan.end - plan.start == timedelta(minutes=43)


def test_cheapest_is_really_the_cheapest() -> None:
    watts = tuple(float(2300 if 8 <= n < 25 else 90 + n % 7) for n in range(77))
    prices = [0.12 + (n * 37 % 19) / 100 for n in range(40)]
    costs = Costs(watts, slots(*prices))
    end = T0 + timedelta(hours=10)
    plan = costs.cheapest(T0, end)

    def slow(start: int) -> float:
        return sum(w / 60000 * prices[(start + n) // 15] for n, w in enumerate(watts))

    expected = min(range(600 - 77 + 1), key=slow)
    assert plan
    assert plan.cost == pytest.approx(slow(expected))
    assert plan.start == T0 + timedelta(minutes=expected)


def test_window_is_kept() -> None:
    costs = Costs((1000.0,) * 60, slots(0.1, 0.1, 0.1, 0.1, *[0.3] * 8, *[0.1] * 4))
    plan = costs.cheapest(
        T0 + timedelta(minutes=30, seconds=5), T0 + timedelta(hours=3)
    )
    assert plan
    assert plan.start == T0 + timedelta(minutes=31)
    assert costs.cheapest(T0, T0 + timedelta(minutes=59)) is None


def test_no_plan_over_a_hole_in_the_prices() -> None:
    holes = [*slots(0.1, 0.1), *slots(0.1, 0.1, start=T0 + timedelta(hours=1))]
    costs = Costs((1000.0,) * 45, holes)
    assert costs.cheapest(T0, T0 + timedelta(hours=2)) is None
    assert costs.at(T0 - timedelta(minutes=1)) is None


def test_mean_watts_of_a_quarter() -> None:
    costs = Costs((1000.0,) * 30, slots(0.1))
    start = T0 + timedelta(minutes=5)
    assert costs.mean_watts(start, T0, T0 + QUARTER) == pytest.approx(1000 * 10 / 15)
    assert costs.mean_watts(start, T0 + 3 * QUARTER, T0 + 4 * QUARTER) == 0


def test_next_minute() -> None:
    assert next_minute(T0) == T0
    assert next_minute(T0 + timedelta(seconds=1)) == T0 + timedelta(minutes=1)


def row(hour: int, value: Any, hours: int = 1) -> dict[str, Any]:
    start = T0 + timedelta(hours=hour)
    return {
        "start": start.isoformat(),
        "end": (start + timedelta(hours=hours)).isoformat(),
        "value": value,
    }


def test_prices_with_forecast_after_the_known_ones() -> None:
    found = read_prices(
        {
            "unit_of_measurement": "c/kWh",
            "raw_today": [row(1, 12), row(0, 10), row(2, None), {"start": "x"}, 5],
            "raw_tomorrow": None,
            "forecast": [row(1, 99), row(2, 20)],
        }
    )
    assert [(s.price, s.forecast) for s in found] == [
        (0.10, False),
        (0.12, False),
        (0.20, True),
    ]
    assert (
        read_prices({"unit_of_measurement": "EUR/kWh", "raw_today": [row(0, 0.2)]})[
            0
        ].price
        == 0.2
    )
