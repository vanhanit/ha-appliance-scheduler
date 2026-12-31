"""The plan, and what the runs did and could have cost."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfEnergy, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import STATUSES
from .coordinator import SchedulerCoordinator, SchedulerEntry, Snapshot
from .domain.report import Report, Totals
from .entity import SchedulerEntity

PARALLEL_UPDATES = 0
SHOWN_RUNS = 100  # in the attributes; the action get_runs returns all


def _saving(data: Snapshot) -> float | None:
    if data.plan is None or data.plan.cost is None or data.cost_now is None:
        return None
    return round(data.cost_now - data.plan.cost, 3)


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


@dataclass(frozen=True, kw_only=True)
class SchedulerSensorDescription(SensorEntityDescription):
    """How to read a sensor's value."""

    value: Callable[[Snapshot], str | float | datetime | None]
    attributes: Callable[[Snapshot], dict[str, Any]] | None = None
    money: bool = False


SENSORS = (
    SchedulerSensorDescription(
        key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUSES,
        value=lambda data: data.status,
    ),
    SchedulerSensorDescription(
        key="planned_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: data.plan.start if data.plan else None,
        attributes=lambda data: {
            "forecast": bool(data.plan and data.plan.forecast),
            "timeline": list(data.timeline),
        },
    ),
    SchedulerSensorDescription(
        key="planned_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: data.plan.end if data.plan else None,
    ),
    SchedulerSensorDescription(
        key="cost",
        money=True,
        value=lambda data: _rounded(data.plan.cost if data.plan else None),
    ),
    SchedulerSensorDescription(
        key="cost_now", money=True, value=lambda data: _rounded(data.cost_now)
    ),
    SchedulerSensorDescription(key="saving", money=True, value=_saving),
    SchedulerSensorDescription(
        key="energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value=lambda data: _rounded(data.kwh),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SchedulerEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(
        [
            *(SchedulerSensor(entry.runtime_data, item) for item in SENSORS),
            *(ReportSensor(entry.runtime_data, item) for item in REPORT_SENSORS),
        ]
    )


class SchedulerSensor(SchedulerEntity, SensorEntity):
    """A part of the plan."""

    entity_description: SchedulerSensorDescription
    _unrecorded_attributes = frozenset({"timeline"})

    def __init__(
        self, coordinator: SchedulerCoordinator, description: SchedulerSensorDescription
    ) -> None:
        """Set up from the description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.money:
            self._attr_native_unit_of_measurement = coordinator.hass.config.currency
            self._attr_suggested_display_precision = 3

    @property
    def native_value(self) -> str | float | datetime | None:
        """The value."""
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """More about the plan."""
        read = self.entity_description.attributes
        return read(self.coordinator.data) if read else None


def _totals_dict(totals: Totals) -> dict[str, Any]:
    return {
        "runs": totals.runs,
        "kwh": round(totals.kwh, 2),
        "cost": round(totals.cost, 3),
        "extra": round(totals.extra, 3),
        "percent": round(totals.percent, 1),
        "offset": round(totals.offset),
        "distance": round(totals.distance),
        "scheduled": totals.scheduled,
        "saved": round(totals.saved, 3),
    }


def _this_month(report: Report) -> float:
    month = report.months.get(dt_util.now().strftime("%Y-%m"))
    return month.cost if month else 0.0


def _last_cost(report: Report) -> float | None:
    return report.rows[-1].cost if report.rows else None


@dataclass(frozen=True, kw_only=True)
class ReportSensorDescription(SensorEntityDescription):
    """How to read a value from the report."""

    value: Callable[[Report], float | None]
    attributes: Callable[[SchedulerCoordinator, Report], dict[str, Any]] | None = None
    money: bool = True


REPORT_SENSORS = (
    ReportSensorDescription(
        key="last_run_cost",
        value=_last_cost,
        attributes=lambda coordinator, report: {
            "runs": [
                coordinator.row_dict(row) for row in reversed(report.rows[-SHOWN_RUNS:])
            ]
        },
    ),
    ReportSensorDescription(
        key="month_cost",
        value=_this_month,
        attributes=lambda _, report: {
            "months": [
                {"month": month, **_totals_dict(totals)}
                for month, totals in sorted(report.months.items(), reverse=True)
            ]
        },
    ),
    ReportSensorDescription(
        key="avoidable",
        value=lambda report: report.total.extra,
        attributes=lambda _, report: {
            **_totals_dict(report.total),
            "since": report.rows[0].start.isoformat() if report.rows else None,
            "by_hours": [
                {"hours": hours, **_totals_dict(totals)}
                for hours, totals in report.by_hours.items()
            ],
        },
    ),
    ReportSensorDescription(
        key="ideal_offset",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value=lambda report: report.total.offset,
        attributes=lambda _, report: {"distance": round(report.total.distance)},
        money=False,
    ),
    ReportSensorDescription(
        key="saved_total",
        value=lambda report: report.total.saved,
        attributes=lambda _, report: {"scheduled": report.total.scheduled},
    ),
)


class ReportSensor(SchedulerEntity, SensorEntity):
    """What the runs did or could have cost."""

    entity_description: ReportSensorDescription
    _unrecorded_attributes = frozenset({"runs", "months", "by_hours"})

    def __init__(
        self, coordinator: SchedulerCoordinator, description: ReportSensorDescription
    ) -> None:
        """Set up from the description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.money:
            self._attr_native_unit_of_measurement = coordinator.hass.config.currency
            self._attr_suggested_display_precision = 2

    @property
    def native_value(self) -> float | None:
        """The value."""
        report = self.coordinator.report
        value = self.entity_description.value(report) if report else None
        return None if value is None else round(value, 4)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The details."""
        report, read = self.coordinator.report, self.entity_description.attributes
        return read(self.coordinator, report) if report and read else None
