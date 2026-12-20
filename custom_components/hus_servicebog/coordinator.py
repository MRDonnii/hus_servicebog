"""Coordinator and persistent store management for Husets Servicebog."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_SOON_THRESHOLD_PCT,
    CONF_TASKS,
    DEFAULT_SOON_THRESHOLD_PCT,
    DOMAIN,
    METRIC_CYCLES,
    METRIC_DAYS,
    METRIC_RUNTIME_HOURS,
    STORAGE_VERSION,
    UPDATE_INTERVAL_MINUTES,
)
from .engine import (
    ServicebogSummary,
    TaskConfig,
    TaskRuntimeState,
    TaskSnapshot,
    evaluate_task,
    is_state_active,
    summarize_tasks,
)


def get_entry_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return effective configuration from options with fallback to data."""
    merged: dict[str, Any] = dict(entry.data)
    merged.update(entry.options)
    return merged


class HusServicebogCoordinator:
    """Manage task states, entity tracking, persistence, and snapshots."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal_name = f"{DOMAIN}_update_{entry.entry_id}"
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{entry.entry_id}",
        )
        self._unsubscribers: list[CALLBACK_TYPE] = []
        self._tasks: dict[str, TaskConfig] = {}
        self._runtime: dict[str, TaskRuntimeState] = {}
        self._entity_to_tasks: dict[str, list[str]] = {}
        self._default_soon_pct: float = float(DEFAULT_SOON_THRESHOLD_PCT)
        self._summary: ServicebogSummary = summarize_tasks({})
        self._dirty: bool = False

    @property
    def tasks(self) -> dict[str, TaskConfig]:
        """Return configured tasks keyed by task_id."""
        return self._tasks

    @property
    def summary(self) -> ServicebogSummary:
        """Return latest computed summary."""
        return self._summary

    def get_snapshot(self, task_id: str) -> TaskSnapshot | None:
        """Return latest snapshot for a task."""
        return self._summary.snapshots.get(task_id)

    async def async_start(self) -> None:
        """Load persisted state, bind listeners, and compute initial summary."""
        now = dt_util.utcnow()
        cfg = get_entry_config(self.entry)
        self._default_soon_pct = float(cfg.get(CONF_SOON_THRESHOLD_PCT, DEFAULT_SOON_THRESHOLD_PCT))

        raw_tasks = cfg.get(CONF_TASKS, [])
        self._tasks = {}
        self._entity_to_tasks = {}
        for item in raw_tasks:
            task = TaskConfig.from_dict(item)
            self._tasks[task.task_id] = task
            if task.source_entity and task.metric_type in (METRIC_RUNTIME_HOURS, METRIC_CYCLES):
                self._entity_to_tasks.setdefault(task.source_entity, []).append(task.task_id)

        stored = await self._store.async_load() or {}
        stored_tasks = stored.get("tasks", {}) if isinstance(stored, dict) else {}

        self._runtime = {}
        for task_id, task in self._tasks.items():
            state = TaskRuntimeState.from_storage(stored_tasks.get(task_id), now)
            if task.source_entity and task.metric_type in (METRIC_RUNTIME_HOURS, METRIC_CYCLES):
                ha_state = self.hass.states.get(task.source_entity)
                active = (
                    is_state_active(ha_state.state, ha_state.attributes)
                    if ha_state is not None
                    else False
                )
                state.last_source_active = active
                if active and task.metric_type == METRIC_RUNTIME_HOURS:
                    state.active_since = now
            self._runtime[task_id] = state

        # Preserve historical data for tasks that still exist; save if new tasks were initialized
        if any(task_id not in stored_tasks for task_id in self._tasks):
            await self._async_save()

        if self._entity_to_tasks:
            self._unsubscribers.append(
                async_track_state_change_event(
                    self.hass,
                    list(self._entity_to_tasks.keys()),
                    self._handle_source_state_change,
                )
            )

        self._unsubscribers.append(
            async_track_time_interval(
                self.hass,
                self._handle_periodic_tick,
                timedelta(minutes=UPDATE_INTERVAL_MINUTES),
            )
        )

        self._recompute(now)

    async def async_stop(self) -> None:
        """Unsubscribe listeners and flush pending runtime to storage."""
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

        now = dt_util.utcnow()
        changed = False
        for task_id, task in self._tasks.items():
            if task.metric_type == METRIC_RUNTIME_HOURS:
                added = self._runtime[task_id].flush_active_runtime(now)
                if added > 0:
                    changed = True
                self._runtime[task_id].active_since = None

        if changed or self._dirty:
            await self._async_save()

    @callback
    def _handle_source_state_change(self, event: Event[EventStateChangedData]) -> None:
        """React to state changes on tracked source entities."""
        entity_id = event.data["entity_id"]
        new_state = event.data["new_state"]
        task_ids = self._entity_to_tasks.get(entity_id, [])
        if not task_ids:
            return

        now = dt_util.utcnow()
        now_active = (
            is_state_active(new_state.state, new_state.attributes)
            if new_state is not None
            else False
        )
        should_save = False

        for task_id in task_ids:
            task = self._tasks[task_id]
            runtime = self._runtime[task_id]
            prev_active = runtime.last_source_active

            if task.metric_type == METRIC_RUNTIME_HOURS:
                if now_active:
                    if runtime.active_since is None:
                        runtime.active_since = now
                else:
                    if runtime.active_since is not None:
                        added = runtime.flush_active_runtime(now)
                        runtime.active_since = None
                        if added > 0:
                            should_save = True
            elif task.metric_type == METRIC_CYCLES and now_active and prev_active is False:
                runtime.cycles += 1
                should_save = True

            runtime.last_source_active = now_active

        self._recompute(now)
        if should_save:
            self._dirty = True
            self.hass.async_create_task(self._async_save())
        async_dispatcher_send(self.hass, self.signal_name)

    async def _handle_periodic_tick(self, now: datetime) -> None:
        """Periodic tick for calendar days and active runtime accumulation."""
        changed = False
        for task_id, task in self._tasks.items():
            if task.metric_type == METRIC_RUNTIME_HOURS:
                added = self._runtime[task_id].flush_active_runtime(now)
                if added > 0:
                    changed = True

        self._recompute(now)
        if changed or self._dirty:
            await self._async_save()
        async_dispatcher_send(self.hass, self.signal_name)

    def _recompute(self, now: datetime) -> None:
        """Recompute all task snapshots and global summary."""
        snapshots: dict[str, TaskSnapshot] = {}
        for task_id, task in self._tasks.items():
            snapshots[task_id] = evaluate_task(
                task,
                self._runtime[task_id],
                now,
                default_soon_pct=self._default_soon_pct,
            )
        self._summary = summarize_tasks(snapshots)

    async def async_complete_task(self, task_id: str, note: str = "") -> TaskSnapshot:
        """Mark a task as completed, reset counters, and log history."""
        if task_id not in self._tasks:
            raise ServiceValidationError(f"Ukendt opgave: {task_id}")

        now = dt_util.utcnow()
        task = self._tasks[task_id]
        runtime = self._runtime[task_id]

        if task.metric_type == METRIC_RUNTIME_HOURS:
            runtime.flush_active_runtime(now)

        current_snapshot = evaluate_task(task, runtime, now, self._default_soon_pct)
        runtime.mark_completed(now, used_at_completion=current_snapshot.used, note=note)

        # If tracked entity is currently active, keep active_since at now
        if task.metric_type == METRIC_RUNTIME_HOURS and runtime.last_source_active:
            runtime.active_since = now

        self._recompute(now)
        await self._async_save()
        async_dispatcher_send(self.hass, self.signal_name)
        return self._summary.snapshots[task_id]

    async def async_snooze_task(self, task_id: str, days: int) -> TaskSnapshot:
        """Snooze a task by the requested number of days."""
        if task_id not in self._tasks:
            raise ServiceValidationError(f"Ukendt opgave: {task_id}")
        if days < 1:
            raise ServiceValidationError("Antal snooze-dage skal være mindst 1.")

        now = dt_util.utcnow()
        task = self._tasks[task_id]
        runtime = self._runtime[task_id]

        current_due_at: datetime | None = None
        if task.metric_type == METRIC_DAYS:
            current_due_at = runtime.last_completed + timedelta(days=task.target)

        runtime.snooze(now, days=days, current_due_at=current_due_at)
        self._recompute(now)
        await self._async_save()
        async_dispatcher_send(self.hass, self.signal_name)
        return self._summary.snapshots[task_id]

    async def _async_save(self) -> None:
        """Persist all runtime states to HA Store."""
        payload = {
            "tasks": {
                task_id: runtime.to_storage()
                for task_id, runtime in self._runtime.items()
            }
        }
        await self._store.async_save(payload)
        self._dirty = False
