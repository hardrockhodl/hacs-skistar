"""Binary sensor platform for the SkiStar integration – one entity per lift."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN, KEY_LIFTS, SKISTAR_RESORTS
from .coordinator import SkiStarCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one binary sensor per lift from coordinator data."""
    coordinator: SkiStarCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Unik nyckel: "name" i lift-dicten är redan area_key + liftnamn (t.ex. "lindvallen_L1")
    known_lift_keys: set[str] = set()

    def _add_new_lifts() -> None:
        lifts: list[dict[str, Any]] = (
            (coordinator.data or {}).get(KEY_LIFTS, {}).get("lifts", [])
        )
        new_entities = []
        for lift in lifts:
            key = lift.get("name", "")
            if key and key not in known_lift_keys:
                known_lift_keys.add(key)
                new_entities.append(LiftBinarySensor(coordinator, lift))
        if new_entities:
            async_add_entities(new_entities)

    _add_new_lifts()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_lifts))


class LiftBinarySensor(CoordinatorEntity[SkiStarCoordinator], BinarySensorEntity):
    """Binary sensor representing a single ski lift.

    ``is_on`` is ``True`` when the lift is open.
    """

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.OPENING

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        lift: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        # "name" är area_slug_number_name_slug – stabilt lookup-nyckel
        self._lift_key: str       = lift["name"]
        self._lift_type: str | None = lift.get("lift_type")
        resort_cfg = SKISTAR_RESORTS[coordinator.resort_key]

        # unique_id baseras på lift["name"] som redan inkluderar area
        safe_key = self._lift_key.replace(" ", "_").replace("/", "_")
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_lift_{safe_key}"

        # Visningsnamn: "Lindvallen – Expresslift"
        display = lift.get("display_name") or self._lift_key
        area    = lift.get("area", "")
        self._attr_name = f"{area} – {display}" if area else display

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.resort_key)},
            name=f"SkiStar {resort_cfg['name']}",
            manufacturer="SkiStar AB",
            model="Cloud polling",
            configuration_url=(
                f"https://www.skistar.com/en/ski-destinations/{resort_cfg['slug']}/"
            ),
        )

    @property
    def is_on(self) -> bool | None:
        lift = self._current_lift_data()
        if lift is None:
            return None
        return lift.get("status") == "open"

    @property
    def icon(self) -> str:
        # Uses normalized lift_type values from _LIFT_TYPE_MAP in lifts.py
        t = self._lift_type or ""
        if t == "chairlift":
            return "mdi:chair-rolling"
        if t in ("gondola",):
            return "mdi:gondola"
        if t in ("buttonlift", "draglift"):
            return "mdi:ski"
        if t == "conveyor":
            return "mdi:escalator"
        return "mdi:gondola"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lift = self._current_lift_data()
        if lift is None:
            return {}
        raw = {
            "display_name":  lift.get("display_name"),
            "area":          lift.get("area"),
            "lift_type":     lift.get("lift_type"),
            "hours":         lift.get("hours"),
            "queue_status":  lift.get("queue_status"),
            "status_raw":    lift.get("status"),
            "closed_reason": lift.get("closed_reason"),
        }
        # Only publish attributes with real values
        return {k: v for k, v in raw.items() if v is not None}

    def _current_lift_data(self) -> dict[str, Any] | None:
        lifts: list[dict[str, Any]] = (
            (self.coordinator.data or {}).get(KEY_LIFTS, {}).get("lifts", [])
        )
        for lift in lifts:
            if lift.get("name") == self._lift_key:
                return lift
        return None
