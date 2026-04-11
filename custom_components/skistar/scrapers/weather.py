"""Weather scraper – bekräftade CSS-selektorer från main-scripts.min.js (2026-04-11).

Endpoint: GET /Lpv/Forecast?lang=sv&area={area_key}

Returstruktur (en nyckel per delområde × position):
    {
        "areby_topp": {
            "area_name":   "Åre by",
            "position":    "topp",
            "temperature": -5.0,    # °C
            "feels_like":  -12.0,   # °C
            "wind_speed":  14.0,    # m/s
            "wind_gust":   16.0,    # m/s
        },
        "areby_dal": { … },
        …
    }
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ..const import FORECAST_URL
from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

# Antal siffror i en vindtext: "14 m/s  Vindbyar 16 m/s" → [14.0, 16.0]
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _nums(text: str | None) -> list[float]:
    """Extrahera alla tal ur en sträng."""
    return [float(m) for m in _NUM_RE.findall(text or "")]


def _first_num(text: str | None) -> float | None:
    ns = _nums(text)
    return ns[0] if ns else None


class WeatherScraper(BaseScraper):
    """Hämtar väderdata för alla delområden i ett resort."""

    async def fetch(self) -> dict[str, Any]:
        result: dict[str, Any] = {}

        for area_key, info in self._resort["weather_areas"].items():
            if info.get("tab_id") is None:
                # Hemsedal / Hammarbybacken har okänt tab_id – hoppa över
                _LOGGER.debug("Hoppar över %s – tab_id okänt", area_key)
                continue
            try:
                soup = await self._fetch_html(
                    FORECAST_URL.format(area_key=area_key)
                )
            except Exception as exc:
                _LOGGER.warning("Väder %s: nätverksfel – %s", area_key, exc)
                continue

            # Sidan renderar två .lpv-info-weather-summary__item:
            #   index 0 = toppstation, index 1 = dalstation
            items = soup.select(
                ".lpv-info-weather-summary .lpv-info-weather-summary__item"
            )

            for n, position in enumerate(["topp", "dal"]):
                if n >= len(items):
                    break
                it = items[n]

                temp_el  = it.select_one(".lpv-info-weather__text")
                feels_el = it.select_one(".lpv-info-weather__description")
                wind_el  = it.select_one(".lpv-info-list__value")

                wind_text = self._text(wind_el) or ""
                wind_nums = _nums(wind_text)

                result[f"{area_key}_{position}"] = {
                    "area_name":   info["name"],
                    "position":    position,
                    "temperature": _first_num(self._text(temp_el)),
                    "feels_like":  _first_num(self._text(feels_el)),
                    # "14 m/s  Vindbyar 16 m/s" → wind=14, gust=16
                    "wind_speed":  wind_nums[0] if wind_nums else None,
                    "wind_gust":   wind_nums[1] if len(wind_nums) > 1 else (
                                   wind_nums[0] if wind_nums else None
                               ),
                }

        _LOGGER.debug("WeatherScraper: %d delområdesposter", len(result))
        return result
