"""Husets Servicebog integration for Home Assistant."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .const import (
    ATTR_DAYS,
    ATTR_NOTE,
    ATTR_TASK_ID,
    DEFAULT_SNOOZE_DAYS,
    DOMAIN,
    PLATFORMS,
    SERVICE_COMPLETE_TASK,
    SERVICE_SNOOZE_TASK,
)
from .coordinator import HusServicebogCoordinator

SERVICE_COMPLETE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_TASK_ID): cv.string,
        vol.Optional(ATTR_NOTE, default=""): cv.string,
    }
)

SERVICE_SNOOZE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_TASK_ID): cv.string,
        vol.Optional(ATTR_DAYS, default=DEFAULT_SNOOZE_DAYS): vol.All(
            vol.Coerce(int),
            vol.Range(min=1, max=365),
        ),
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Husets Servicebog from a config entry."""
    coordinator = HusServicebogCoordinator(hass, entry)
    await coordinator.async_start()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _cleanup_stale_entities(hass, entry, coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Husets Servicebog config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator: HusServicebogCoordinator | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if coordinator is not None:
        await coordinator.async_stop()

    if not hass.data.get(DOMAIN):
        for service_name in (SERVICE_COMPLETE_TASK, SERVICE_SNOOZE_TASK):
            if hass.services.has_service(DOMAIN, service_name):
                hass.services.async_remove(DOMAIN, service_name)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload integration when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _cleanup_stale_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: HusServicebogCoordinator,
) -> None:
    """Remove entity registry entries belonging to deleted tasks."""
    registry = er.async_get(hass)
    valid_unique_ids: set[str] = {
        f"{entry.entry_id}_forfaldne",
        f"{entry.entry_id}_naeste_opgave",
        f"{entry.entry_id}_service_paakraevet",
    }
    for task_id in coordinator.tasks:
        valid_unique_ids.add(f"{entry.entry_id}_{task_id}")
        valid_unique_ids.add(f"{entry.entry_id}_{task_id}_forfalden")
        valid_unique_ids.add(f"{entry.entry_id}_{task_id}_marker_udfoert")

    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg_entry.unique_id not in valid_unique_ids:
            registry.async_remove(reg_entry.entity_id)


def _get_coordinators(hass: HomeAssistant) -> list[HusServicebogCoordinator]:
    return list(hass.data.get(DOMAIN, {}).values())


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""

    async def handle_complete_task(call: ServiceCall) -> None:
        task_id: str = call.data[ATTR_TASK_ID]
        note: str = call.data.get(ATTR_NOTE, "")
        for coordinator in _get_coordinators(hass):
            if task_id in coordinator.tasks:
                await coordinator.async_complete_task(task_id, note=note)
                return
        raise ServiceValidationError(f"Ukendt opgave: {task_id}")

    async def handle_snooze_task(call: ServiceCall) -> None:
        task_id: str = call.data[ATTR_TASK_ID]
        days: int = int(call.data[ATTR_DAYS])
        for coordinator in _get_coordinators(hass):
            if task_id in coordinator.tasks:
                await coordinator.async_snooze_task(task_id, days=days)
                return
        raise ServiceValidationError(f"Ukendt opgave: {task_id}")

    if not hass.services.has_service(DOMAIN, SERVICE_COMPLETE_TASK):
        hass.services.async_register(
            DOMAIN,
            SERVICE_COMPLETE_TASK,
            handle_complete_task,
            schema=SERVICE_COMPLETE_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SNOOZE_TASK):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SNOOZE_TASK,
            handle_snooze_task,
            schema=SERVICE_SNOOZE_SCHEMA,
        )
