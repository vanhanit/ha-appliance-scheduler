"""What the runs cost, and what they could have cost."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo

from .planner import Costs
from .prices import Slot
from .runs import Run
from .shifts import Job, Moves, arrange, link, moves

HOURS = (1, 2, 3, 4, 6, 8, 12)  # how far the runs may be moved


@dataclass(slots=True)
class LoggedRun:
    """A finished run, with what is known about its cost."""

    run: Run
    program: int | None = None
    asked: datetime | None = None  # when it would have started without waiting
    moves: Moves = field(default_factory=dict)
    cost_asked: float | None = None
    priced: bool = False  # all prices around it have been looked up

    @property
    def end(self) -> datetime:
        """When it ended."""
        return self.run.start + timedelta(minutes=self.run.minutes)

    @property
    def cost(self) -> float | None:
        """What it cost, or None without prices."""
        return self.moves.get(0)

    @property
    def saved(self) -> float | None:
        """What waiting for the planned start saved."""
        if self.cost is None or self.cost_asked is None:
            return None
        return self.cost_asked - self.cost

    def price(self, slots: Sequence[Slot]) -> None:
        """Work out the costs."""
        self.moves = moves(self.run.watts, self.run.start, slots)
        if self.asked:
            plan = Costs(self.run.watts, slots).at(self.asked)
            self.cost_asked = plan.cost if plan else None


@dataclass(frozen=True, slots=True)
class Row:
    """One run in the report."""

    start: datetime
    end: datetime
    program: int | None
    kwh: float
    cost: float | None
    extra: float | None  # more than it could have cost
    offset: int  # minutes to the better start
    scheduled: bool
    saved: float | None


@dataclass(frozen=True, slots=True)
class Totals:
    """Many runs together. The costs are of the runs with known prices."""

    runs: int
    kwh: float
    cost: float
    extra: float
    offset: float  # mean minutes to the better start, earlier is negative
    distance: float  # the same without the sign
    scheduled: int
    saved: float

    @property
    def percent(self) -> float:
        """The part of the cost that could have been avoided."""
        return 100 * self.extra / self.cost if self.cost else 0.0


@dataclass(frozen=True, slots=True)
class Report:
    """All about one appliance, its runs moved at most ``hours``."""

    hours: int
    rows: tuple[Row, ...]  # oldest first
    total: Totals
    months: dict[str, Totals]
    by_hours: dict[int, Totals]


def totals(rows: Iterable[Row]) -> Totals:
    """Add up."""
    items = list(rows)
    priced = [row for row in items if row.cost is not None]
    count = len(priced) or 1
    return Totals(
        runs=len(items),
        kwh=sum(row.kwh for row in items),
        cost=sum(row.cost or 0.0 for row in priced),
        extra=sum(row.extra or 0.0 for row in priced),
        offset=sum(row.offset for row in priced) / count,
        distance=sum(abs(row.offset) for row in priced) / count,
        scheduled=sum(row.scheduled for row in items),
        saved=sum(row.saved or 0.0 for row in items),
    )


def _rows(runs: Sequence[LoggedRun], jobs: Sequence[Job]) -> tuple[Row, ...]:
    return tuple(
        Row(
            start=item.run.start,
            end=item.end,
            program=item.program,
            kwh=item.run.kwh,
            cost=item.cost,
            extra=None if item.cost is None else item.cost - item.moves[job.offset],
            offset=job.offset,
            scheduled=item.asked is not None,
            saved=item.saved,
        )
        for item, job in zip(runs, jobs, strict=True)
    )


def build(
    before: Sequence[LoggedRun],
    runs: Sequence[LoggedRun],
    after: Sequence[LoggedRun],
    hours: int,
    zone: tzinfo,
) -> Report:
    """Report on ``runs``.

    ``before`` are the runs of the machine that comes first (the washer of a
    dryer), ``after`` those of the machine that comes next.
    """
    machines = [
        [Job(r.run.start, r.end - r.run.start, r.moves) for r in items]
        for items in (before, runs, after)
    ]
    link(machines[0], machines[1])
    link(machines[1], machines[2])
    tables: dict[int, tuple[Row, ...]] = {}
    for limit in sorted({*HOURS, hours}):
        arrange(machines, limit)
        tables[limit] = _rows(runs, machines[1])
    months: dict[str, list[Row]] = {}
    for row in tables[hours]:
        months.setdefault(row.start.astimezone(zone).strftime("%Y-%m"), []).append(row)
    return Report(
        hours=hours,
        rows=tables[hours],
        total=totals(tables[hours]),
        months={month: totals(rows) for month, rows in months.items()},
        by_hours={limit: totals(tables[limit]) for limit in HOURS},
    )
