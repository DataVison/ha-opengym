"""Interrupteur « Serpillière seule » (commande setMopSwitch)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .entity import Botslab360Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list[SwitchEntity] = []
    for c in entry.runtime_data.coordinators.values():
        entities.append(Botslab360MopOnly(c))
        entities.extend(Botslab360RoomSelect(c, room) for room in c.rooms)
    async_add_entities(entities)


class Botslab360RoomSelect(Botslab360Entity, SwitchEntity):
    """Ajoute / retire une pièce de la sélection du nettoyage groupé (non persisté)."""

    _attr_icon = "mdi:checkbox-marked-outline"

    def __init__(self, coordinator, room) -> None:
        super().__init__(coordinator, f"room_select_{room.id}")
        self._room_id = room.id
        self._default = room.default_name

    @property
    def name(self) -> str:
        return f"Sélection {self.coordinator.room_names.get(self._room_id) or self._default}"

    @property
    def is_on(self) -> bool:
        return self._room_id in self.coordinator.room_selection

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.toggle_room(self._room_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.toggle_room(self._room_id, False)


class Botslab360MopOnly(Botslab360Entity, SwitchEntity, RestoreEntity):
    _attr_name = "Serpillière seule"
    _attr_icon = "mdi:water-outline"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_assumed_state = True  # le robot ne renvoie pas cet état de façon confirmée

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "mop_only")
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last:
            self._attr_is_on = last.state == "on"

    async def _set(self, on: bool) -> None:
        c = self.coordinator
        await c.async_command(lambda: c.client.set_mop_only(c.device, on), refresh_delay=2)
        self._attr_is_on = on
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
