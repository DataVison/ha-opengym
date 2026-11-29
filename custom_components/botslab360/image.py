"""Entité image : carte en direct."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import Botslab360Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(Botslab360MapImage(hass, c) for c in entry.runtime_data.coordinators.values())


class Botslab360MapImage(Botslab360Entity, ImageEntity):
    _attr_name = "Carte"
    _attr_content_type = "image/png"
    _attr_icon = "mdi:map"

    def __init__(self, hass: HomeAssistant, coordinator) -> None:
        Botslab360Entity.__init__(self, coordinator, "map")
        ImageEntity.__init__(self, hass)
        self._key = None
        self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        key = self.coordinator.render_key()
        if key != self._key:
            self._key = key
            self._attr_image_last_updated = dt_util.utcnow()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        v = self.coordinator.vmap
        return super().available and v is not None and v.width > 0

    async def async_image(self) -> bytes | None:
        return await self.coordinator.async_get_png()
