"""Group runs that look alike into programs."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import zip_longest
from typing import Any

from .runs import Run

KEEP_RUNS = 8  # the newest runs a program's profile is the mean of
BLOCK = 10  # minutes; heating rarely starts at the same minute twice

# How different two runs of the same program can be. A dryer runs until the
# laundry is dry, so length and energy vary with the load.
LENGTH_SHARE, LENGTH_MIN = 0.15, 8.0
ENERGY_SHARE, ENERGY_MIN = 0.20, 0.08
SHAPE = 0.30
TRUST = 3.0  # how different a run can be from the program the user said it is


def _blocks(watts: Iterable[float]) -> list[float]:
    values = list(watts)
    return [sum(values[n : n + BLOCK]) for n in range(0, len(values), BLOCK)]


def mean_profile(runs: Iterable[Run]) -> tuple[float, ...]:
    """Return the mean power in each minute, for a run of mean length.

    The cost of a start is linear in the power, so the mean of the runs gives
    the expected cost, also when they heat at slightly different times.
    """
    items = list(runs)
    length = round(sum(run.minutes for run in items) / len(items))
    means = [
        sum(column) / len(items)
        for column in zip_longest(*(run.watts for run in items), fillvalue=0.0)
    ]
    kept = means[:length]
    lost = sum(means[length:])
    if lost and length:  # the energy of the longer runs belongs to the end
        tail = min(BLOCK, length)
        kept[-tail:] = [value + lost / tail for value in kept[-tail:]]
    return tuple(round(value, 1) for value in kept)


def difference(known: Run, run: Run) -> float:
    """How different two runs are; at most 1 for the same program."""
    minutes, kwh = known.minutes, known.kwh
    length = abs(minutes - run.minutes) / max(LENGTH_MIN, LENGTH_SHARE * minutes)
    energy = abs(kwh - run.kwh) / max(ENERGY_MIN, ENERGY_SHARE * kwh)
    pairs = list(zip_longest(_blocks(known.watts), _blocks(run.watts), fillvalue=0.0))
    shape = sum(abs(a - b) for a, b in pairs) / (sum(a + b for a, b in pairs) or 1.0)
    return max(length, energy, shape / SHAPE)


@dataclass(slots=True)
class Program:
    """A program the appliance has run."""

    number: int
    runs: list[Run] = field(default_factory=list)
    count: int = 0
    name: str = ""

    @property
    def profile(self) -> tuple[float, ...]:
        """The expected power (W) in each minute."""
        return mean_profile(self.runs)

    @property
    def last(self) -> datetime:
        """When it last ran."""
        return max(run.start for run in self.runs)

    def difference(self, run: Run) -> float:
        """How different a run is from the one it looks most like.

        Some programs adapt to the load, so their runs differ more from each
        other than from the next one like them.
        """
        return min(difference(known, run) for known in self.runs)

    def absorb(self, other: Program) -> None:
        """Take over the runs of a program that turned out to be the same."""
        runs = {run.start: run for run in (*self.runs, *other.runs)}
        self.runs = sorted(runs.values(), key=lambda r: r.start)[-KEEP_RUNS:]
        self.count += other.count

    def add(self, run: Run) -> None:
        """Learn from a run."""
        self.runs = sorted([*self.runs, run], key=lambda r: r.start)[-KEEP_RUNS:]
        self.count += 1

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe dict."""
        return {
            "number": self.number,
            "count": self.count,
            "name": self.name,
            "runs": [[run.start.isoformat(), list(run.watts)] for run in self.runs],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Program:
        """Read a stored dict."""
        return cls(
            number=int(data["number"]),
            count=int(data["count"]),
            name=str(data["name"]),
            runs=[
                Run(datetime.fromisoformat(start), tuple(map(float, watts)))
                for start, watts in data["runs"]
            ],
        )


def recognise(programs: Iterable[Program], run: Run) -> int | None:
    """Return the number of the program a run looks like, if any."""
    scores = {p.number: p.difference(run) for p in programs}
    best = min(scores, key=lambda number: scores[number], default=None)
    return best if best is not None and scores[best] <= 1 else None


def learn(programs: list[Program], run: Run, chosen: int | None = None) -> Program:
    """Add a run to the program it looks like, or to a new one.

    ``chosen`` is the program the user said it is. It is trusted unless the
    run looks nothing like it, as the wrong one may have been picked.
    """
    scores = {p.number: p.difference(run) for p in programs}
    best = min(scores, key=lambda number: scores[number], default=0)
    if chosen is not None and scores.get(chosen, TRUST + 1) <= TRUST:
        best = chosen
    elif not scores or scores[best] > 1:
        program = Program(max(scores, default=0) + 1)
        programs.append(program)
        best = program.number
    program = next(p for p in programs if p.number == best)
    program.add(run)
    return program
