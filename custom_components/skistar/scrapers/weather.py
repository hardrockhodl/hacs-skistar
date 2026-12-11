"""Weather scraper – bekräftade CSS-selektorer från main-scripts.min.js (2026-04-11).

Endpoint: GET /Lpv/Forecast?lang=sv&area={area_key}
Delområdena hämtas parallellt.

Vindstruktur i HTML:
    <h5 class="lpv-info-list__value">
        <span class="mb-0"><span>6</span>&nbsp;<span>m/s</span></span>
        <span class="lpv-info-list__value--gust mt-1">Vindbyar 10&nbsp;<span>m/s</span></span>
    </h5>

Vindbyar-spannet decomposeras ur en kopia av item-elementet för att isolera
grundvinden, så originalet förblir intakt för övriga selektorer.

Returstruktur (en nyckel per delområde × position):
    {
        "areby_topp": {
            "area_name":    "Åre by",
            "position":     "topp",
            "temperature":  -5.0,    # °C
            "feels_like":   -12.0,   # °C
            "wind_speed":   6.0,     # m/s
            "wind_gust_ms": 10.0,    # m/s (råenhet, ej konverterad av HA)
        },
        "areby_dal": { … },
        …
    }
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
from typing import Any

from ..const import FORECAST_URL
from .base import BaseScraper, make_soup, text_of

_LOGGER = logging.getLogger(__name__)

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _first_num(text: str | None) -> float | None:
    """Returnera första talet i en sträng, eller None."""
    if not text:
        return None
    m = _NUM_RE.search(text)
    return float(m.group()) if m else None


def _parse_wind(item: Any) -> tuple[float | None, float | None]:
    """Extrahera (wind_speed, wind_gust) ur ett .lpv-info-weather-summary__item.

    Vindbyar-spannet (.lpv-info-list__value--gust) läses av *innan* det
    decomposeras ur en kopia av elementet, så att grundvindens text kan
    isoleras utan att påverka originaldokumentet.
    """
    wind_el = item.select_one(".lpv-info-list__value")
    if not wind_el:
        return None, None

    # Läs gust ur originalet innan vi gör kopian
    gust_el = wind_el.select_one(".lpv-info-list__value--gust")
    wind_gust = _first_num(gust_el.get_text(strip=True)) if gust_el else None

    # Kopia av wind_el: ta bort gust-spannet för att isolera grundvinden
    wind_copy = copy.copy(wind_el)
    gust_copy = wind_copy.select_one(".lpv-info-list__value--gust")
    if gust_copy:
        gust_copy.decompose()
    wind_speed = _first_num(wind_copy.get_text(strip=True))

    return wind_speed, wind_gust


def _parse_forecast(html: str, area_key: str, area_name: str) -> dict[str, Any]:
    """Parsa en Forecast-sida till poster för topp och dal.  Körs i executorn."""
    soup = make_soup(html)
    result: dict[str, Any] = {}

    # Sidan renderar två .lpv-info-weather-summary__item:
    #   index 0 = toppstation, index 1 = dalstation
    items = soup.select(".lpv-info-weather-summary .lpv-info-weather-summary__item")

    for position, it in zip(("topp", "dal"), items):
        temp_el = it.select_one(".lpv-info-weather__text")

        # feels_like: separat <p>/<span> med klass __description,
        # intill temperaturen – inte inuti .lpv-info-list
        feels_el = it.select_one(
            ".lpv-info-weather__description:not(.lpv-info-list__value)"
        )

        wind_speed, wind_gust = _parse_wind(it)

        result[f"{area_key}_{position}"] = {
            "area_name":    area_name,
            "position":     position,
            "temperature":  _first_num(text_of(temp_el)),
            "feels_like":   _first_num(text_of(feels_el)),
            "wind_speed":   wind_speed,
            "wind_gust_ms": wind_gust,  # m/s, same raw unit as wind_speed
        }

    return result


class WeatherScraper(BaseScraper):
    """Hämtar väderdata för alla delområden i ett resort."""

    async def fetch(self) -> dict[str, Any]:
        weather_areas = self._resort.get("weather_areas") or {}
        area_results = await asyncio.gather(
            *(self._fetch_area(key, info["name"]) for key, info in weather_areas.items())
        )

        result: dict[str, Any] = {}
        for area_result in area_results:
            result.update(area_result)

        _LOGGER.debug("WeatherScraper: %d delområdesposter", len(result))
        return result

    async def _fetch_area(self, area_key: str, area_name: str) -> dict[str, Any]:
        try:
            return await self._fetch_parsed(
                FORECAST_URL.format(area_key=area_key),
                _parse_forecast, area_key, area_name,
            )
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("Väder %s: nätverksfel – %s", area_key, exc)
            return {}
