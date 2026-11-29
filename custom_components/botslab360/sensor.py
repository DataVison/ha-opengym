"""Capteurs (toutes les données utiles du message d'état 20001)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import math
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfArea, UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import Botslab360Entity

DIAG = EntityCategory.DIAGNOSTIC


def _pos(i: int) -> Callable:
    def f(c) -> float | None:
        p = c.position_cm
        return round(p[i] / 100, 2) if p else None
    return f


def _heading(c) -> float | None:
    phi = (c.data or {}).get("phi")
    if phi is None:
        return None
    return round(math.degrees(phi / 1000) % 360, 0)


def _raw(key: str) -> Callable:
    return lambda c: (c.data or {}).get(key)


def _net(attr: str) -> Callable:
    return lambda c: getattr(c.network, attr, None) if c.network else None


@dataclass(frozen=True, kw_only=True)
class Desc(SensorEntityDescription):
    value: Callable[[Any], Any]


SENSORS = (
    Desc(key="battery", name="Batterie", device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
         state_class=SensorStateClass.MEASUREMENT, value=_raw("elec")),
    Desc(key="cleaned_area", name="Surface nettoyée", icon="mdi:texture-box", native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
         state_class=SensorStateClass.MEASUREMENT, value=_raw("cleanArea")),
    Desc(key="cleaning_time", name="Durée du nettoyage", device_class=SensorDeviceClass.DURATION,
         native_unit_of_measurement=UnitOfTime.SECONDS, suggested_unit_of_measurement=UnitOfTime.MINUTES, value=_raw("cleanTime")),
    Desc(key="total_area", name="Surface totale nettoyée", icon="mdi:texture-box", native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
         state_class=SensorStateClass.TOTAL_INCREASING, value=_raw("allArea")),
    Desc(key="total_cleaning_time", name="Durée totale de nettoyage", device_class=SensorDeviceClass.DURATION,
         state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement=UnitOfTime.SECONDS,
         suggested_unit_of_measurement=UnitOfTime.HOURS, value=_raw("allTime")),
    Desc(key="current_room", name="Pièce actuelle", icon="mdi:map-marker", value=lambda c: c.current_room.name if c.current_room else None),
    Desc(key="position_x", name="Position X", icon="mdi:axis-x-arrow", device_class=SensorDeviceClass.DISTANCE,
         native_unit_of_measurement=UnitOfLength.METERS, suggested_display_precision=2, value=_pos(0)),
    Desc(key="position_y", name="Position Y", icon="mdi:axis-y-arrow", device_class=SensorDeviceClass.DISTANCE,
         native_unit_of_measurement=UnitOfLength.METERS, suggested_display_precision=2, value=_pos(1)),
    Desc(key="heading", name="Orientation", icon="mdi:compass-outline", native_unit_of_measurement="°", value=_heading),
    Desc(key="fan", name="Aspiration", icon="mdi:fan", value=_raw("workNoisy")),
    Desc(key="water", name="Niveau d'eau", icon="mdi:water", value=_raw("water")),
    Desc(key="volume", name="Volume vocal", icon="mdi:volume-high", entity_category=DIAG, value=_raw("vol")),
    Desc(key="mode", name="Mode", icon="mdi:robot-vacuum-variant", entity_category=DIAG, value=_raw("mode")),
    Desc(key="sub_mode", name="Sous-mode", icon="mdi:robot-vacuum-variant", entity_category=DIAG, value=_raw("subMode")),
    Desc(key="error_code", name="Code d'erreur", icon="mdi:alert-circle-outline", entity_category=DIAG, value=lambda c: c.error_code),
    Desc(key="path_points", name="Points du trajet", icon="mdi:vector-polyline", entity_category=DIAG,
         state_class=SensorStateClass.MEASUREMENT, value=lambda c: len(c.path)),
    Desc(key="selection", name="Pièces sélectionnées", icon="mdi:checkbox-multiple-marked-outline",
         value=lambda c: ", ".join(r.name for r in c.rooms if r.id in c.room_selection) or "Aucune"),
    # Réseau (get_network_info, toutes les 30 min à la base)
    Desc(key="wifi_rssi", name="Signal Wi-Fi", icon="mdi:wifi", entity_category=DIAG,
         device_class=SensorDeviceClass.SIGNAL_STRENGTH, native_unit_of_measurement="dBm",
         state_class=SensorStateClass.MEASUREMENT, value=_net("rssi")),
    Desc(key="wifi_station_signal", name="Signal Wi-Fi (brut)", icon="mdi:wifi", entity_category=DIAG,
         state_class=SensorStateClass.MEASUREMENT, value=_net("station_signal")),
    Desc(key="wifi_ssid", name="Réseau Wi-Fi", icon="mdi:wifi-settings", entity_category=DIAG, value=_net("station_ssid")),
    Desc(key="ip", name="Adresse IP", icon="mdi:ip-network", entity_category=DIAG, value=_net("station_ip")),
    Desc(key="mcu_version", name="Version MCU", icon="mdi:chip", entity_category=DIAG, value=_net("mcu_version")),
    Desc(key="firmware", name="Version logicielle", icon="mdi:package-variant", entity_category=DIAG, value=_net("compile_version")),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(Botslab360Sensor(c, d) for c in entry.runtime_data.coordinators.values() for d in SENSORS)


class Botslab360Sensor(Botslab360Entity, SensorEntity):
    entity_description: Desc

    def __init__(self, coordinator, description: Desc) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator)
