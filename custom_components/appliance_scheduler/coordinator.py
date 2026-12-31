"""Plans the start, starts the appliance and learns its programs."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_time,
    async_track_state_change_event,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_NOTIFY,
    CONF_POWER,
    CONF_PRICE,
    CONF_REMOTE,
    DEFAULT_FINISH_HOUR,
    DOMAIN,
    HISTORY,
    LEARN_DELAY_S,
    RARE_AFTER,
    START_WAIT_S,
    STATUS_FAILED,
    STATUS_LEARNING,
    STATUS_NO_PLAN,
    STATUS_READY,
    STATUS_REMOTE_OFF,
    STATUS_RUNNING,
    STATUS_SCHEDULED,
    STATUS_STARTING,
    UPDATE_INTERVAL,
    WAKE_WAIT_S,
)
from .domain.planner import MINUTE, Costs, Plan, next_minute
from .domain.prices import Slot, read_prices
from .domain.programs import Program, learn
from .domain.runs import IDLE_FOR, IDLE_W, ON_W
from .history import async_read_runs, to_watts
from .memory import MemoryStore
from .messages import program_label, text
from .starter import Starter

_LOGGER = logging.getLogger(__name__)

SAME_RUN = timedelta(minutes=10)  # between our start and the run in the history

type SchedulerEntry = ConfigEntry[SchedulerCoordinator]


@dataclass(frozen=True, slots=True)
class Snapshot:
    """What the entities show."""

    status: str
    plan: Plan | None = None
    cost_now: float | None = None  # if it started now
    kwh: float | None = None
    timeline: tuple[dict[str, Any], ...] = ()


class SchedulerCoordinator(DataUpdateCoordinator[Snapshot]):
    """One appliance."""

    config_entry: SchedulerEntry

    def __init__(
        self, hass: HomeAssistant, entry: SchedulerEntry, store: MemoryStore
    ) -> None:
        """Set up from the entry."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
        )
        self.conf: dict[str, Any] = {**entry.data, **entry.options}
        self.store = store
        self.memory = store.memory
        self.language = hass.config.language or "en"
        self._starter = Starter(hass, self.conf)
        self._running = asyncio.Event()
        self._learning = asyncio.Lock()
        self._updating = asyncio.Lock()
        self._start_task: asyncio.Task[None] | None = None
        self._remote_warned = False
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._unsubs: list[CALLBACK_TYPE] = []

    # --- life cycle ----------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Follow the power, the prices and remote start."""
        power = self.conf[CONF_POWER]
        others = [e for e in (self.conf[CONF_PRICE], self.conf.get(CONF_REMOTE)) if e]
        self._unsubs += [
            async_track_state_change_event(self.hass, power, self._power_changed),
            async_track_state_change_event(self.hass, others, self._input_changed),
        ]
        self._follow_power(to_watts(self.hass.states.get(power)))
        self._later("learn", LEARN_DELAY_S, self._async_learn_now)

    async def async_shutdown(self) -> None:
        """Stop everything."""
        for unsub in (*self._unsubs, *self._timers.values()):
            unsub()
        self._unsubs.clear()
        self._timers.clear()
        if self._start_task:
            self._start_task.cancel()
        await super().async_shutdown()

    @callback
    def _later(self, name: str, seconds: float, action: Callable[..., Any]) -> None:
        self._stop_timer(name)

        async def fire(_now: datetime) -> None:
            self._timers.pop(name, None)
            await action()

        self._timers[name] = async_call_later(self.hass, seconds, fire)

    @callback
    def _stop_timer(self, name: str) -> None:
        if unsub := self._timers.pop(name, None):
            unsub()

    # --- following the machine -------------------------------------------------

    @callback
    def _power_changed(self, event: Event[EventStateChangedData]) -> None:
        self._follow_power(to_watts(event.data["new_state"]))

    @callback
    def _follow_power(self, watts: float | None) -> None:
        if watts is None:
            return
        if watts >= ON_W and not self._running.is_set():
            self._running.set()
            self.memory.failure = ""
            self.hass.async_create_task(self.async_refresh())
        if watts >= IDLE_W:
            self._stop_timer("idle")
        elif self._running.is_set() and "idle" not in self._timers:
            self._later("idle", IDLE_FOR.total_seconds(), self._async_run_ended)

    async def _async_run_ended(self) -> None:
        self._running.clear()
        self._later("learn", LEARN_DELAY_S, self._async_learn_now)
        await self.async_refresh()

    @callback
    def _input_changed(self, event: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.async_refresh())

    @property
    def running(self) -> bool:
        """Whether the appliance runs."""
        return self._running.is_set()

    @property
    def remote_ready(self) -> bool:
        """Whether the appliance can be started from here."""
        entity = self.conf.get(CONF_REMOTE)
        if not entity:
            return True
        state = self.hass.states.get(entity)
        return state is not None and state.state == STATE_ON

    @property
    def _remote_unknown(self) -> bool:
        entity = self.conf.get(CONF_REMOTE)
        state = self.hass.states.get(entity) if entity else None
        return state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    # --- programs ------------------------------------------------------------

    @property
    def programs(self) -> list[Program]:
        """The known programs, those with a name first, then the newest.

        One that ran only once, a while ago and has no name is left out.
        """
        recent = dt_util.utcnow() - RARE_AFTER
        return sorted(
            (
                p
                for p in self.memory.programs
                if p.name
                or p.count > 1
                or p.last > recent
                or p.number == self.memory.program
            ),
            key=lambda p: (not p.name, -p.last.timestamp()),
        )

    @property
    def program(self) -> Program | None:
        """The chosen program."""
        return next(
            (p for p in self.memory.programs if p.number == self.memory.program), None
        )

    def label(self, program: Program) -> str:
        """Return how a program is shown."""
        return program_label(program, self.language)

    async def _async_learn_now(self) -> None:
        async with self._learning:
            await self._async_learn()
        await self.async_refresh()

    async def _async_learn(self) -> None:
        memory, now = self.memory, dt_util.utcnow()
        found = await async_read_runs(
            self.hass, self.conf[CONF_POWER], memory.learned_until or now - HISTORY, now
        )
        for run in found.runs:
            if memory.last_run and run.start <= memory.last_run:
                continue
            ours = memory.started_at and abs(run.start - memory.started_at) < SAME_RUN
            learn(memory.programs, run, memory.started if ours else None)
            memory.last_run = run.start
        memory.learned_until = found.read_from
        if self.program is None and memory.programs:
            memory.program = max(memory.programs, key=lambda p: p.count).number
        self.store.save()

    async def async_choose(self, number: int) -> None:
        """Choose the program in the machine."""
        self.memory.program = number
        await self._async_changed()

    async def async_name(self, name: str) -> None:
        """Name the chosen program; the name of another one merges the two."""
        program = self.program
        if program is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_program"
            )
        program.name = name.strip()
        for other in list(self.memory.programs):
            same = other.name.casefold() == program.name.casefold()
            if program.name and same and other is not program:
                program.absorb(other)
                self.memory.programs.remove(other)
        await self._async_changed()

    # --- the window ------------------------------------------------------------

    async def async_set_window(
        self, *, earliest: datetime | None = None, finish_by: datetime | None = None
    ) -> None:
        """Change when it may run."""
        self.memory.earliest = earliest or self.memory.earliest
        self.memory.finish_by = finish_by or self.memory.finish_by
        await self._async_changed()

    def _roll_window(self, now: datetime) -> None:
        """Move a window that has passed to the coming days."""
        memory = self.memory
        if memory.earliest is None or memory.finish_by is None:
            local = dt_util.as_local(now)
            finish = local.replace(
                hour=DEFAULT_FINISH_HOUR, minute=0, second=0, microsecond=0
            )
            memory.earliest = next_minute(now)
            memory.finish_by = dt_util.as_utc(finish)
        if memory.scheduled or memory.finish_by > now:
            return
        # on the local clock, so the times stay the same when the clocks change
        finish = dt_util.as_local(memory.finish_by)
        earliest = dt_util.as_local(memory.earliest)
        while finish <= now:
            finish += timedelta(days=1)
            earliest += timedelta(days=1)
        memory.finish_by = dt_util.as_utc(finish)
        memory.earliest = dt_util.as_utc(earliest)
        self.store.save()

    async def _async_changed(self) -> None:
        self.store.save()
        await self.async_refresh()

    # --- scheduling --------------------------------------------------------------

    async def async_schedule(self) -> None:
        """Start by itself at the planned time."""
        await self.async_refresh()
        problem = None
        if self.running:
            problem = "running"
        elif self.program is None:
            problem = "no_program"
        elif not self.remote_ready:
            problem = "remote_off"
        elif self.data.plan is None:
            problem = "no_plan"
        if problem:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key=problem
            )
        self.memory.scheduled = True
        self.memory.failure = ""
        self._remote_warned = False
        await self._async_changed()

    async def async_cancel(self) -> None:
        """Do not start by itself."""
        self.memory.scheduled = False
        self.memory.failure = ""
        if self._start_task:
            self._start_task.cancel()
            self._start_task = None
        await self._async_changed()

    @property
    def starting(self) -> bool:
        """Whether a start is under way."""
        return self._start_task is not None and not self._start_task.done()

    async def _async_fail(self, reason: str) -> None:
        self.memory.scheduled = False
        self.memory.failure = reason
        self.store.save()
        await self._async_notify(reason)

    async def _async_notify(self, reason: str) -> None:
        _LOGGER.warning("%s: %s", self.config_entry.title, text("en", reason))
        if not (entity := self.conf.get(CONF_NOTIFY)):
            return
        try:
            await self.hass.services.async_call(
                "notify",
                "send_message",
                {
                    "entity_id": entity,
                    "title": self.config_entry.title,
                    "message": text(self.language, reason),
                },
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not notify %s: %s", entity, err)

    async def _async_run(self) -> None:
        """Start the appliance and see that it runs."""
        memory = self.memory
        memory.started, memory.started_at = memory.program, dt_util.utcnow()
        if not self.remote_ready:
            await self._async_fail("remote_off")
        elif await self._starter.async_start(self._async_wait, self._async_pause):
            memory.scheduled = False
            self.store.save()
        else:
            await self._async_fail("no_start")
        self._start_task = None
        await self.async_refresh()

    async def _async_wait(self) -> bool:
        try:
            async with asyncio.timeout(START_WAIT_S):
                await self._running.wait()
        except TimeoutError:
            return False
        return True

    async def _async_pause(self) -> None:
        await asyncio.sleep(WAKE_WAIT_S)

    # --- planning ----------------------------------------------------------------

    def _slots(self) -> list[Slot]:
        state = self.hass.states.get(self.conf[CONF_PRICE])
        return read_prices(state.attributes) if state else []

    def _plan(self, costs: Costs, now: datetime) -> Plan | None:
        memory = self.memory
        if memory.earliest is None or memory.finish_by is None:
            return None
        plan = costs.cheapest(max(memory.earliest, now), memory.finish_by)
        latest = memory.finish_by - costs.length
        if plan is None and memory.scheduled and now <= latest:
            # No prices. The laundry still has to be done in time.
            return Plan(latest, memory.finish_by, None, True)
        return plan

    def _timeline(
        self, slots: list[Slot], costs: Costs, plan: Plan | None, now: datetime
    ) -> tuple[dict[str, Any], ...]:
        """Return the window for a chart: the price and the planned power."""
        memory = self.memory
        if memory.earliest is None or memory.finish_by is None:
            return ()
        first = max(memory.earliest, now)
        return tuple(
            {
                "start": slot.start.isoformat(),
                "price": round(slot.price, 5),
                "forecast": slot.forecast,
                "power": round(costs.mean_watts(plan.start, slot.start, slot.end))
                if plan
                else 0,
            }
            for slot in slots
            if slot.end > first and slot.start < memory.finish_by
        )

    async def _async_update_data(self) -> Snapshot:
        # one at a time: an older one must not overwrite what a newer one saw
        async with self._updating:
            return await self._async_snapshot()

    async def _async_snapshot(self) -> Snapshot:
        now = dt_util.utcnow()
        memory = self.memory
        if self.running and memory.scheduled and not self.starting:
            memory.scheduled = False  # somebody started it by hand
            self.store.save()
        self._roll_window(now)
        program = self.program
        if program is None:
            return Snapshot(STATUS_RUNNING if self.running else STATUS_LEARNING)
        slots = self._slots()
        costs = Costs(program.profile, slots)
        due = self.data.plan if self.data and memory.scheduled else None
        if self.starting:
            plan = self.data.plan
        elif due and due.start <= now < due.start + 2 * MINUTE:
            plan = due
            self._start_task = self.config_entry.async_create_background_task(
                self.hass, self._async_run(), f"{self.name} start", eager_start=False
            )
        else:
            plan = self._plan(costs, now)
            if memory.scheduled and plan is None:
                await self._async_fail("too_late")
        await self._async_check_remote()
        self._set_start_timer(plan, now)
        immediately = costs.at(next_minute(now))
        return Snapshot(
            status=self._status(plan),
            plan=plan,
            cost_now=immediately.cost if immediately else None,
            kwh=sum(program.profile) / 60000,
            timeline=self._timeline(slots, costs, plan, now),
        )

    def _status(self, plan: Plan | None) -> str:
        if self.starting:
            return STATUS_STARTING
        if self.running:
            return STATUS_RUNNING
        if self.memory.failure:
            return STATUS_FAILED
        if not self.remote_ready:
            return STATUS_REMOTE_OFF
        if self.memory.scheduled:
            return STATUS_SCHEDULED
        return STATUS_READY if plan else STATUS_NO_PLAN

    async def _async_check_remote(self) -> None:
        """Tell once if somebody opened the door after it was scheduled."""
        if not self.memory.scheduled or self.starting or self._remote_unknown:
            return
        if self.remote_ready:
            self._remote_warned = False
        elif not self._remote_warned:
            self._remote_warned = True
            await self._async_notify("remote_off")

    @callback
    def _set_start_timer(self, plan: Plan | None, now: datetime) -> None:
        self._stop_timer("start")
        if not self.memory.scheduled or self.starting or not plan:
            return

        async def due(_now: datetime) -> None:
            self._timers.pop("start", None)
            await self.async_refresh()

        self._timers["start"] = async_track_point_in_time(
            self.hass, due, max(plan.start, now)
        )
