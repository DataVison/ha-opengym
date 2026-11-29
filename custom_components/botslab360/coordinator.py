"""Coordinateur : écoute en direct (push) + repli par interrogation."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import json
import time
from typing import Any
from uuid import uuid4

from botslab360 import Botslab360Client, Botslab360Error, Device
from botslab360.protocol import PushClient
from botslab360.rooms import COMPOSITE_INFO_TYPE, LOAD_DATA, _map_from_protocol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import is_auth_error
from .const import CHARGING_MODES, DOMAIN
from .mapdata import MapRoom, VacuumMap, fetch_raw_map, load_protocol, parse_map, parse_path, render_png


_LOGGER = logging.getLogger(__name__)

STATUS_TYPE = 20001
PATH_TYPE = 21011
MAP_REFRESH_SECONDS = 1800
NETWORK_REFRESH_SECONDS = 1800


@dataclass
class Botslab360RuntimeData:
    client: Botslab360Client
    lock: asyncio.Lock
    coordinators: dict[str, "Botslab360Coordinator"] = field(default_factory=dict)


def status_from_library(s) -> dict[str, Any]:
    """Convertit un RobotStatus (repli) vers le format brut 20001."""
    return {
        "mode": s.state, "subMode": s.sub_state, "lastSubMode": s.last_sub_state,
        "elec": s.battery, "cleanArea": s.cleaned_area_m2, "cleanTime": s.cleaning_time_seconds,
        "allTime": s.total_cleaning_time_seconds, "allArea": s.total_cleaned_area_raw,
        "errorState": [s.error_code], "pos": [s.position_x, s.position_y], "phi": s.heading,
        "workNoisy": s.fan_mode, "mopStatus": s.mop_status, "timerStatus": s.timer_status,
        "autoBoost": s.auto_boost,
    }


class Botslab360Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Un coordinateur par robot. data = dernier état brut (infoType 20001)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: Botslab360Client,
                 lock: asyncio.Lock, device: Device) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {device.name}",
                         update_interval=timedelta(seconds=120))
        self.client = client
        self.lock = lock
        self.device = device
        self.vmap: VacuumMap | None = None
        self.map_version = 0
        self.map_updated = 0.0
        self.path: list[tuple[float, float]] = []
        self.last_push = 0.0
        self.last_start = 0.0
        self._clean_id: str | None = None
        self._listener: asyncio.Task | None = None
        self._seen_modes: set[str] = set()
        self._path_logs = 0
        # Réglages appliqués aux nettoyages de pièces (modifiés par les entités select)
        self.clean_fan = "auto"
        self.clean_times = 1
        self.clean_water = 2
        self.map_style = "plan"
        self.room_names: dict[int, str] = {}  # noms personnalisés (entités text)
        # Réglages propres à une pièce (None = réglage global des entités « (pièces) »)
        self.room_cfg: dict[int, dict[str, object]] = {}
        # Sélection temporaire de pièces pour un nettoyage groupé (non persistée)
        self.room_selection: set[int] = set()
        # Infos réseau (interrogées rarement)
        self.network = None
        self.network_updated = 0.0

    def room_setting(self, room_id: int, attr: str):
        value = self.room_cfg.get(room_id, {}).get(attr)
        return getattr(self, attr) if value is None else value

    def set_room_setting(self, room_id: int, attr: str, value) -> None:
        self.room_cfg.setdefault(room_id, {})[attr] = value

    def room_settings(self, ids: list[int]) -> dict:
        from botslab360 import RoomCleaningSettings

        return {
            i: RoomCleaningSettings(
                clean_times=self.room_setting(i, "clean_times"),
                fan_mode=self.room_setting(i, "clean_fan"),
                water_pump=self.room_setting(i, "clean_water"),
            )
            for i in ids
        }

    # ---------- sélection de pièces ----------
    def toggle_room(self, room_id: int, selected: bool) -> None:
        (self.room_selection.add if selected else self.room_selection.discard)(room_id)
        self.async_update_listeners()

    def clear_selection(self) -> None:
        self.room_selection.clear()
        self.async_update_listeners()

    async def async_clean_selection(self) -> None:
        valid = {r.id for r in self.rooms}
        ids = sorted(i for i in self.room_selection if i in valid)
        if not ids:
            from homeassistant.exceptions import HomeAssistantError

            raise HomeAssistantError("Aucune pièce sélectionnée")
        await self.async_clean_rooms(ids)

    # ---------- réseau ----------
    async def async_refresh_network(self) -> None:
        try:
            async with self.lock:
                self.network = await self.client.get_network_info(self.device, timeout=20)
            self.network_updated = time.monotonic()
            self.async_update_listeners()
        except Exception as err:  # noqa: BLE001 - facultatif
            _LOGGER.debug("Infos réseau indisponibles : %r", err)
            self.network_updated = time.monotonic()  # ne pas réessayer en boucle

    async def async_clean_rooms(self, ids: list[int]) -> None:
        self.mark_started()
        await self.async_command(
            lambda: self.client.clean_rooms(self.device, ids, room_settings=self.room_settings(ids)),
            refresh_delay=8,
        )

    # ---------- état dérivé ----------
    @property
    def mode(self) -> str:
        return str((self.data or {}).get("mode") or "").lower()

    @property
    def is_active(self) -> bool:
        return bool(self.mode) and self.mode not in CHARGING_MODES and self.mode not in {"fault", "idle", "sleep"}

    @property
    def rooms(self) -> list[MapRoom]:
        return self.vmap.rooms if self.vmap else []

    @property
    def position_cm(self) -> tuple[float, float] | None:
        pos = (self.data or {}).get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) == 2 and None not in pos:
            # le robot envoie des millimètres (origine = base) ; on travaille en cm
            return float(pos[0]) / 10, float(pos[1]) / 10
        return None

    @property
    def current_room(self) -> MapRoom | None:
        pos = self.position_cm
        return self.vmap.room_at_cm(*pos) if (self.vmap and pos) else None

    @property
    def error_code(self) -> int:
        err = (self.data or {}).get("errorState")
        if isinstance(err, list) and err:
            return int(err[-1])
        return 0

    # ---------- rendu partagé (image + caméra) ----------
    def render_key(self):
        d = self.data or {}
        return (self.map_version, self.position_cm, d.get("phi"), len(self.path), self.mode, self.map_style)

    async def async_get_png(self) -> bytes | None:
        if self.vmap is None or not self.vmap.width:
            return None
        key = self.render_key()
        if getattr(self, "_png", None) is None or key != self._png_key:
            self._png = await self.hass.async_add_executor_job(
                render_png, self.vmap, self.position_cm, (self.data or {}).get("phi"),
                list(self.path), self.map_style,
            )
            self._png_key = key
        return self._png

    # ---------- carte ----------
    async def async_refresh_map(self) -> None:
        try:
            info = await fetch_raw_map(self.client, self.device.id)
            self._set_map(info)
        except Botslab360Error as err:
            _LOGGER.warning("Carte indisponible pour %s : %s", self.device.name, err)
        except Exception as err:  # noqa: BLE001 - la carte est facultative
            _LOGGER.warning("Carte illisible pour %s : %r", self.device.name, err)

    def _set_map(self, info: dict[str, Any]) -> None:
        self.vmap = parse_map(info)
        self.apply_room_names()
        self.map_version += 1
        self.map_updated = time.monotonic()

    def apply_room_names(self) -> None:
        if not self.vmap:
            return
        for room in self.vmap.rooms:
            room.name = self.room_names.get(room.id) or room.default_name
        self.map_version += 1

    def set_room_name(self, room_id: int, name: str) -> None:
        self.room_names[room_id] = name.strip()
        self.apply_room_names()
        self.async_update_listeners()

    # ---------- écoute en direct ----------
    def start_listener(self) -> None:
        if self._listener is None:
            self._listener = self.config_entry.async_create_background_task(
                self.hass, self._listen(), f"{DOMAIN}_push_{self.device.id}"
            )

    async def async_shutdown(self) -> None:
        if self._listener:
            self._listener.cancel()
            with suppress(asyncio.CancelledError):
                await self._listener
            self._listener = None
        await super().async_shutdown()

    def _new_push(self) -> PushClient:
        c, s = self.client, self.client.session
        return PushClient(s.sid, s.push_key, host=c._push_host, port=c._push_port,
                          client_version=c._push_client_version,
                          heartbeat_timeout=c._push_heartbeat_timeout,
                          heartbeat_interval=c._push_heartbeat_interval)

    async def _send(self, info_type, data: str) -> None:
        await self.client._post_robot_request(device_id=self.device.id, info_type=str(info_type),
                                              data=data, task_id=str(uuid4()), operation="live")

    async def _listen(self) -> None:
        backoff = 10
        while True:
            try:
                async with self._new_push() as push:
                    await self._send(STATUS_TYPE, "")
                    last_req = last_load = time.monotonic()
                    while True:
                        try:
                            event = await asyncio.wait_for(push.read_event(), timeout=10)
                            await self._handle_event(event)
                            backoff = 10
                        except asyncio.TimeoutError:
                            pass
                        now = time.monotonic()
                        if self.is_active and now - last_load > 20:
                            await self._send(COMPOSITE_INFO_TYPE, json.dumps(LOAD_DATA, separators=(",", ":")))
                            await self._request_path()
                            last_load = last_req = now
                        elif now - last_req > (20 if self.is_active else 60):
                            await self._send(STATUS_TYPE, "")
                            last_req = now
                        if now - self.map_updated > MAP_REFRESH_SECONDS and not self.is_active:
                            self.map_updated = now
                            self.hass.async_create_task(self.async_refresh_map())
                        if now - self.network_updated > NETWORK_REFRESH_SECONDS and not self.is_active:
                            self.network_updated = now
                            self.hass.async_create_task(self.async_refresh_network())
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - on veut survivre à tout
                _LOGGER.debug("Écoute push interrompue (%r), reprise dans %ss", err, backoff)
                if is_auth_error(err):
                    with suppress(Exception):
                        async with self.lock:
                            await self.client.authenticate()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 300)

    async def _request_path(self) -> None:
        """Demande le trajet en précisant l'identifiant fourni avec la carte."""
        path_id = self.vmap.path_id if self.vmap else None
        if path_id is None:
            return
        payload = {"startPos": 0, "userId": 0, "mask": 0, "pathID": path_id, "pathId": path_id}
        with suppress(Exception):
            await self._send(PATH_TYPE, json.dumps(payload, separators=(",", ":")))

    async def _handle_event(self, event: dict[str, Any]) -> None:
        if event.get("sn") != self.device.id:
            return
        protocol = load_protocol(event.get("data"))
        if protocol is None:
            return
        if protocol.get("pushDataUrl") or str(protocol.get("infoType")) in ("20002", str(COMPOSITE_INFO_TYPE)):
            with suppress(Exception):
                info = await _map_from_protocol(protocol, http_client=self.client._http_client)
                if info and "map" in info:
                    self._set_map(info)
        items = [protocol]
        if str(protocol.get("infoType")) == str(COMPOSITE_INFO_TYPE):
            items = ((protocol.get("data") or {}).get("cmds")) or []
        changed = False
        for item in items:
            if not isinstance(item, dict):
                continue
            itype, data = str(item.get("infoType")), item.get("data")
            if not isinstance(data, dict):
                continue
            if itype == str(STATUS_TYPE):
                self._apply_status(data)
                changed = True
            elif itype == str(PATH_TYPE):
                if self._path_logs < 3:
                    self._path_logs += 1
                    _LOGGER.debug("Trajet brut (21011) reçu : %s", json.dumps(data)[:600])
                pts = parse_path(data)
                if pts:
                    self.path = pts if not data.get("startPos") else self.path + pts
                    changed = True
        if changed:
            self.last_push = time.monotonic()
            self.async_set_updated_data(self.data)

    def _apply_status(self, data: dict[str, Any]) -> None:
        old_mode = self.mode
        clean_id = data.get("cleanId")
        if clean_id and clean_id != self._clean_id:
            if self._clean_id is not None:
                self.path = []
            self._clean_id = clean_id
        self.data = data
        mode = self.mode
        if mode and mode not in self._seen_modes:
            self._seen_modes.add(mode)
            _LOGGER.debug("%s : nouveau mode « %s » (sous-mode %s)", self.device.name, mode, data.get("subMode"))
        if old_mode and old_mode not in CHARGING_MODES and mode in CHARGING_MODES:
            self.hass.async_create_task(self.async_refresh_map())

    # ---------- repli ----------
    async def _async_update_data(self) -> dict[str, Any]:
        if self.data and time.monotonic() - self.last_push < 150:
            return self.data
        try:
            async with self.lock:
                status = await self.client.get_status(self.device.id)
        except Botslab360Error as err:
            if is_auth_error(err):
                raise ConfigEntryAuthFailed(str(err)) from err
            raise UpdateFailed(f"État indisponible : {err}") from err
        data = dict(self.data or {})
        data.update({k: v for k, v in status_from_library(status).items() if v is not None})
        self._apply_status(data)
        return data

    # ---------- commandes ----------
    async def async_command(self, coro_factory, refresh_delay: float = 4) -> None:
        try:
            async with self.lock:
                await coro_factory()
        except Botslab360Error as err:
            if is_auth_error(err):
                self.config_entry.async_start_reauth(self.hass)
            raise
        await asyncio.sleep(refresh_delay)
        with suppress(Exception):
            await self._send(STATUS_TYPE, "")

    def mark_started(self) -> None:
        self.last_start = time.monotonic()
