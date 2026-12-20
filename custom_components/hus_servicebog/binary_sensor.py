"""Binary sensor platform for Husets Servicebog."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HusServicebogCoordinator
from .engine import TaskConfig
from .entity import HusServicebogEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Husets Servicebog binary sensor entities."""
    coordinator: HusServicebogCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = [
        ServicePaakraevetBinarySensor(coordinator),
    ]
    for task in coordinator.tasks.values():
        entities.append(TaskDueBinarySensor(coordinator, task))
    async_add_entities(entities)


class ServicePaakraevetBinarySensor(HusServicebogEntity, BinarySensorEntity):
    """Global binary sensor indicating whether any maintenance task is due."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:wrench-check"

    def __init__(self, coordinator: HusServicebogCoordinator) -> None:
        super().__init__(
            coordinator,
            key="service_paakraevet",
            platform="binary_sensor",
            translation_key="service_paakraevet",
        )

    @property
    def is_on(self) -> bool:
        return self.coordinator.summary.due_count > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        due_tasks = [
            snap.name for snap in self.coordinator.summary.ordered_tasks if snap.is_due
        ]
        return {
            "due_count": self.coordinator.summary.due_count,
            "overdue_count": self.coordinator.summary.overdue_count,
            "due_tasks": due_tasks,
        }


class TaskDueBinarySensor(HusServicebogEntity, BinarySensorEntity):
    """Per-task binary sensor indicating whether the task is due or overdue."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: HusServicebogCoordinator, task: TaskConfig) -> None:
        self._task_id = task.task_id
        super().__init__(
            coordinator,
            key=f"{task.task_id}_forfalden",
            platform="binary_sensor",
            name=f"{task.name} forfalden",
        )

    @property
    def is_on(self) -> bool:
        snap = self.coordinator.get_snapshot(self._task_id)
        return snap.is_due if snap is not None else False

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self.coordinator.get_snapshot(self._task_id)
        if snap is None:
            return {}
        return {
            "task_id": snap.task_id,
            "status": snap.status,
            "remaining_pct": snap.remaining_pct,
            "remaining": snap.remaining,
            "unit": snap.unit,
            "snoozed_until": snap.snoozed_until,
        }
