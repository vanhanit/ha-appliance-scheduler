from datetime import UTC, datetime, timedelta
import json

import pytest

from custom_components.appliance_scheduler.domain.programs import (
    KEEP_RUNS,
    Program,
    learn,
    mean_profile,
)
from custom_components.appliance_scheduler.domain.runs import Run

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def wash(day: int, heat: int, rest: int = 50) -> Run:
    """8 minutes of filling, the heater, then the drum."""
    watts = (100.0,) * 8 + (2300.0,) * heat + (90.0,) * rest
    return Run(T0 + timedelta(days=day), watts)


def test_like_runs_are_one_program_and_others_are_not() -> None:
    programs: list[Program] = []
    numbers = [
        learn(programs, run).number
        for run in (wash(1, 12), wash(2, 40, 90), wash(3, 13), wash(4, 41, 92))
    ]
    assert numbers == [1, 2, 1, 2]


def test_same_length_and_energy_but_heat_at_another_time_is_another_program() -> None:
    programs: list[Program] = []
    run = wash(1, 15)
    learn(programs, run)
    learn(programs, Run(T0, tuple(reversed(run.watts))))
    assert len(programs) == 2


def test_program_that_adapts_grows_by_what_the_user_says() -> None:
    programs: list[Program] = []
    ai = learn(programs, wash(1, 12))
    assert learn(programs, wash(2, 18), chosen=ai.number) is ai
    assert len(programs) == 1
    # now known: found also without being told
    assert learn(programs, wash(3, 18)) is ai
    # nothing like it: the wrong program was chosen
    assert learn(programs, wash(4, 60, 120), chosen=ai.number) is not ai


def test_mean_keeps_the_energy() -> None:
    runs = [wash(1, 10, 40), wash(2, 14, 60)]
    profile = mean_profile(runs)
    assert len(profile) == 70
    mean = sum(r.kwh for r in runs) / 2
    assert sum(profile) / 60000 == pytest.approx(mean, rel=1e-3)


def test_merge_and_limit() -> None:
    first, second = Program(1), Program(2)
    for day in range(6):
        first.add(wash(day, 12))
        second.add(wash(20 + day, 18))
    first.absorb(second)
    assert first.count == 12
    assert len(first.runs) == KEEP_RUNS
    assert first.last == T0 + timedelta(days=25)


def test_stored_and_read_back() -> None:
    program = Program(3, name="AI 40")
    program.add(wash(1, 12))
    assert Program.from_dict(json.loads(json.dumps(program.to_dict()))) == program
