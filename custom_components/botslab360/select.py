"""Réglages des nettoyages de pièces : aspiration, passages, niveau d'eau."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .entity import Botslab360Entity


@dataclass(frozen=True)
class Spec:
    key: str
    name: str
    icon: str
    attr: str
    options: dict[str, object]  # libellé -> valeur envoyée
    default: str


SPECS = (
    Spec("clean_fan", "Aspiration (pièces)", "mdi:fan", "clean_fan",
         {"Silencieux": "quiet", "Standard": "auto", "Puissant": "strong", "MAX": "max"}, "Standard"),
    Spec("clean_times", "Passages (pièces)", "mdi:repeat", "clean_times",
         {"×1": 1, "×2 (profond)": 2}, "×1"),
    Spec("clean_water", "Niveau d'eau (pièces)", "mdi:water", "clean_water",
         {"Faible": 1, "Moyen": 2, "Élevé": 3}, "Moyen"),
    Spec("map_style", "Style de carte", "mdi:palette", "map_style",
         {"Plan architectural": "plan", "Moderne clair": "clair", "Sombre": "sombre", "Style app 360": "app360"},
         "Plan architectural"),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(
        Botslab360Select(c, spec) for c in entry.runtime_data.coordinators.values() for spec in SPECS
    )


class Botslab360Select(Botslab360Entity, SelectEntity, RestoreEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, spec: Spec) -> None:
        super().__init__(coordinator, spec.key)
        self.spec = spec
        self._attr_name = spec.name
        self._attr_icon = spec.icon
        self._attr_options = list(spec.options)
        self._attr_current_option = spec.default

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in self.spec.options:
            self._attr_current_option = last.state
        setattr(self.coordinator, self.spec.attr, self.spec.options[self._attr_current_option])

    async def async_select_option(self, option: str) -> None:
        self._attr_current_option = option
        setattr(self.coordinator, self.spec.attr, self.spec.options[option])
        self.async_write_ha_state()
        if self.spec.attr == "map_style":
            self.coordinator.async_update_listeners()  # redessine la carte
