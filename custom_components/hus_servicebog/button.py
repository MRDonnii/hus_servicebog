"""Button platform for Husets Servicebog."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Set up Husets Servicebog button entities."""
    coordinator: HusServicebogCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [TaskCompleteButton(coordinator, task) for task in coordinator.tasks.values()]
    async_add_entities(entities)


class TaskCompleteButton(HusServicebogEntity, ButtonEntity):
    """Button to mark a specific maintenance task as completed."""

    _attr_icon = "mdi:check-bold"

    def __init__(self, coordinator: HusServicebogCoordinator, task: TaskConfig) -> None:
        self._task_id = task.task_id
        super().__init__(
            coordinator,
            key=f"{task.task_id}_marker_udfoert",
            platform="button",
            name=f"{task.name} — Markér udført",
        )

    async def async_press(self) -> None:
        """Mark the task as completed and reset its counter."""
        await self.coordinator.async_complete_task(self._task_id)
