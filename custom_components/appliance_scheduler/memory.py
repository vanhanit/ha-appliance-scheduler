"""What is kept across restarts: the programs and the user's choices."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DEFAULT_HOURS, DOMAIN, STORAGE_VERSION
from .domain.programs import Program

SAVE_DELAY = 5
TIMES = ("earliest", "finish_by", "learned_until", "last_run", "started_at")


@dataclass(slots=True)
class Memory:
    """Everything kept between restarts."""

    programs: list[Program] = field(default_factory=list)
    program: int | None = None  # the chosen one
    earliest: datetime | None = None
    finish_by: datetime | None = None
    scheduled: bool = False
    failure: str = ""  # why the last scheduled start failed
    learned_until: datetime | None = None
    last_run: datetime | None = None  # start of the newest learned run
    started: int | None = None  # the program we started last
    started_at: datetime | None = None
    hours: int = DEFAULT_HOURS  # how far the report moves the runs

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe dict."""
        times = {
            key: value.isoformat() if (value := getattr(self, key)) else None
            for key in TIMES
        }
        return {
            "programs": [program.to_dict() for program in self.programs],
            "program": self.program,
            "scheduled": self.scheduled,
            "failure": self.failure,
            "started": self.started,
            "hours": self.hours,
            **times,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Memory:
        """Read a stored dict."""
        times = {
            key: datetime.fromisoformat(data[key]) if data.get(key) else None
            for key in TIMES
        }
        return cls(
            programs=[Program.from_dict(item) for item in data["programs"]],
            program=data["program"],
            scheduled=data["scheduled"],
            failure=data["failure"],
            started=data["started"],
            hours=data.get("hours", DEFAULT_HOURS),
            **times,
        )


class MemoryStore:
    """The memory on disk."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """One file per appliance."""
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}"
        )
        self.memory = Memory()

    async def async_load(self) -> None:
        """Read the file, if there is one."""
        if data := await self._store.async_load():
            self.memory = Memory.from_dict(data)

    def save(self) -> None:
        """Write soon."""
        self._store.async_delay_save(self.memory.to_dict, SAVE_DELAY)

    async def async_save_now(self) -> None:
        """Write now."""
        await self._store.async_save(self.memory.to_dict())

    async def async_remove(self) -> None:
        """Delete the file."""
        await self._store.async_remove()
