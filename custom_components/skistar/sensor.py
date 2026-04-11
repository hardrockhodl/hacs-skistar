"""Sensor-plattform för SkiStar-integrationen.

Skapar entiteter dynamiskt efter första coordinator-uppdateringen:
  • TemperatureSensor och WindSensor per delområde × position (topp/dal)
  • SnowDepthSensor per delområde
  • LiftCountSensor och SlopeCountSensor (statiska räknare)
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTRIBUTION,
    DOMAIN,
    KEY_LIFTS,
    KEY_SLOPES,
    KEY_SNOW,
    KEY_WEATHER,
    SKISTAR_RESORTS,
)
from .coordinator import SkiStarCoordinator

_LOGGER = logging.getLogger(__name__)

_CM = "cm"


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SkiStarCoordinator = hass.data[DOMAIN][entry.entry_id]
    has_weather = bool(coordinator.resort_cfg.get("weather_areas"))

    # Räknarsensorer skapas direkt; de är aldrig None om has_weather är True.
    if has_weather:
        async_add_entities([
            LiftCountSensor(coordinator),
            SlopeCountSensor(coordinator),
        ])

    # Dynamiska sensorer tillkommer när coordinator-data är tillgänglig.
    known_weather_keys: set[str] = set()
    known_snow_keys: set[str] = set()

    def _add_new_sensors() -> None:
        data    = coordinator.data or {}
        weather = data.get(KEY_WEATHER, {})
        snow    = data.get(KEY_SNOW, {})
        new: list[SensorEntity] = []

        for area_key, area_data in weather.items():
            if area_key not in known_weather_keys:
                known_weather_keys.add(area_key)
                new.append(TemperatureSensor(coordinator, area_key, area_data))
                new.append(WindSensor(coordinator, area_key, area_data))

        for area_key, area_data in snow.items():
            if area_key not in known_snow_keys:
                known_snow_keys.add(area_key)
                new.append(SnowDepthSensor(coordinator, area_key, area_data))

        if new:
            async_add_entities(new)

    _add_new_sensors()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_sensors))


# ---------------------------------------------------------------------------
# Bas
# ---------------------------------------------------------------------------

class _SkiStarSensor(CoordinatorEntity[SkiStarCoordinator], SensorEntity):
    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        resort_cfg = SKISTAR_RESORTS[coordinator.resort_key]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.resort_key)},
            name=f"SkiStar {resort_cfg['name']}",
            manufacturer="SkiStar AB",
            model="Cloud polling",
            configuration_url=(
                f"https://www.skistar.com/en/ski-destinations/{resort_cfg['slug']}/"
            ),
        )


# ---------------------------------------------------------------------------
# Vädersensorer
# ---------------------------------------------------------------------------

class TemperatureSensor(_SkiStarSensor):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class  = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_icon = "mdi:thermometer"

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        area_key: str,
        area_data: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._area_key = area_key
        area_name = area_data.get("area_name", area_key)
        position  = area_data.get("position", "").capitalize()
        self._attr_name      = f"{area_name} {position} – Temperatur"
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_temp_{area_key}"

    @property
    def native_value(self) -> float | None:
        return (
            (self.coordinator.data or {})
            .get(KEY_WEATHER, {})
            .get(self._area_key, {})
            .get("temperature")
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = (self.coordinator.data or {}).get(KEY_WEATHER, {}).get(self._area_key, {})
        return {"feels_like": d.get("feels_like")}


class WindSensor(_SkiStarSensor):
    # Ingen device_class – förhindrar HA:s automatiska m/s → km/h-konvertering.
    _attr_state_class  = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfSpeed.METERS_PER_SECOND
    _attr_icon = "mdi:weather-windy"

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        area_key: str,
        area_data: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._area_key = area_key
        area_name = area_data.get("area_name", area_key)
        position  = area_data.get("position", "").capitalize()
        self._attr_name      = f"{area_name} {position} – Vind"
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_wind_{area_key}"

    @property
    def native_value(self) -> float | None:
        return (
            (self.coordinator.data or {})
            .get(KEY_WEATHER, {})
            .get(self._area_key, {})
            .get("wind_speed")
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = (self.coordinator.data or {}).get(KEY_WEATHER, {}).get(self._area_key, {})
        # wind_gust_ms är i m/s – samma råenhet som state-värdet (native_unit_of_measurement).
        # HA konverterar aldrig attribut, så enheten matchar alltid state.
        return {"wind_gust_ms": d.get("wind_gust_ms")}


# ---------------------------------------------------------------------------
# Snödjupssensor
# ---------------------------------------------------------------------------

class SnowDepthSensor(_SkiStarSensor):
    _attr_state_class  = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = _CM
    _attr_icon = "mdi:snowflake"

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        area_key: str,
        area_data: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._area_key = area_key
        area_name = area_data.get("area_name", area_key)
        self._attr_name      = f"{area_name} – Snödjup"
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_snow_{area_key}"

    @property
    def native_value(self) -> int | None:
        return (
            (self.coordinator.data or {})
            .get(KEY_SNOW, {})
            .get(self._area_key, {})
            .get("depth_cm")
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = (self.coordinator.data or {}).get(KEY_SNOW, {}).get(self._area_key, {})
        return {
            "last_24h_cm": d.get("last_24h_cm"),
            "last_72h_cm": d.get("last_72h_cm"),
        }


# ---------------------------------------------------------------------------
# Räknarsensorer
# ---------------------------------------------------------------------------

class LiftCountSensor(_SkiStarSensor):
    _attr_icon                        = "mdi:gondola"
    _attr_state_class                 = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement  = "liftar"
    _attr_name                        = "Liftar öppna"

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_lifts_open"

    @property
    def native_value(self) -> int | None:
        return (self.coordinator.data or {}).get(KEY_LIFTS, {}).get("lifts_open")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = (self.coordinator.data or {}).get(KEY_LIFTS, {})
        return {
            "lifts_total":  d.get("lifts_total"),
            "lifts_closed": d.get("lifts_closed"),
        }


class SlopeCountSensor(_SkiStarSensor):
    _attr_icon                        = "mdi:ski"
    _attr_state_class                 = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement  = "nedfarter"
    _attr_name                        = "Nedfarter öppna"

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_slopes_open"

    @property
    def native_value(self) -> int | None:
        return (self.coordinator.data or {}).get(KEY_SLOPES, {}).get("slopes_open")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = (self.coordinator.data or {}).get(KEY_SLOPES, {})
        return {
            "slopes_total":  d.get("slopes_total"),
            "slopes_closed": d.get("slopes_closed"),
        }
