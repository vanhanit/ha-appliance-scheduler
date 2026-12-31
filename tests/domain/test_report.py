from datetime import UTC, datetime, timedelta

import pytest

from custom_components.appliance_scheduler.domain.asked import asked_at
from custom_components.appliance_scheduler.domain.prices import Slot
from custom_components.appliance_scheduler.domain.report import LoggedRun, build
from custom_components.appliance_scheduler.domain.runs import Run

T0 = datetime(2026, 11, 30, tzinfo=UTC)
HOUR = timedelta(hours=1)
SLOTS = [
    Slot(T0 + n * HOUR, T0 + (n + 1) * HOUR, 0.1 if n % 24 == 18 else 0.2)
    for n in range(96)
]


def logged(hours: float, asked: float | None = None, program: int = 1) -> LoggedRun:
    item = LoggedRun(
        Run(T0 + hours * HOUR, (1000.0,) * 60),
        program,
        None if asked is None else T0 + asked * HOUR,
    )
    item.price(SLOTS)
    return item


def test_report_adds_up() -> None:
    runs = [logged(20), logged(42, asked=40), logged(68)]
    report = build([], runs, [], 2, UTC)
    assert [row.offset for row in report.rows] == [-120, 0, -120]
    assert [row.extra for row in report.rows] == pytest.approx([0.1, 0, 0.1])
    assert report.rows[1].saved == pytest.approx(0.1)
    assert report.total.cost == pytest.approx(0.5)
    assert report.total.percent == pytest.approx(40)
    assert report.total.offset == pytest.approx(-80)
    assert (report.total.scheduled, report.total.saved) == (1, pytest.approx(0.1))
    assert {m: t.runs for m, t in report.months.items()} == {"2026-11": 1, "2026-12": 2}
    assert report.by_hours[1].extra == 0
    assert report.by_hours[2].extra == pytest.approx(0.2)


def test_run_without_prices_counts_energy_only() -> None:
    old = LoggedRun(Run(T0 - 48 * HOUR, (1000.0,) * 60))
    old.price(SLOTS)
    report = build([], [old, logged(20)], [], 2, UTC)
    assert report.rows[0].cost is None
    assert report.total.kwh == pytest.approx(2)
    assert report.total.cost == pytest.approx(0.2)
    assert report.total.offset == -120


def test_dryer_does_not_pass_the_washer() -> None:
    wash, dry = logged(18.5), logged(20)
    alone = build([], [dry], [], 2, UTC)
    assert alone.rows[0].offset == -120
    report = build([wash], [dry], [], 2, UTC)
    # the wash moves to 18:00, so it can be dried from 19:05
    assert report.rows[0].offset >= -55
    assert build([], [wash], [dry], 2, UTC).rows[0].offset == -30


START = T0 + 5 * HOUR
STARTING = [(START - timedelta(minutes=1), "starting")]


def test_asked_when_switched_on() -> None:
    on = [(T0, "off"), (T0 + HOUR, "on"), (START, "off")]
    assert asked_at(START, STARTING, on, []) == T0 + HOUR
    later = [(T0, (T0 + 3 * HOUR).isoformat())]
    assert asked_at(START, STARTING, on, later) == T0 + 3 * HOUR


def test_asked_survives_a_restart() -> None:
    on = [(T0, "on"), (T0 + HOUR, "unavailable"), (T0 + 2 * HOUR, "on")]
    assert asked_at(START, STARTING, on, [(T0, "unknown")]) == T0


def test_not_asked_when_started_by_hand() -> None:
    on = [(T0, "on"), (START, "off")]
    assert asked_at(START, [(T0, "scheduled")], on, []) is None
    assert asked_at(START, STARTING, [(T0, "on"), (T0 + HOUR, "off")], []) is None
