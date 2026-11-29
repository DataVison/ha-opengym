"""Capteur binaire : serpillière (module de lavage) installée."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import Botslab360Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(Botslab360MopPresent(c) for c in entry.runtime_data.coordinators.values())


class Botslab360MopPresent(Botslab360Entity, BinarySensorEntity):
    """mopStatus : 0 = absente, 1 = installée ; toute autre valeur = inconnu."""

    _attr_name = "Serpillière installée"
    _attr_icon = "mdi:water-check"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "mop_present")

    @property
    def is_on(self) -> bool | None:
        value = (self.coordinator.data or {}).get("mopStatus")
        try:
            value = int(value)
        except (TypeError, ValueError):
            return None
        return {0: False, 1: True}.get(value)

    @property
    def extra_state_attributes(self) -> dict:
        return {"valeur_brute": (self.coordinator.data or {}).get("mopStatus")}
