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

    # We add entities dynamically on each coordinator refresh so that newly
    # discovered lifts are picked up without reloading the integration.
    known_lift_names: set[str] = set()

    def _add_new_lifts() -> None:
        lifts: list[dict[str, Any]] = (coordinator.data or {}).get(KEY_LIFTS, {}).get("lifts", [])
        new_entities = []
        for lift in lifts:
            name = lift.get("name", "")
            if name and name not in known_lift_names:
                known_lift_names.add(name)
                new_entities.append(LiftBinarySensor(coordinator, lift))
        if new_entities:
            async_add_entities(new_entities)

    # Add lifts that are available at setup time.
    _add_new_lifts()

    # Subscribe to future updates so new lifts are added dynamically.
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
        self._lift_name: str = lift["name"]
        self._lift_type: str = lift.get("lift_type", "unknown")
        resort_cfg = SKISTAR_RESORTS[coordinator.resort_key]
        resort_label = resort_cfg["label"]

        # Stable unique ID derived from resort + lift name
        safe_name = self._lift_name.lower().replace(" ", "_").replace("/", "_")
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_lift_{safe_name}"
        self._attr_name = self._lift_name

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.resort_key)},
            name=f"SkiStar {resort_label}",
            manufacturer="SkiStar AB",
            model="Cloud polling",
            configuration_url=(
                f"{resort_cfg['base_url']}/{resort_cfg['lang']}/"
                f"{resort_cfg['path_prefix']}/{resort_cfg['slug']}/"
            ),
        )

    @property
    def is_on(self) -> bool | None:
        """Return True if the lift is open."""
        lift = self._current_lift_data()
        if lift is None:
            return None
        return lift.get("status") == "open"

    @property
    def icon(self) -> str:
        # data-icon-värden: "lift-chairlift" | "lift-t-bar" |
        #                   "lift-button-lift" | "lift-conveyor-belt"
        t = self._lift_type.lower()
        if "chairlift" in t or "chair" in t:
            return "mdi:chair-rolling"
        if "t-bar" in t or "button" in t or "drag" in t:
            return "mdi:ski"
        if "conveyor" in t:
            return "mdi:escalator"
        return "mdi:gondola"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lift = self._current_lift_data()
        if lift is None:
            return {}
        return {
            "lift_type": lift.get("lift_type", self._lift_type),
            "hours":     lift.get("hours"),
            "status_raw": lift.get("status"),
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _current_lift_data(self) -> dict[str, Any] | None:
        """Look up this lift in the latest coordinator data."""
        lifts: list[dict[str, Any]] = (
            (self.coordinator.data or {}).get(KEY_LIFTS, {}).get("lifts", [])
        )
        for lift in lifts:
            if lift.get("name") == self._lift_name:
                return lift
        return None
