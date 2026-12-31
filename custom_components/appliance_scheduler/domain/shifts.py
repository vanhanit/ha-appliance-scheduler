"""What past runs could have cost a little earlier or later.

All runs are moved together, so the result is a schedule that would have been
possible: the runs of a machine keep their order and do not overlap, and the
laundry is not dried before it is washed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .planner import Costs
from .prices import Slot

STEP = 5  # minutes between the starts that are tried
LONGEST = 12  # hours
GAP = timedelta(minutes=5)  # to empty and fill the machine
SAME_LAUNDRY = timedelta(hours=24)  # from washed to dried
OVERLAP = timedelta(minutes=3)  # between the meters of two machines
TIE = 1e-7  # per minute: of equal costs, the smallest move
ROUNDS = 12

# Cost by how many minutes the run is moved
type Moves = Mapping[int, float]


def moves(watts: Sequence[float], start: datetime, slots: Sequence[Slot]) -> Moves:
    """Return the cost of every move, where the prices are known."""
    costs = Costs(watts, slots)
    result: dict[int, float] = {}
    for offset in range(-LONGEST * 60, LONGEST * 60 + 1, STEP):
        plan = costs.at(start + timedelta(minutes=offset))
        if plan and plan.cost is not None and not plan.forecast:
            result[offset] = plan.cost
    return result


@dataclass(slots=True)
class Job:
    """A run that can be moved. Without its own cost it stays where it is."""

    start: datetime
    length: timedelta
    moves: Moves
    offset: int = 0
    before: list[Job] = field(default_factory=list)  # end before this one starts
    after: list[Job] = field(default_factory=list)  # start after this one ends

    @property
    def end(self) -> datetime:
        """When it ended."""
        return self.start + self.length

    def options(self, hours: float) -> list[tuple[int, float]]:
        """Return the moves inside the limit and their costs."""
        if 0 not in self.moves:
            return [(0, 0.0)]
        return [(o, c) for o, c in self.moves.items() if abs(o) <= hours * 60]


def _gap(first: Job, second: Job) -> timedelta:
    """Return the time needed between two runs, never more than there was."""
    return min(GAP, second.start - first.end)


def link(washers: Sequence[Job], dryers: Sequence[Job]) -> None:
    """Tie each drying to the wash that had ended last before it."""
    for dryer in dryers:
        done = [
            wash
            for wash in washers
            if wash.end - OVERLAP <= dryer.start <= wash.end + SAME_LAUNDRY
        ]
        if done:
            wash = max(done, key=lambda job: job.end)
            dryer.before.append(wash)
            wash.after.append(dryer)


def _bounds(job: Job) -> tuple[float, float]:
    """How far the runs of other machines let this one move, in minutes."""
    earliest, latest = float("-inf"), float("inf")
    for other in job.before:
        free = job.start - other.end - _gap(other, job)
        earliest = max(earliest, other.offset - free.total_seconds() / 60)
    for other in job.after:
        free = other.start - job.end - _gap(job, other)
        latest = min(latest, other.offset + free.total_seconds() / 60)
    return earliest, latest


def _improve(jobs: Sequence[Job], hours: float) -> None:
    """Find the cheapest moves of one machine's runs, the others standing still.

    Runs in time order: for every move of a run, the cheapest way to place it
    and all before it.
    """
    tables: list[tuple[list[int], list[float], list[int]]] = []
    for index, job in enumerate(jobs):
        earliest, latest = _bounds(job)
        room = 0.0
        if index:
            previous = jobs[index - 1]
            free = job.start - previous.end - _gap(previous, job)
            room = free.total_seconds() / 60
        offsets: list[int] = []
        totals: list[float] = []
        chosen: list[int] = []
        at, best, best_at = 0, float("inf"), -1
        for offset, cost in job.options(hours):
            if not earliest <= offset <= latest:
                continue
            total = cost + TIE * abs(offset)
            if index:
                before_offsets, before_totals, _ = tables[-1]
                while at < len(before_offsets) and before_offsets[at] <= offset + room:
                    if before_totals[at] < best:
                        best, best_at = before_totals[at], at
                    at += 1
                if best_at < 0:
                    continue
                total += best
            offsets.append(offset)
            totals.append(total)
            chosen.append(best_at)
        tables.append((offsets, totals, chosen))
    if not jobs:
        return
    at = min(range(len(tables[-1][1])), key=tables[-1][1].__getitem__)
    for job, (offsets, _, chosen) in zip(reversed(jobs), reversed(tables), strict=True):
        job.offset = offsets[at]
        at = chosen[at]


def arrange(machines: Sequence[Sequence[Job]], hours: float) -> None:
    """Move the runs of all machines, at most ``hours``, to cost the least.

    Give the machine that comes last (the dryer) last. One machine is improved
    at a time from the runs as they were, so every step is possible and none
    costs more than the one before.
    """
    for jobs in machines:
        for job in jobs:
            job.offset = 0
    for _ in range(ROUNDS):
        old = [job.offset for jobs in machines for job in jobs]
        for jobs in reversed(machines):
            _improve(jobs, hours)
        if old == [job.offset for jobs in machines for job in jobs]:
            return
