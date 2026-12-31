from datetime import UTC, datetime, timedelta
from itertools import pairwise, product
import random

import pytest

from custom_components.appliance_scheduler.domain.prices import Slot
from custom_components.appliance_scheduler.domain.shifts import (
    Job,
    arrange,
    link,
    moves,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def slots(prices: list[float], minutes: int = 60) -> list[Slot]:
    step = timedelta(minutes=minutes)
    return [Slot(T0 + n * step, T0 + (n + 1) * step, p) for n, p in enumerate(prices)]


def job(start: float, prices: list[float], minutes: int = 60) -> Job:
    begin = T0 + timedelta(hours=start)
    watts = (1000.0,) * minutes
    return Job(begin, minutes * MINUTE, moves(watts, begin, slots(prices)))


def possible(machines: list[list[Job]]) -> bool:
    def end(item: Job) -> datetime:
        return item.end + item.offset * MINUTE

    def start(item: Job) -> datetime:
        return item.start + item.offset * MINUTE

    return all(
        end(a) <= start(b) for jobs in machines for a, b in pairwise(jobs)
    ) and all(end(b) <= start(a) for jobs in machines for a in jobs for b in a.before)


def total(machines: list[list[Job]]) -> float:
    return sum(j.moves[j.offset] for jobs in machines for j in jobs)


def test_moves_only_as_far_as_allowed() -> None:
    prices = [0.3] * 5 + [0.2] + [0.3] * 4 + [0.1] + [0.3] * 9
    run = job(7, prices)
    arrange([[run]], 2)
    assert run.offset == -120
    arrange([[run]], 1)
    assert run.offset == 0
    arrange([[run]], 6)
    assert run.offset == 180


def test_equal_cost_stays() -> None:
    run = job(7, [0.2] * 24)
    arrange([[run]], 12)
    assert run.offset == 0


def test_two_runs_do_not_take_the_same_cheap_hour() -> None:
    prices = [0.3] * 5 + [0.1] + [0.2] + [0.3] * 12
    first, second = job(7, prices), job(8.5, prices)
    arrange([[first, second]], 4)
    assert possible([[first, second]])
    assert first.offset == -120
    assert second.start + second.offset * MINUTE >= T0 + timedelta(hours=6, minutes=5)


def test_runs_right_after_each_other_can_still_move_together() -> None:
    prices = [0.3] * 5 + [0.1, 0.1] + [0.3] * 12
    first, second = job(7, prices), job(8, prices)
    arrange([[first, second]], 4)
    assert (first.offset, second.offset) == (-120, -120)


def test_drying_waits_for_the_wash_and_the_wash_does_not_pass_it() -> None:
    late = [0.3] * 9 + [0.1] + [0.3] * 10
    wash, dry = job(7, late), job(8.1, [0.3] * 20)
    link([wash], [dry])
    arrange([[wash], [dry]], 1)
    assert possible([[wash], [dry]])
    early = [0.3] * 6 + [0.1] + [0.3] * 13
    wash, dry = job(7, [0.3] * 20), job(8.1, early)
    link([wash], [dry])
    arrange([[wash], [dry]], 3)
    assert possible([[wash], [dry]])
    assert dry.offset >= -5


def test_run_without_prices_stays_and_is_still_in_the_way() -> None:
    prices = [0.3] * 8 + [0.1] * 4
    first = job(6, prices)
    second = Job(T0 + timedelta(hours=7.5), 60 * MINUTE, {})
    arrange([[first, second]], 4)
    assert second.offset == 0
    assert first.offset <= 25


@pytest.mark.parametrize("seed", range(25))
def test_one_machine_is_the_best_of_all_schedules(seed: int) -> None:
    rng = random.Random(seed)
    prices = [rng.uniform(0.05, 0.4) for _ in range(24)]
    starts = [6.0, 7.0 + rng.random(), 9.0 + rng.random()]
    jobs = [job(s, prices, rng.choice((40, 55))) for s in starts]
    hours = 1
    best = float("inf")
    for offsets in product(range(-60, 61, 5), repeat=3):
        fits = all(
            a.end + x * MINUTE + min(timedelta(minutes=5), b.start - a.end)
            <= b.start + y * MINUTE
            for (a, x), (b, y) in pairwise(zip(jobs, offsets, strict=True))
        )
        if fits:
            cost = sum(j.moves[o] for j, o in zip(jobs, offsets, strict=True))
            best = min(best, cost)
    arrange([jobs], hours)
    assert possible([jobs])
    assert total([jobs]) == pytest.approx(best, abs=2e-5)


@pytest.mark.parametrize("seed", range(25))
def test_two_machines_are_possible_and_never_dearer(seed: int) -> None:
    rng = random.Random(seed)
    prices = [rng.uniform(0.05, 0.4) for _ in range(60)]
    washers, dryers, at = [], [], 13.0
    for _ in range(6):
        wash = job(at, prices, rng.choice((41, 67, 82)))
        washers.append(wash)
        begin = (wash.end - T0) / timedelta(hours=1) + rng.choice((0.0, 0.1, 1.0))
        if dryers:
            begin = max(begin, (dryers[-1].end - T0) / timedelta(hours=1))
        dryers.append(job(begin, prices, rng.choice((54, 77, 188))))
        at = (wash.end - T0) / timedelta(hours=1) + rng.random() * 3
    link(washers, dryers)
    machines = [washers, dryers]
    before = total(machines)
    costs = []
    for hours in (1, 2, 4, 8):
        arrange(machines, hours)
        assert possible(machines)
        assert all(abs(j.offset) <= hours * 60 for jobs in machines for j in jobs)
        costs.append(total(machines))
    assert costs[0] <= before + 1e-9
    assert costs[-1] < before
