"""Binary sensor platform for the SkiStar integration.

One entity per lift, one entity per slope.
"""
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

from .const import ATTRIBUTION, DOMAIN, KEY_LIFTS, KEY_SLOPES, SKISTAR_RESORTS
from .coordinator import SkiStarCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one binary sensor per lift and one per slope."""
    coordinator: SkiStarCoordinator = hass.data[DOMAIN][entry.entry_id]

    known_lift_keys:  set[str] = set()
    known_slope_keys: set[str] = set()

    def _add_new_entities() -> None:
        data = coordinator.data or {}
        new: list = []

        for lift in data.get(KEY_LIFTS, {}).get("lifts", []):
            key = lift.get("name", "")
            if key and key not in known_lift_keys:
                known_lift_keys.add(key)
                new.append(LiftBinarySensor(coordinator, lift))

        for slope in data.get(KEY_SLOPES, {}).get("slopes", []):
            key = slope.get("name", "")
            if key and key not in known_slope_keys:
                known_slope_keys.add(key)
                new.append(SlopeBinarySensor(coordinator, slope))

        if new:
            async_add_entities(new)

    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))


# ---------------------------------------------------------------------------
# Shared device info helper
# ---------------------------------------------------------------------------

def _device_info(coordinator: SkiStarCoordinator) -> DeviceInfo:
    resort_cfg = SKISTAR_RESORTS[coordinator.resort_key]
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.resort_key)},
        name=f"SkiStar {resort_cfg['name']}",
        manufacturer="SkiStar AB",
        model="Cloud polling",
        configuration_url=(
            f"https://www.skistar.com/en/ski-destinations/{resort_cfg['slug']}/"
        ),
    )


# ---------------------------------------------------------------------------
# Lift binary sensor
# ---------------------------------------------------------------------------

class LiftBinarySensor(CoordinatorEntity[SkiStarCoordinator], BinarySensorEntity):
    """Binary sensor representing a single ski lift.  ``is_on`` = open."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.OPENING

    def __init__(self, coordinator: SkiStarCoordinator, lift: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._lift_key:  str       = lift["name"]
        self._lift_type: str | None = lift.get("lift_type")

        safe_key = self._lift_key.replace(" ", "_").replace("/", "_")
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_lift_{safe_key}"

        display = lift.get("display_name") or self._lift_key
        area    = lift.get("area", "")
        self._attr_name       = f"{area} – {display}" if area else display
        self._attr_device_info = _device_info(coordinator)

    @property
    def is_on(self) -> bool | None:
        lift = self._current_lift_data()
        return None if lift is None else lift.get("status") == "open"

    @property
    def icon(self) -> str:
        t = self._lift_type or ""
        if t == "chairlift":
            return "mdi:chair-rolling"
        if t == "gondola":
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
            "entity_kind":   "lift",
            "display_name":  lift.get("display_name"),
            "area":          lift.get("area"),
            "lift_type":     lift.get("lift_type"),
            "hours":         lift.get("hours"),
            "queue_status":  lift.get("queue_status"),
            "status_raw":    lift.get("status"),
            "closed_reason": lift.get("closed_reason"),
        }
        return {k: v for k, v in raw.items() if v is not None}

    def _current_lift_data(self) -> dict[str, Any] | None:
        for lift in (self.coordinator.data or {}).get(KEY_LIFTS, {}).get("lifts", []):
            if lift.get("name") == self._lift_key:
                return lift
        return None


# ---------------------------------------------------------------------------
# Slope binary sensor
# ---------------------------------------------------------------------------

class SlopeBinarySensor(CoordinatorEntity[SkiStarCoordinator], BinarySensorEntity):
    """Binary sensor representing a single ski slope.  ``is_on`` = open."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.OPENING

    def __init__(self, coordinator: SkiStarCoordinator, slope: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._slope_key: str = slope["name"]

        safe_key = self._slope_key.replace(" ", "_").replace("/", "_")
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_slope_{safe_key}"

        display = slope.get("display_name") or self._slope_key
        area    = slope.get("area", "")
        self._attr_name       = f"{area} – {display}" if area else display
        self._attr_device_info = _device_info(coordinator)

    @property
    def is_on(self) -> bool | None:
        slope = self._current_slope_data()
        return None if slope is None else slope.get("status") == "open"

    @property
    def icon(self) -> str:
        slope = self._current_slope_data()
        difficulty = (slope or {}).get("difficulty", "")
        if difficulty in ("green-park", "blue-park"):
            return "mdi:snowboard"
        return "mdi:ski"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        slope = self._current_slope_data()
        if slope is None:
            return {}
        raw = {
            "entity_kind":   "slope",
            "display_name":  slope.get("display_name"),
            "area":          slope.get("area"),
            "difficulty":    slope.get("difficulty"),
            "status_raw":    slope.get("status"),
            "closed_reason": slope.get("closed_reason"),
        }
        return {k: v for k, v in raw.items() if v is not None}

    def _current_slope_data(self) -> dict[str, Any] | None:
        for slope in (self.coordinator.data or {}).get(KEY_SLOPES, {}).get("slopes", []):
            if slope.get("name") == self._slope_key:
                return slope
        return None
