"""Pure calculation and state evaluation engine for Husets Servicebog."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .const import (
    CATEGORY_OTHER,
    CONF_METRIC_TYPE,
    CONF_SOURCE_ENTITY,
    CONF_TARGET,
    CONF_TASK_CATEGORY,
    CONF_TASK_ID,
    CONF_TASK_NAME,
    CONF_TASK_NOTE,
    CONF_TASK_SOON_PCT,
    DEFAULT_SOON_THRESHOLD_PCT,
    INACTIVE_HVAC_ACTIONS,
    INACTIVE_STATES,
    MAX_HISTORY_ENTRIES,
    METRIC_CYCLES,
    METRIC_DAYS,
    METRIC_RUNTIME_HOURS,
    METRIC_UNITS,
    STATUS_DUE,
    STATUS_OK,
    STATUS_OVERDUE,
    STATUS_SOON,
)

_DANISH_TRANSLATION = str.maketrans(
    {
        "æ": "ae",
        "ø": "oe",
        "å": "aa",
        "Æ": "ae",
        "Ø": "oe",
        "Å": "aa",
    }
)


def slugify_task_id(name: str, existing_ids: set[str] | None = None) -> str:
    """Create a stable ASCII slug suitable for entity IDs."""
    base = name.translate(_DANISH_TRANSLATION).lower().strip()
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    if not base:
        base = "opgave"
    if not existing_ids or base not in existing_ids:
        return base
    index = 2
    while f"{base}_{index}" in existing_ids:
        index += 1
    return f"{base}_{index}"


def is_state_active(state_value: str | None, attributes: Mapping[str, Any] | None = None) -> bool:
    """Return True if an entity state represents active operation."""
    if state_value is None:
        return False
    normalized = str(state_value).strip().lower()
    if normalized in INACTIVE_STATES:
        return False
    if attributes:
        hvac_action = attributes.get("hvac_action")
        if hvac_action is not None:
            action = str(hvac_action).strip().lower()
            if action in INACTIVE_HVAC_ACTIONS:
                return False
    return True


def parse_iso_datetime(value: str | None) -> datetime | None:
    """Parse an ISO-8601 datetime string safely."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@dataclass(frozen=True)
