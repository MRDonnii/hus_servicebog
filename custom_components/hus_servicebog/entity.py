"""Base entity class for Husets Servicebog."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME
from .coordinator import HusServicebogCoordinator


class HusServicebogEntity(Entity):
    """Common base class for all Husets Servicebog entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: HusServicebogCoordinator,
        key: str,
        platform: str,
        *,
        translation_key: str | None = None,
        name: str | None = None,
    ) -> None:
        self.coordinator = coordinator
        self._key = key
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"
        if translation_key is not None:
            self._attr_translation_key = translation_key
        if name is not None:
            self._attr_name = name
        self.entity_id = f"{platform}.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            name=NAME,
            manufacturer="MRDonnii",
            model=NAME,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Register dispatcher listener when added to HA."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self.coordinator.signal_name,
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        """Write updated state when coordinator signals a change."""
        self.async_write_ha_state()
