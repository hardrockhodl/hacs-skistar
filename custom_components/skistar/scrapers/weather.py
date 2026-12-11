"""Weather scraper – CSS-selektorer bekräftade mot skistar.com 2026-12-11.

SkiStar prefixar sedan hösten 2026 alla komponentklasser med "c-".

Endpoint: GET /Lpv/Forecast?lang=sv&area={area_key}
Delområdena hämtas parallellt.

Vindstruktur i HTML:
    <span class="c-lpv-info-list__value">
        <span>6 m/s</span>
        <span class="c-lpv-info-list__value--gust">Vindbyar 10 m/s</span>
    </span>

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
    """Extrahera (wind_speed, wind_gust) ur ett .c-lpv-info-weather-summary__item.

    Vindbyar-spannet (.c-lpv-info-list__value--gust) läses av *innan* det
    decomposeras ur en kopia av elementet, så att grundvindens text kan
    isoleras utan att påverka originaldokumentet.
    """
    wind_el = item.select_one(".c-lpv-info-list__value")
    if not wind_el:
        return None, None

    # Läs gust ur originalet innan vi gör kopian
    gust_el = wind_el.select_one(".c-lpv-info-list__value--gust")
    wind_gust = _first_num(gust_el.get_text(strip=True)) if gust_el else None

    # Kopia av wind_el: ta bort gust-spannet för att isolera grundvinden
    wind_copy = copy.copy(wind_el)
    gust_copy = wind_copy.select_one(".c-lpv-info-list__value--gust")
    if gust_copy:
        gust_copy.decompose()
    wind_speed = _first_num(wind_copy.get_text(strip=True))

    return wind_speed, wind_gust


def _parse_forecast(html: str, area_key: str, area_name: str) -> dict[str, Any]:
    """Parsa en Forecast-sida till poster för topp och dal.  Körs i executorn."""
    soup = make_soup(html)
    result: dict[str, Any] = {}

    # Varje .c-lpv-info-weather-summary har två __item: topp och dal.
    # Den första summeringen är "Just nu", resten är timprognoser.
    items = soup.select(
        ".c-lpv-info-weather-summary .c-lpv-info-weather-summary__item"
    )[:2]

    for position, it in zip(("topp", "dal"), items):
        temp_el = it.select_one(".c-lpv-info-weather__text")

        # feels_like: <span> med klass __description intill temperaturen
        feels_el = it.select_one(".c-lpv-info-weather__description")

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
            result = await self._fetch_parsed(
                FORECAST_URL.format(area_key=area_key),
                _parse_forecast, area_key, area_name,
            )
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("Väder %s: nätverksfel – %s", area_key, exc)
            return {}
        if not result:
            _LOGGER.warning(
                "Väder %s: sidan hämtades men ingen väderdata hittades – "
                "SkiStar kan ha ändrat sidans struktur", area_key,
            )
        return result
