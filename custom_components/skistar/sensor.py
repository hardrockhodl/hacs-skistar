"""Sensor-plattform för SkiStar-integrationen.

Skapar entiteter dynamiskt efter första coordinator-uppdateringen:
  • En temperatur-sensor och en vindsensor per delområde × position (topp/dal)
    t.ex. "Åre Högzon Topp – Temperatur"
  • En statisk sensor för antal öppna liftar
  • En statisk sensor för antal öppna nedfarter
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
    KEY_WEATHER,
    SKISTAR_RESORTS,
)
from .coordinator import SkiStarCoordinator

_LOGGER = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SkiStarCoordinator = hass.data[DOMAIN][entry.entry_id]

    known_area_keys: set[str] = set()

    def _add_new_sensors() -> None:
        weather: dict[str, Any] = (coordinator.data or {}).get(KEY_WEATHER, {})
        new: list[SensorEntity] = []

        # ── Vädersensorer per delområde ───────────────────────────────
        for area_key, area_data in weather.items():
            if area_key in known_area_keys:
                continue
            known_area_keys.add(area_key)
            new.append(TemperatureSensor(coordinator, area_key, area_data))
            new.append(WindSensor(coordinator, area_key, area_data))

        # ── Statiska räknarsensorer (skapas bara en gång) ─────────────
        if not known_area_keys - set(weather.keys()):
            # Första gången: lägg till räknare
            pass

        if new:
            async_add_entities(new)

    # Räknarsensorer skapas bara om orten har väder/liftdata
    has_weather = bool(coordinator.resort_cfg.get("weather_areas"))
    if has_weather:
        async_add_entities([
            LiftCountSensor(coordinator),
            SlopeCountSensor(coordinator),
        ])

    # Dynamiska vädersensorer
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
    """Temperatur för ett specifikt delområde och position."""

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
        self._attr_name = f"{area_name} {position} – Temperatur"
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
    """Vindhastighet för ett specifikt delområde och position."""

    _attr_device_class = SensorDeviceClass.WIND_SPEED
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
        self._attr_name = f"{area_name} {position} – Vind"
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
        # wind_gust rapporteras i m/s – samma råenhet som native_unit_of_measurement.
        # HA konverterar state-värdet till användarens enhet (t.ex. km/h) men
        # konverterar aldrig attribut; båda är m/s och konsekvent märkta.
        return {"wind_gust_ms": d.get("wind_gust")}


# ---------------------------------------------------------------------------
# Räknarsensorer
# ---------------------------------------------------------------------------

class LiftCountSensor(_SkiStarSensor):
    """Antal öppna liftar."""

    _attr_icon       = "mdi:gondola"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name       = "Liftar öppna"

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
    """Antal öppna nedfarter."""

    _attr_icon       = "mdi:ski"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name       = "Nedfarter öppna"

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
