"""The log of finished runs, kept in a file of its own."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_VERSION
from .domain.report import LoggedRun
from .domain.runs import Run

KEEP = timedelta(days=366)
SAME = timedelta(minutes=2)
SAVE_DELAY = 5


class RunLog:
    """The runs of one appliance, oldest first."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """One file per appliance."""
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.runs"
        )
        self.runs: list[LoggedRun] = []
        self.filled = False  # whether the history has been read

    async def async_load(self) -> None:
        """Read the file, if there is one."""
        if data := await self._store.async_load():
            self.filled = True
            self.runs = [
                LoggedRun(
                    Run(datetime.fromisoformat(start), tuple(map(float, watts))),
                    program,
                    datetime.fromisoformat(asked) if asked else None,
                )
                for start, watts, program, asked in data["runs"]
            ]

    def _to_dict(self) -> dict[str, Any]:
        return {
            "runs": [
                [
                    item.run.start.isoformat(),
                    list(item.run.watts),
                    item.program,
                    item.asked.isoformat() if item.asked else None,
                ]
                for item in self.runs
            ]
        }

    def find(self, start: datetime) -> LoggedRun | None:
        """Return the run that started then."""
        return next((r for r in self.runs if abs(r.run.start - start) < SAME), None)

    def add(self, item: LoggedRun) -> None:
        """Add a run, unless it is there already."""
        if self.find(item.run.start):
            return
        self.runs.append(item)
        self.runs.sort(key=lambda r: r.run.start)
        newest = self.runs[-1].run.start
        self.runs = [r for r in self.runs if r.run.start > newest - KEEP]

    def renumber(self, old: int, new: int) -> None:
        """Follow two programs that became one."""
        for item in self.runs:
            if item.program == old:
                item.program = new

    def save(self) -> None:
        """Write soon."""
        self.filled = True
        self._store.async_delay_save(self._to_dict, SAVE_DELAY)

    async def async_save_now(self) -> None:
        """Write now, if there is anything to keep."""
        if self.filled:
            await self._store.async_save(self._to_dict())

    async def async_remove(self) -> None:
        """Delete the file."""
        await self._store.async_remove()
