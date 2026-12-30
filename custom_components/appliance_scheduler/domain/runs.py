"""Find the runs of an appliance in its measured power."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

ON_W = 20.0  # a started program; a lit display draws less
IDLE_W = 5.0  # standby
IDLE_FOR = timedelta(minutes=2)  # standby this long ends the run
MAX_GAP = timedelta(minutes=2)  # without readings: the run is not usable
MIN_LENGTH = timedelta(minutes=10)
MIN_KWH = 0.05

# When the power changed, and to what (None: no reading)
type Sample = tuple[datetime, float | None]


@dataclass(frozen=True, slots=True)
class Run:
    """One finished run: its mean power (W) in each minute from the start."""

    start: datetime
    watts: tuple[float, ...]

    @property
    def minutes(self) -> int:
        """The length."""
        return len(self.watts)

    @property
    def kwh(self) -> float:
        """The energy used."""
        return sum(self.watts) / 60000


@dataclass(frozen=True, slots=True)
class Found:
    """The finished runs, and from when to read again for the next ones."""

    runs: tuple[Run, ...]
    read_from: datetime


@dataclass(frozen=True, slots=True)
class _Piece:
    start: datetime
    end: datetime
    watts: float | None


def _per_minute(
    pieces: Sequence[_Piece], start: datetime, end: datetime
) -> list[float]:
    minutes = max(1, round((end - start).total_seconds() / 60))
    joules = [0.0] * minutes
    for piece in pieces:
        at = max(0.0, (piece.start - start).total_seconds())
        stop = min(minutes * 60.0, (piece.end - start).total_seconds())
        while at < stop:
            minute = int(at // 60)
            until = min(stop, (minute + 1) * 60.0)
            joules[minute] += (piece.watts or 0.0) * (until - at)
            at = until
    return [round(value / 60, 1) for value in joules]


def _run(pieces: Sequence[_Piece]) -> Run | None:
    active = [p for p in pieces if p.watts is not None and p.watts >= ON_W]
    if not active:
        return None
    start, end = active[0].start, active[-1].end
    inside = [p for p in pieces if p.end > start and p.start < end]
    # a gap right after the last power may hide the rest of the run
    gaps = [p for p in pieces if p.watts is None and start < p.end and p.start <= end]
    if any(p.end - p.start > MAX_GAP for p in gaps):
        return None
    if end - start < MIN_LENGTH:
        return None
    run = Run(start, tuple(_per_minute(inside, start, end)))
    return run if run.kwh >= MIN_KWH else None


def find_runs(samples: Sequence[Sample], end: datetime) -> Found:
    """Return the runs that had finished by ``end``.

    A sample's power lasts until the next sample.
    """
    runs: list[Run] = []
    pieces: list[_Piece] = []
    idle_since: datetime | None = None
    for index, (at, watts) in enumerate(samples):
        until = samples[index + 1][0] if index + 1 < len(samples) else end
        if until <= at:
            continue
        piece = _Piece(at, until, watts)
        if watts is None:  # neither running nor idle
            if pieces:
                pieces.append(piece)
            continue
        if watts < IDLE_W:
            if not pieces:
                continue
            idle_since = idle_since or at
            pieces.append(piece)
            if until - idle_since >= IDLE_FOR:
                if run := _run(pieces):
                    runs.append(run)
                pieces, idle_since = [], None
            continue
        idle_since = None
        pieces.append(piece)
    return Found(tuple(runs), pieces[0].start if pieces else end)
