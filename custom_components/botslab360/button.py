"""Boutons : un par pièce + actualiser la carte."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import Botslab360Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list[ButtonEntity] = []
    for c in entry.runtime_data.coordinators.values():
        entities.extend(Botslab360RoomButton(c, room) for room in c.rooms)
        entities.append(Botslab360MapButton(c))
        entities.append(Botslab360StartSelection(c))
        entities.append(Botslab360ClearSelection(c))
    async_add_entities(entities)


class Botslab360StartSelection(Botslab360Entity, ButtonEntity):
    _attr_icon = "mdi:play-box-multiple"
    _attr_name = "Nettoyer la sélection"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "clean_selection")

    async def async_press(self) -> None:
        await self.coordinator.async_clean_selection()


class Botslab360ClearSelection(Botslab360Entity, ButtonEntity):
    _attr_icon = "mdi:checkbox-multiple-blank-outline"
    _attr_name = "Effacer la sélection"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "clear_selection")

    async def async_press(self) -> None:
        self.coordinator.clear_selection()


class Botslab360RoomButton(Botslab360Entity, ButtonEntity):
    _attr_icon = "mdi:floor-plan"

    def __init__(self, coordinator, room) -> None:
        super().__init__(coordinator, f"room_{room.id}")
        self._room_id = room.id
        self._default = room.default_name

    @property
    def name(self) -> str:
        names = self.coordinator.room_names
        return f"Nettoyer {names.get(self._room_id) or self._default}"

    async def async_press(self) -> None:
        await self.coordinator.async_clean_rooms([self._room_id])


class Botslab360MapButton(Botslab360Entity, ButtonEntity):
    _attr_icon = "mdi:map-search"
    _attr_name = "Actualiser la carte"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "refresh_map")

    async def async_press(self) -> None:
        await self.coordinator.async_refresh_map()
        self.coordinator.async_update_listeners()
