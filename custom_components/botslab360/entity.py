"""Entité de base."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import Botslab360Coordinator


class Botslab360Entity(CoordinatorEntity[Botslab360Coordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: Botslab360Coordinator, key: str) -> None:
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = f"{device.id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.id)},
            name=device.name,
            manufacturer="360 / Botslab",
            model=device.model,
            serial_number=device.id,
        )
