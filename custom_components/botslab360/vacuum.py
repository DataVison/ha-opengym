"""Entité aspirateur."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from homeassistant.components.vacuum import StateVacuumEntity, VacuumActivity, VacuumEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CHARGING_MODES, ERROR_MODES, IDLE_MODES, RETURN_GUARD_SECONDS, RETURNING_HINTS
from .entity import Botslab360Entity


def mode_to_activity(mode: str | None) -> VacuumActivity | None:
    if not mode:
        return None
    m = mode.lower()
    if m in ERROR_MODES:
        return VacuumActivity.ERROR
    if m in CHARGING_MODES:
        return VacuumActivity.DOCKED
    if any(h in m for h in RETURNING_HINTS):
        return VacuumActivity.RETURNING
    if "pause" in m:
        return VacuumActivity.PAUSED
    if m in IDLE_MODES:
        return VacuumActivity.IDLE
    return VacuumActivity.CLEANING


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(Botslab360Vacuum(c) for c in entry.runtime_data.coordinators.values())


class Botslab360Vacuum(Botslab360Entity, StateVacuumEntity):
    _attr_name = None
    _attr_supported_features = (
        VacuumEntityFeature.START | VacuumEntityFeature.PAUSE | VacuumEntityFeature.STOP
        | VacuumEntityFeature.RETURN_HOME | VacuumEntityFeature.LOCATE
        | VacuumEntityFeature.SEND_COMMAND | VacuumEntityFeature.STATE
    )
    # attributs volumineux : pas dans l'historique
    _unrecorded_attributes = frozenset({"zones_interdites", "cles_carte"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "vacuum")

    @property
    def activity(self) -> VacuumActivity | None:
        return mode_to_activity(self.coordinator.mode)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c, d = self.coordinator, self.coordinator.data or {}
        room = c.current_room
        vmap = c.vmap
        return {
            "mode": d.get("mode"),
            "sous_mode": d.get("subMode"),
            "dernier_sous_mode": d.get("lastSubMode"),
            "code_erreur": c.error_code,
            "aspiration": d.get("workNoisy"),
            "position_cm": c.position_cm,
            "piece_actuelle": room.name if room else None,
            "pieces": {r.id: r.name for r in c.rooms},
            "carte_id": vmap.map_id if vmap else None,
            "zones_interdites": [z.as_dict() for z in vmap.zones] if vmap else [],
            "cles_carte": vmap.raw_keys if vmap else {},
        }

    async def async_start(self) -> None:
        c = self.coordinator
        if self.activity == VacuumActivity.PAUSED:
            await c.async_command(lambda: c.client.resume(c.device))
        else:
            c.mark_started()
            await c.async_command(lambda: c.client.start_cleaning(c.device))

    async def async_pause(self) -> None:
        c = self.coordinator
        await c.async_command(lambda: c.client.pause(c.device))

    async def async_stop(self, **kwargs: Any) -> None:
        await self.async_pause()

    async def async_return_to_base(self, **kwargs: Any) -> None:
        c = self.coordinator
        wait = RETURN_GUARD_SECONDS - (time.monotonic() - c.last_start)
        if wait > 0:
            await asyncio.sleep(wait)  # un retour trop tôt met le S6 en défaut (-2304)
        await c.async_command(lambda: c.client.return_to_dock(c.device))

    async def async_locate(self, **kwargs: Any) -> None:
        c = self.coordinator
        await c.async_command(lambda: c.client.locate(c.device), refresh_delay=0)

    async def async_send_command(self, command: str, params: dict[str, Any] | list[Any] | None = None, **kwargs: Any) -> None:
        """clean_rooms : params {"rooms": [0, 2]} ; refresh_map : recharge la carte."""
        c = self.coordinator
        if command == "refresh_map":
            await c.async_refresh_map()
            c.async_update_listeners()
            return
        if command == "clean_selection":
            await c.async_clean_selection()
            return
        if command != "clean_rooms":
            raise HomeAssistantError(f"Commande inconnue : {command}")
        rooms = params.get("rooms") if isinstance(params, dict) else params
        if isinstance(rooms, str):  # ex. "[1, 2]" ou "1,2" envoyé par une carte
            rooms = [r for r in rooms.replace("[", "").replace("]", "").replace('"', "").split(",") if r.strip()]
        elif isinstance(rooms, (int, float)):
            rooms = [rooms]
        if not rooms:
            raise HomeAssistantError('Indiquer params.rooms, ex. {"rooms": [0, 2]}')
        await c.async_clean_rooms([int(r) for r in rooms])
