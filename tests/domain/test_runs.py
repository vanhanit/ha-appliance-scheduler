from datetime import UTC, datetime, timedelta

from custom_components.appliance_scheduler.domain.runs import Sample, find_runs

T0 = datetime(2026, 12, 30, 17, 0, tzinfo=UTC)


def samples(*steps: tuple[float, float | None]) -> list[Sample]:
    """(minutes, watts) in a row, to samples."""
    result, at = [], T0
    for minutes, watts in steps:
        result.append((at, watts))
        at += timedelta(minutes=minutes)
    result.append((at, 1.0))
    return result


def ends(items: list[Sample], idle: float = 10) -> datetime:
    return items[-1][0] + timedelta(minutes=idle)


def test_run_is_measured_from_start_to_end() -> None:
    items = samples((30, 1), (8.5, 100), (20, 2300), (30, 9), (5, 380))
    found = find_runs(items, ends(items))
    (run,) = found.runs
    assert run.start == T0 + timedelta(minutes=30)
    assert run.minutes == 64  # 63.5
    assert run.watts[0] == 100
    assert run.watts[8] == 1200  # the heater comes on half a minute in
    assert run.watts[9] == 2300
    assert round(run.kwh, 3) == round((8.5 * 100 + 20 * 2300 + 270 + 1900) / 60000, 3)
    assert found.read_from == ends(items)


def test_lit_display_before_and_after_is_not_part_of_the_run() -> None:
    items = samples((13, 9), (60, 500), (10, 9))
    (run,) = find_runs(items, ends(items)).runs
    assert run.start == T0 + timedelta(minutes=13)
    assert run.minutes == 60


def test_only_a_lit_display_is_not_a_run() -> None:
    items = samples((13, 9))
    assert not find_runs(items, ends(items)).runs


def test_short_pause_does_not_split_but_a_new_load_does() -> None:
    items = samples((30, 500), (1, 1), (30, 500), (4, 1), (40, 500))
    assert [r.minutes for r in find_runs(items, ends(items)).runs] == [61, 40]


def test_unfinished_run_is_read_again_later() -> None:
    items = samples((30, 1), (40, 500))[:-1]
    found = find_runs(items, items[-1][0] + timedelta(minutes=40))
    assert not found.runs
    assert found.read_from == T0 + timedelta(minutes=30)


def test_run_with_missing_readings_is_not_learned() -> None:
    items = samples((30, 500), (10, None), (30, 500))
    assert not find_runs(items, ends(items)).runs
    items = samples((30, 500), (10, None), (30, 1))
    assert not find_runs(items, ends(items)).runs
    items = samples((30, 500), (1, None), (30, 500))
    assert len(find_runs(items, ends(items)).runs) == 1


def test_too_short_or_too_little_is_not_a_run() -> None:
    items = samples((5, 2000), (30, 1), (60, 25))
    assert not find_runs(items, ends(items)).runs
