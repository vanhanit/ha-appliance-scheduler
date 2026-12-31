"""Diagnostics: the programs and the plan."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import SchedulerEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SchedulerEntry
) -> dict[str, Any]:
    """Return what the scheduler knows."""
    coordinator = entry.runtime_data
    return {
        "config": coordinator.conf,
        "memory": coordinator.memory.to_dict(),
        "snapshot": asdict(coordinator.data),
        "running": coordinator.running,
        "report": asdict(coordinator.report) if coordinator.report else None,
    }
