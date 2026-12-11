"""Sensor-plattform för SkiStar-integrationen.

Skapar entiteter dynamiskt efter första coordinator-uppdateringen:
  • TemperatureSensor, FeelsLikeSensor, WindSensor och WindGustSensor
    per delområde × position (topp/dal)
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
from homeassistant.const import UnitOfLength, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, KEY_LIFTS, KEY_SLOPES, KEY_SNOW, KEY_WEATHER
from .coordinator import SkiStarConfigEntry, SkiStarCoordinator
from .entity import SkiStarEntity

_LOGGER = logging.getLogger(__name__)

# Väderpostens position → suffix i translation_key
_POSITION_KEYS = {"topp": "top", "dal": "valley"}


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkiStarConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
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
                new.extend(
                    sensor_cls(coordinator, area_key, area_data)
                    for sensor_cls in (
                        TemperatureSensor, FeelsLikeSensor, WindSensor, WindGustSensor,
                    )
                )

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

class _SkiStarSensor(SkiStarEntity, SensorEntity):
    """Sensor som läser ur coordinator.data[_data_key].

    Delområdessensorer sätter _area_key; sensorn blir otillgänglig när dess
    källa (eller dess delområde) saknas i coordinator-datan.
    """

    _data_key: str
    _area_key: str | None = None

    @property
    def _source(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._data_key) or {}

    @property
    def _area(self) -> dict[str, Any]:
        return self._source.get(self._area_key) or {}

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        source = self._source
        return bool(source) if self._area_key is None else self._area_key in source


# ---------------------------------------------------------------------------
# Vädersensorer
# ---------------------------------------------------------------------------

class _WeatherSensor(_SkiStarSensor):
    """En vädersensor per delområde × position (topp/dal).

    Subklasserna anger vilket värde i väderposten de visar (_value_key),
    prefixet för translation_key och den del av unique_id som skiljer dem åt.
    """

    _data_key = KEY_WEATHER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _value_key: str
    _translation_prefix: str
    _unique_id_part: str

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        area_key: str,
        area_data: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._area_key = area_key
        position = _POSITION_KEYS.get(area_data.get("position", ""), "top")
        self._attr_translation_key = f"{self._translation_prefix}_{position}"
        self._attr_translation_placeholders = {
            "area": area_data.get("area_name", area_key)
        }
        self._attr_unique_id = (
            f"{DOMAIN}_{coordinator.resort_key}_{self._unique_id_part}_{area_key}"
        )

    @property
    def native_value(self) -> float | None:
        return self._area.get(self._value_key)


class TemperatureSensor(_WeatherSensor):
    _value_key = "temperature"
    _translation_prefix = "temperature"
    _unique_id_part = "temp"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_icon = "mdi:thermometer"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"feels_like": self._area.get("feels_like")}


class FeelsLikeSensor(_WeatherSensor):
    _value_key = "feels_like"
    _translation_prefix = "feels_like"
    _unique_id_part = "feels_like"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_icon = "mdi:thermometer-lines"


class WindSensor(_WeatherSensor):
    _value_key = "wind_speed"
    _translation_prefix = "wind"
    _unique_id_part = "wind"
    # suggested_unit håller kvar m/s som visningsenhet; användaren kan byta i UI:t.
    _attr_device_class = SensorDeviceClass.WIND_SPEED
    _attr_native_unit_of_measurement = UnitOfSpeed.METERS_PER_SECOND
    _attr_suggested_unit_of_measurement = UnitOfSpeed.METERS_PER_SECOND
    _attr_icon = "mdi:weather-windy"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # wind_gust_ms är alltid i m/s, även om användaren byter visningsenhet
        # på sensorn. HA konverterar aldrig attribut.
        return {"wind_gust_ms": self._area.get("wind_gust_ms")}


class WindGustSensor(_WeatherSensor):
    _value_key = "wind_gust_ms"
    _translation_prefix = "wind_gust"
    _unique_id_part = "wind_gust"
    _attr_device_class = SensorDeviceClass.WIND_SPEED
    _attr_native_unit_of_measurement = UnitOfSpeed.METERS_PER_SECOND
    _attr_suggested_unit_of_measurement = UnitOfSpeed.METERS_PER_SECOND
    _attr_icon = "mdi:weather-windy-variant"


# ---------------------------------------------------------------------------
# Snödjupssensor
# ---------------------------------------------------------------------------

class SnowDepthSensor(_SkiStarSensor):
    _data_key = KEY_SNOW
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class  = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfLength.CENTIMETERS
    _attr_translation_key = "snow_depth"
    _attr_icon = "mdi:snowflake"

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        area_key: str,
        area_data: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._area_key = area_key
        self._attr_translation_placeholders = {
            "area": area_data.get("area_name", area_key)
        }
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_snow_{area_key}"

    @property
    def native_value(self) -> int | None:
        return self._area.get("depth_cm")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self._area
        return {
            "last_24h_cm": d.get("last_24h_cm"),
            "last_72h_cm": d.get("last_72h_cm"),
        }


# ---------------------------------------------------------------------------
# Räknarsensorer
# ---------------------------------------------------------------------------

class LiftCountSensor(_SkiStarSensor):
    _data_key                         = KEY_LIFTS
    _attr_icon                        = "mdi:gondola"
    _attr_state_class                 = SensorStateClass.MEASUREMENT
    _attr_translation_key             = "lifts_open"

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_lifts_open"

    @property
    def native_value(self) -> int | None:
        return self._source.get("lifts_open")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self._source
        return {
            "lifts_total":  d.get("lifts_total"),
            "lifts_closed": d.get("lifts_closed"),
        }


class SlopeCountSensor(_SkiStarSensor):
    _data_key                         = KEY_SLOPES
    _attr_icon                        = "mdi:ski"
    _attr_state_class                 = SensorStateClass.MEASUREMENT
    _attr_translation_key             = "slopes_open"

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_slopes_open"

    @property
    def native_value(self) -> int | None:
        return self._source.get("slopes_open")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self._source
        return {
            "slopes_total":  d.get("slopes_total"),
            "slopes_closed": d.get("slopes_closed"),
        }
