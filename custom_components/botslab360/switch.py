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
    async_add_entities(Botslab360MopOnly(c) for c in entry.runtime_data.coordinators.values())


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
