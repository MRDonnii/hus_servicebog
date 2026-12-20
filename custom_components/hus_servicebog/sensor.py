"""Sensor platform for Husets Servicebog."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, STATUS_DUE, STATUS_OVERDUE, STATUS_SOON
from .coordinator import HusServicebogCoordinator
from .engine import TaskConfig
from .entity import HusServicebogEntity

_STATUS_ICONS: dict[str, str] = {
    "ok": "mdi:check-circle-outline",
    STATUS_SOON: "mdi:clock-alert-outline",
    STATUS_DUE: "mdi:wrench-clock",
    STATUS_OVERDUE: "mdi:alert-circle",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Husets Servicebog sensor entities."""
    coordinator: HusServicebogCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        ForfaldneSensor(coordinator),
        NaesteOpgaveSensor(coordinator),
    ]
    for task in coordinator.tasks.values():
        entities.append(TaskStatusSensor(coordinator, task))
    async_add_entities(entities)


class ForfaldneSensor(HusServicebogEntity, SensorEntity):
    """Global count of due/overdue tasks plus full sorted task list."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "opgaver"
    _attr_icon = "mdi:clipboard-check-multiple-outline"

    def __init__(self, coordinator: HusServicebogCoordinator) -> None:
        super().__init__(
            coordinator,
            key="forfaldne",
            platform="sensor",
            translation_key="forfaldne",
        )

    @property
    def native_value(self) -> int:
        return self.coordinator.summary.due_count

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self.coordinator.summary
        return {
            "total_tasks": len(summary.ordered_tasks),
            "due_count": summary.due_count,
            "overdue_count": summary.overdue_count,
            "soon_count": summary.soon_count,
            "ok_count": summary.ok_count,
            "tasks": [snap.to_summary_dict() for snap in summary.ordered_tasks],
        }


class NaesteOpgaveSensor(HusServicebogEntity, SensorEntity):
    """Name and details of the most urgent upcoming maintenance task."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: HusServicebogCoordinator) -> None:
        super().__init__(
            coordinator,
            key="naeste_opgave",
            platform="sensor",
            translation_key="naeste_opgave",
        )

    @property
    def native_value(self) -> str:
        next_task = self.coordinator.summary.next_task
        if next_task is None:
            return "Ingen opgaver"
        return next_task.name

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        next_task = self.coordinator.summary.next_task
        if next_task is None:
            return {}
        return {
            "task_id": next_task.task_id,
            "category": next_task.category,
            "metric_type": next_task.metric_type,
            "status": next_task.status,
            "is_due": next_task.is_due,
            "remaining": next_task.remaining,
            "remaining_pct": next_task.remaining_pct,
            "target": next_task.target,
            "unit": next_task.unit,
            "snoozed_until": next_task.snoozed_until,
        }


class TaskStatusSensor(HusServicebogEntity, SensorEntity):
    """Per-task remaining percentage sensor with detailed attributes."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator: HusServicebogCoordinator, task: TaskConfig) -> None:
        self._task_id = task.task_id
        super().__init__(
            coordinator,
            key=task.task_id,
            platform="sensor",
            name=task.name,
        )

    @property
    def icon(self) -> str:
        snap = self.coordinator.get_snapshot(self._task_id)
        if snap is None:
            return "mdi:wrench-outline"
        return _STATUS_ICONS.get(snap.status, "mdi:wrench-outline")

    @property
    def native_value(self) -> float | None:
        snap = self.coordinator.get_snapshot(self._task_id)
        return snap.remaining_pct if snap is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self.coordinator.get_snapshot(self._task_id)
        if snap is None:
            return {}
        return {
            "task_id": snap.task_id,
            "category": snap.category,
            "metric_type": snap.metric_type,
            "status": snap.status,
            "is_due": snap.is_due,
            "is_snoozed": snap.is_snoozed,
            "remaining": snap.remaining,
            "used": snap.used,
            "target": snap.target,
            "overdue_by": snap.overdue_by,
            "unit": snap.unit,
            "source_entity": snap.source_entity,
            "last_completed": snap.last_completed,
            "completed_count": snap.completed_count,
            "snoozed_until": snap.snoozed_until,
            "note": snap.note,
            "last_note": snap.last_note,
            "history": snap.history,
        }
