"""DataUpdateCoordinator för SkiStar-integrationen."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    KEY_CAMERAS,
    KEY_LIFTS,
    KEY_SLOPES,
    KEY_SNOW,
    KEY_WEATHER,
    MAX_CONCURRENT_REQUESTS,
    MAX_STALE_UPDATES,
    SKISTAR_RESORTS,
)
from .scrapers import CamerasScraper, LiftsSlopesScraper, SnowScraper, WeatherScraper

_LOGGER = logging.getLogger(__name__)

_DATA_KEYS = (KEY_WEATHER, KEY_LIFTS, KEY_SLOPES, KEY_SNOW, KEY_CAMERAS)
_JOB_LIFTS_SLOPES = "lifts_slopes"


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
            "lifts": [{"name": str, "display_name": str, "area": str,
                       "status": "open"|"closed"|"unknown",
                       "lift_type": str|None, "hours": str|None, …}],
            "lifts_open": int, "lifts_closed": int, "lifts_total": int,
        },
        "slopes": {
            "slopes": [{"name": str, "display_name": str, "area": str,
                        "status": "open"|"closed"|"unknown",
                        "difficulty": str|None, …}],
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

    En källa som inte ger någon data återanvänder sitt föregående värde i högst
    MAX_STALE_UPDATES uppdateringar. Därefter blir värdet en tom dict och
    entiteterna för den källan otillgängliga.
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
        # HA:s delade session – HA äger livscykeln, vi stänger den aldrig.
        self._session = async_get_clientsession(hass)
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
        self._stale_counts: dict[str, int] = {}

    async def _async_update_data(self) -> dict[str, Any]:
        """Kör alla scrapers parallellt och slår ihop resultaten."""
        resort = self.resort_cfg
        scraper_args = (self._session, resort, self._semaphore)

        jobs: dict[str, Coroutine[Any, Any, dict[str, Any]]] = {
            KEY_CAMERAS: CamerasScraper(*scraper_args).fetch(),
        }
        if resort.get("weather_areas"):
            jobs[KEY_WEATHER] = WeatherScraper(*scraper_args).fetch()
            jobs[KEY_SNOW] = SnowScraper(*scraper_args).fetch()
            jobs[_JOB_LIFTS_SLOPES] = LiftsSlopesScraper(*scraper_args).fetch()
        else:
            _LOGGER.debug(
                "[%s] weather_areas är tom – hoppar över väder/lift/snö-scraping",
                self.resort_key,
            )

        results = await asyncio.gather(*jobs.values(), return_exceptions=True)

        fresh: dict[str, dict[str, Any]] = {}
        for job_name, result in zip(jobs, results):
            if isinstance(result, BaseException):
                _LOGGER.warning(
                    "[%s] %s scraper kastade: %s", self.resort_key, job_name, result
                )
                result = {}
            fresh[job_name] = result

        lifts_slopes = fresh.pop(_JOB_LIFTS_SLOPES, {})
        fresh[KEY_LIFTS] = lifts_slopes.get(KEY_LIFTS, {})
        fresh[KEY_SLOPES] = lifts_slopes.get(KEY_SLOPES, {})

        previous = self.data or {}
        data = {
            key: self._merge(key, fresh.get(key, {}), previous.get(key, {}))
            for key in _DATA_KEYS
        }

        if not any(data.values()):
            raise UpdateFailed(
                f"Alla scrapers returnerade tom data för '{self.resort_key}'. "
                "Webbplatsens struktur kan ha ändrats."
            )

        return data

    def _merge(
        self, key: str, fresh: dict[str, Any], old: dict[str, Any]
    ) -> dict[str, Any]:
        """Returnera färsk data, eller föregående data om den inte är för gammal."""
        if fresh:
            self._stale_counts[key] = 0
            return fresh
        if not old:
            return {}

        misses = self._stale_counts.get(key, 0) + 1
        self._stale_counts[key] = misses
        if misses > MAX_STALE_UPDATES:
            _LOGGER.warning(
                "[%s] %s har inte gett någon data på %d uppdateringar – "
                "slutar återanvända gamla värden",
                self.resort_key, key, misses,
            )
            return {}

        _LOGGER.debug(
            "[%s] %s returnerade ingen data – återanvänder föregående (%d/%d)",
            self.resort_key, key, misses, MAX_STALE_UPDATES,
        )
        return old


# Config entry vars runtime_data är coordinatorn.
SkiStarConfigEntry = ConfigEntry[SkiStarCoordinator]