class TaskConfig:
    """Immutable configuration for a single maintenance task."""

    task_id: str
    name: str
    metric_type: str
    target: float
    category: str = CATEGORY_OTHER
    source_entity: str | None = None
    soon_threshold_pct: float | None = None
    note: str = ""

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TaskConfig:
        """Build a TaskConfig from a config/options dict."""
        source = raw.get(CONF_SOURCE_ENTITY)
        if isinstance(source, str):
            source = source.strip() or None
        soon = raw.get(CONF_TASK_SOON_PCT)
        return cls(
            task_id=str(raw[CONF_TASK_ID]),
            name=str(raw[CONF_TASK_NAME]),
            metric_type=str(raw[CONF_METRIC_TYPE]),
            target=float(raw[CONF_TARGET]),
            category=str(raw.get(CONF_TASK_CATEGORY, CATEGORY_OTHER)),
            source_entity=source,
            soon_threshold_pct=float(soon) if soon is not None else None,
            note=str(raw.get(CONF_TASK_NOTE, "") or ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize TaskConfig back to a JSON-friendly dict."""
        data: dict[str, Any] = {
            CONF_TASK_ID: self.task_id,
            CONF_TASK_NAME: self.name,
            CONF_TASK_CATEGORY: self.category,
            CONF_METRIC_TYPE: self.metric_type,
            CONF_TARGET: self.target,
            CONF_SOURCE_ENTITY: self.source_entity,
            CONF_TASK_NOTE: self.note,
        }
        if self.soon_threshold_pct is not None:
            data[CONF_TASK_SOON_PCT] = self.soon_threshold_pct
        return data


@dataclass
class TaskRuntimeState:
    """Mutable persistent runtime state for a task."""

    last_completed: datetime
    completed_count: int = 0
    runtime_hours: float = 0.0
    cycles: int = 0
    snoozed_until: datetime | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    active_since: datetime | None = None
    last_source_active: bool | None = None

    @classmethod
    def from_storage(cls, raw: Mapping[str, Any] | None, now: datetime) -> TaskRuntimeState:
        """Restore runtime state from persistent storage."""
        if not raw:
            return cls(last_completed=now)
        last_completed = parse_iso_datetime(raw.get("last_completed")) or now
        snoozed_until = parse_iso_datetime(raw.get("snoozed_until"))
        raw_history = raw.get("history")
        history = list(raw_history) if isinstance(raw_history, list) else []
        return cls(
            last_completed=last_completed,
            completed_count=int(raw.get("completed_count", 0)),
            runtime_hours=float(raw.get("runtime_hours", 0.0)),
            cycles=int(raw.get("cycles", 0)),
            snoozed_until=snoozed_until,
            history=history[-MAX_HISTORY_ENTRIES:],
        )

    def to_storage(self) -> dict[str, Any]:
        """Serialize runtime state for HA Store."""
        return {
            "last_completed": self.last_completed.isoformat(),
            "completed_count": self.completed_count,
            "runtime_hours": round(self.runtime_hours, 4),
            "cycles": self.cycles,
            "snoozed_until": self.snoozed_until.isoformat() if self.snoozed_until else None,
            "history": self.history[-MAX_HISTORY_ENTRIES:],
        }

    def flush_active_runtime(self, now: datetime) -> float:
        """Accumulate elapsed runtime if currently active and advance active_since."""
        if self.active_since is None:
            return 0.0
        elapsed_seconds = (now - self.active_since).total_seconds()
        if elapsed_seconds > 0:
            added_hours = elapsed_seconds / 3600.0
            self.runtime_hours += added_hours
            self.active_since = now
            return added_hours
        self.active_since = now
        return 0.0

    def mark_completed(self, now: datetime, used_at_completion: float, note: str = "") -> None:
        """Reset counters and record a completion in history."""
        self.completed_count += 1
        entry: dict[str, Any] = {
            "completed_at": now.isoformat(),
            "used_at_completion": round(used_at_completion, 2),
        }
        if note.strip():
            entry["note"] = note.strip()
        self.history.append(entry)
        if len(self.history) > MAX_HISTORY_ENTRIES:
            self.history = self.history[-MAX_HISTORY_ENTRIES:]

        self.last_completed = now
        self.runtime_hours = 0.0
        self.cycles = 0
        self.snoozed_until = None
        if self.active_since is not None:
            self.active_since = now

    def snooze(self, now: datetime, days: int, current_due_at: datetime | None = None) -> datetime:
        """Snooze the task for the given number of days."""
        base = now
        if current_due_at is not None and current_due_at > base:
            base = current_due_at
        if self.snoozed_until is not None and self.snoozed_until > base:
            base = self.snoozed_until
        self.snoozed_until = base + timedelta(days=days)
        return self.snoozed_until


@dataclass(frozen=True)
class TaskSnapshot:
    """Computed status snapshot for a single task."""

    task_id: str
    name: str
    category: str
    metric_type: str
    unit: str
    target: float
    used: float
    remaining: float
    remaining_pct: float
    overdue_by: float
    status: str
    is_due: bool
    is_snoozed: bool
    source_entity: str | None
    last_completed: str
    completed_count: int
    snoozed_until: str | None
    note: str
    last_note: str | None
    history: list[dict[str, Any]]

    def to_summary_dict(self) -> dict[str, Any]:
        """Compact dict representation for overview sensor attributes."""
        return {
            "task_id": self.task_id,
            "name": self.name,
            "category": self.category,
            "metric_type": self.metric_type,
            "unit": self.unit,
            "target": self.target,
            "used": self.used,
            "remaining": self.remaining,
            "remaining_pct": self.remaining_pct,
            "overdue_by": self.overdue_by,
            "status": self.status,
            "is_due": self.is_due,
            "is_snoozed": self.is_snoozed,
            "last_completed": self.last_completed,
            "completed_count": self.completed_count,
            "snoozed_until": self.snoozed_until,
        }


@dataclass(frozen=True)
class ServicebogSummary:
    """Aggregated summary across all configured tasks."""

    snapshots: dict[str, TaskSnapshot]
    ordered_tasks: list[TaskSnapshot]
    due_count: int
    overdue_count: int
    soon_count: int
    ok_count: int
    next_task: TaskSnapshot | None


def evaluate_task(
    config: TaskConfig,
    runtime: TaskRuntimeState,
    now: datetime,
    default_soon_pct: float = DEFAULT_SOON_THRESHOLD_PCT,
) -> TaskSnapshot:
    """Calculate current usage, remaining percentage, and status for a task."""
    target = max(config.target, 0.001)
    soon_pct = config.soon_threshold_pct if config.soon_threshold_pct is not None else default_soon_pct

    if config.metric_type == METRIC_DAYS:
        elapsed_days = max(0.0, (now - runtime.last_completed).total_seconds() / 86400.0)
        used = elapsed_days
    elif config.metric_type == METRIC_RUNTIME_HOURS:
        extra_hours = 0.0
        if runtime.active_since is not None:
            extra_hours = max(0.0, (now - runtime.active_since).total_seconds() / 3600.0)
        used = max(0.0, runtime.runtime_hours + extra_hours)
    elif config.metric_type == METRIC_CYCLES:
        used = float(max(0, runtime.cycles))
    else:
        used = 0.0

    is_snoozed = runtime.snoozed_until is not None and runtime.snoozed_until > now

    effective_target = target
    if config.metric_type == METRIC_DAYS and is_snoozed and runtime.snoozed_until is not None:
        snoozed_target_days = (runtime.snoozed_until - runtime.last_completed).total_seconds() / 86400.0
        if snoozed_target_days > effective_target:
            effective_target = snoozed_target_days

    raw_remaining = effective_target - used
    if raw_remaining > 0:
        remaining = raw_remaining
        overdue_by = 0.0
        remaining_pct = round(max(0.0, min(100.0, (remaining / effective_target) * 100.0)), 1)
        status = STATUS_SOON if remaining_pct <= soon_pct else STATUS_OK
        is_due = False
    else:
        remaining = 0.0
        overdue_by = abs(raw_remaining)
        remaining_pct = 0.0
        if is_snoozed:
            status = STATUS_SOON
            is_due = False
        else:
            grace = max(1.0, effective_target * 0.1)
            status = STATUS_DUE if overdue_by <= grace else STATUS_OVERDUE
            is_due = True

    precision = 0 if config.metric_type == METRIC_CYCLES else 1
    used_display = round(used, precision)
    remaining_display = round(remaining, precision)
    overdue_display = round(overdue_by, precision)
    target_display = int(target) if config.metric_type == METRIC_CYCLES else round(target, 1)

    last_note: str | None = None
    if runtime.history:
        last_note = runtime.history[-1].get("note")

    return TaskSnapshot(
        task_id=config.task_id,
        name=config.name,
        category=config.category,
        metric_type=config.metric_type,
        unit=METRIC_UNITS.get(config.metric_type, ""),
        target=target_display,
        used=used_display,
        remaining=remaining_display,
        remaining_pct=remaining_pct,
        overdue_by=overdue_display,
        status=status,
        is_due=is_due,
        is_snoozed=is_snoozed,
        source_entity=config.source_entity,
        last_completed=runtime.last_completed.isoformat(),
        completed_count=runtime.completed_count,
        snoozed_until=runtime.snoozed_until.isoformat() if is_snoozed and runtime.snoozed_until else None,
        note=config.note,
        last_note=last_note,
        history=list(runtime.history[-10:]),
    )


def summarize_tasks(snapshots: dict[str, TaskSnapshot]) -> ServicebogSummary:
    """Sort tasks by urgency (lowest remaining_pct first) and compute counts."""
    ordered = sorted(
        snapshots.values(),
        key=lambda item: (
            item.remaining_pct,
            -item.overdue_by,
            0 if item.is_due else 1,
            item.name.lower(),
        ),
    )
    due_count = sum(1 for item in ordered if item.is_due)
    overdue_count = sum(1 for item in ordered if item.status == STATUS_OVERDUE)
    soon_count = sum(1 for item in ordered if item.status == STATUS_SOON)
    ok_count = sum(1 for item in ordered if item.status == STATUS_OK)
    next_task = ordered[0] if ordered else None

    return ServicebogSummary(
        snapshots=snapshots,
        ordered_tasks=ordered,
        due_count=due_count,
        overdue_count=overdue_count,
        soon_count=soon_count,
        ok_count=ok_count,
        next_task=next_task,
    )
