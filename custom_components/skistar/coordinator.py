"""DataUpdateCoordinator för SkiStar-integrationen."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    KEY_CAMERAS,
    KEY_LIFTS,
    KEY_SLOPES,
    KEY_SNOW,
    KEY_WEATHER,
    SKISTAR_RESORTS,
)
from .scrapers import CamerasScraper, LiftScraper, SlopesScraper, SnowScraper, WeatherScraper

_LOGGER = logging.getLogger(__name__)


class SkiStarCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Samordnar scrapers med asyncio.gather.

    coordinator.data-layout
    ────────────────────────
    {
        "weather": {
            "areby_topp": {"area_name": "Åre by", "position": "topp",
                           "temperature": -5.0, "feels_like": -12.0,
                           "wind_speed": 6.0, "wind_gust_ms": 10.0},
            …
        },
        "lifts": {
            "lifts": [{"name": str, "status": "open"|"closed",
                       "lift_type": str, "hours": str}],
            "lifts_open": int, "lifts_closed": int, "lifts_total": int,
        },
        "slopes": {
            "slopes": [{"name": str, "number": str, "status": "open"|"closed",
                        "difficulty": str}],
            "slopes_open": int, "slopes_closed": int, "slopes_total": int,
        },
        "snow": {
            "areby": {"area_name": "Åre by", "depth_cm": 54,
                      "last_24h_cm": 0, "last_72h_cm": 2},
            …
        },
        "cameras": {
            "77": {"name": "Stjärntorget", "image_url": "https://…", "cam_id": 77},
            …
        },
    }
    """

    def __init__(
        self,
        hass: HomeAssistant,
        resort_key: str,
        scan_interval: int,
    ) -> None:
        self.resort_key = resort_key
        self.resort_cfg = SKISTAR_RESORTS[resort_key]

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{resort_key}",
            update_interval=timedelta(minutes=scan_interval),
        )
        self._session: aiohttp.ClientSession | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def _async_setup(self) -> None:
        self._session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=True)
        )

    async def async_shutdown(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()
        await super().async_shutdown()

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        """Kör alla scrapers parallellt och slår ihop resultaten."""
        if self._session is None or self._session.closed:
            await self._async_setup()

        assert self._session is not None

        resort      = self.resort_cfg
        has_weather = bool(resort.get("weather_areas"))

        cameras_scraper = CamerasScraper(self._session, resort)

        if has_weather:
            _scraper_names = ["weather", "lifts", "slopes", "snow", "cameras"]
            _results = await asyncio.gather(
                WeatherScraper(self._session, resort).fetch(),
                LiftScraper(self._session, resort).fetch(),
                SlopesScraper(self._session, resort).fetch(),
                SnowScraper(self._session, resort).fetch(),
                cameras_scraper.fetch(),
                return_exceptions=True,
            )
            for _name, _r in zip(_scraper_names, _results):
                if isinstance(_r, Exception):
                    _LOGGER.warning("[%s] %s scraper kastade: %s", self.resort_key, _name, _r)
            weather_data, lifts_data, slopes_data, snow_data, cameras_data = [
                {} if isinstance(r, Exception) else r for r in _results
            ]
        else:
            _LOGGER.debug(
                "[%s] weather_areas är tom – hoppar över väder/lift/snö-scraping",
                self.resort_key,
            )
            cameras_data = await cameras_scraper.fetch()
            weather_data, lifts_data, slopes_data, snow_data = {}, {}, {}, {}

        previous = self.data or {}

        def _merge(key: str, fresh: dict) -> dict:
            if fresh:
                return fresh
            old = previous.get(key, {})
            if old:
                _LOGGER.debug(
                    "[%s] %s returnerade ingen data – återanvänder föregående",
                    self.resort_key, key,
                )
            return old

        data = {
            KEY_WEATHER: _merge(KEY_WEATHER, weather_data),
            KEY_LIFTS:   _merge(KEY_LIFTS,   lifts_data),
            KEY_SLOPES:  _merge(KEY_SLOPES,  slopes_data),
            KEY_SNOW:    _merge(KEY_SNOW,    snow_data),
            KEY_CAMERAS: _merge(KEY_CAMERAS, cameras_data),
        }

        if not any(data.values()):
            raise UpdateFailed(
                f"Alla scrapers returnerade tom data för '{self.resort_key}'. "
                "Webbplatsens struktur kan ha ändrats."
            )

        return data
