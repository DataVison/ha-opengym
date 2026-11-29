"""Noms personnalisés des pièces (affichés sur la carte, les boutons et les capteurs)."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .entity import Botslab360Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(
        Botslab360RoomName(c, room) for c in entry.runtime_data.coordinators.values() for room in c.rooms
    )


class Botslab360RoomName(Botslab360Entity, TextEntity, RestoreEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:rename"
    _attr_native_min = 1
    _attr_native_max = 30

    def __init__(self, coordinator, room) -> None:
        super().__init__(coordinator, f"room_name_{room.id}")
        self._room_id = room.id
        self._attr_name = f"Nom pièce {room.id + 1}"
        self._attr_native_value = room.default_name

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state not in (None, "", "unknown", "unavailable"):
            self._attr_native_value = last.state
            self.coordinator.set_room_name(self._room_id, last.state)

    async def async_set_value(self, value: str) -> None:
        self._attr_native_value = value.strip() or self._attr_native_value
        self.coordinator.set_room_name(self._room_id, self._attr_native_value)
        self.async_write_ha_state()
