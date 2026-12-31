"""When a run that the scheduler started would have started without it."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

LEAD = timedelta(minutes=10)  # from the start command to the power
LAG = timedelta(minutes=1)

# When a state began, and the state
type States = Sequence[tuple[datetime, str]]


def asked_at(
    start: datetime, status: States, schedule: States, earliest: States
) -> datetime | None:
    """Return when the user asked for the run, or None if it was not scheduled.

    It is when the switch was turned on, or the earliest start if that is later.
    A restart in between makes the switch unavailable for a while, but not off.
    """
    if not any(
        s == "starting" and start - LEAD <= at <= start + LAG for at, s in status
    ):
        return None
    on: datetime | None = None
    for at, state in schedule:
        if at >= start:  # it switches itself off when the run starts
            break
        if state == "off":
            on = None
        elif state == "on" and on is None:
            on = at
    if on is None:
        return None
    wanted = on
    for at, state in earliest:
        if at > start:
            break
        try:
            wanted = datetime.fromisoformat(state)
        except ValueError:
            continue
    return min(max(on, wanted), start)
