"""Intégration Botslab / 360 Robot (via la bibliothèque botslab360)."""

from __future__ import annotations

import asyncio

from botslab360 import Botslab360Error

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .api import build_client, is_auth_error
from .coordinator import Botslab360Coordinator, Botslab360RuntimeData

PLATFORMS = [Platform.VACUUM, Platform.BINARY_SENSOR, Platform.SENSOR, Platform.BUTTON, Platform.IMAGE, Platform.CAMERA, Platform.SELECT, Platform.SWITCH, Platform.TEXT]

type Botslab360ConfigEntry = ConfigEntry[Botslab360RuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: Botslab360ConfigEntry) -> bool:
    client = build_client(hass, dict(entry.data))
    lock = asyncio.Lock()
    try:
        async with lock:
            await client.authenticate()
            devices = await client.get_devices()
    except Botslab360Error as err:
        if is_auth_error(err):
            raise ConfigEntryAuthFailed(str(err)) from err
        raise ConfigEntryNotReady(str(err)) from err

    runtime = Botslab360RuntimeData(client=client, lock=lock)
    for device in devices:
        coordinator = Botslab360Coordinator(hass, entry, client, lock, device)
        await coordinator.async_config_entry_first_refresh()
        await coordinator.async_refresh_map()
        if not coordinator.rooms:
            await _fallback_rooms(coordinator)
        runtime.coordinators[device.id] = coordinator

    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for coordinator in runtime.coordinators.values():
        coordinator.start_listener()
    return True


async def _fallback_rooms(coordinator: Botslab360Coordinator) -> None:
    """Si la carte n'a pas pu être lue, récupère au moins la liste des pièces."""
    from .mapdata import MapRoom, VacuumMap, room_label

    try:
        async with coordinator.lock:
            rooms = await coordinator.client.get_rooms(coordinator.device)
    except Botslab360Error:
        return
    coordinator.vmap = VacuumMap(0, 0, 0, 0.05, 0, 0, b"", [
        MapRoom(r.id, room_label(r.name), list(r.vertices or [])) for r in rooms
    ])


async def async_unload_entry(hass: HomeAssistant, entry: Botslab360ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    runtime = getattr(entry, "runtime_data", None)
    if unloaded and runtime is not None:
        await runtime.client.close()
    return unloaded
