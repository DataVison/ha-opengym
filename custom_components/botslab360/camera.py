"""Caméra « carte » compatible xiaomi-vacuum-map-card (calibration en attribut)."""

from __future__ import annotations

import math
from typing import Any

from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import Botslab360Entity
from .mapdata import calibration_points, room_outlines_cm


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(Botslab360MapCamera(c) for c in entry.runtime_data.coordinators.values())


class Botslab360MapCamera(Botslab360Entity, Camera):
    _attr_name = "Carte caméra"
    _attr_icon = "mdi:map"
    _attr_frame_interval = 3

    def __init__(self, coordinator) -> None:
        Botslab360Entity.__init__(self, coordinator, "map_camera")
        Camera.__init__(self)
        self.content_type = "image/png"

    @property
    def available(self) -> bool:
        v = self.coordinator.vmap
        return super().available and v is not None and v.width > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        if not c.vmap or not c.vmap.width:
            return {}
        pos = c.position_cm
        phi = (c.data or {}).get("phi")
        room = c.current_room
        return {
            "calibration_points": calibration_points(c.vmap),
            "vacuum_position": {"x": pos[0], "y": pos[1], "a": round(math.degrees((phi or 0) / 1000))} if pos else None,
            "charger": {"x": 0, "y": 0},
            "rooms": room_outlines_cm(c.vmap),
            "current_room": room.name if room else None,
            "path_points": len(c.path),
            "map_id": c.vmap.map_id,
        }

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        return await self.coordinator.async_get_png()
