"""Snödjupsscraper – selektorer bekräftade mot skistar.com 2026-12-11.

Endpoint: GET /Lpv/SnowGraph?lang=sv&area={area_key}
Server-renderad HTML. Sidan returnerar ALLA delområden i ett enda svar —
hämta därför EN gång (med första area_key) och parsa alla boxar.

HTML-struktur:
    .c-lpv-info-box__grid-wrapper-item        ← en box per delområde
      .c-lpv-info-box__heading span           → delområdesnamn (t.ex. "Åre By")
      .c-lpv-info-snow__value-number          → aktuellt snödjup (cm)
      .c-lpv-info-latest-snow
        .c-lpv-info-list__value[0]            → snö senaste 24h (cm)
        .c-lpv-info-list__value[1]            → snö senaste 72h (cm)

Matchning rubrik→area_key görs case-insensitivt mot weather_areas[key]["snow_name"]
(faller tillbaka på "name" om "snow_name" saknas).

Returstruktur:
    {
        "areby": {
            "area_name":   "Åre by",
            "depth_cm":    54,
            "last_24h_cm": 0,
            "last_72h_cm": 2,
        },
        …
    }
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ..const import SNOW_GRAPH_URL
from .base import BaseScraper, make_soup, text_of

_LOGGER = logging.getLogger(__name__)

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _int_from_text(text: str | None) -> int | None:
    if not text:
        return None
    m = _NUM_RE.search(text)
    return int(float(m.group())) if m else None


def _parse_snow(html: str, weather_areas: dict[str, Any]) -> dict[str, Any]:
    """Parsa SnowGraph-sidan till en dict per delområde.  Körs i executorn."""
    soup = make_soup(html)

    # Bygg case-insensitiv rubrik → area_key-mapping
    # snow_name matchar exakt rubriktexten i SnowGraph-svaret; faller tillbaka på name
    name_to_key: dict[str, str] = {
        info.get("snow_name", info["name"]).lower(): key
        for key, info in weather_areas.items()
    }

    result: dict[str, Any] = {}
    for box in soup.select(".c-lpv-info-box__grid-wrapper-item"):
        heading_el = box.select_one(".c-lpv-info-box__heading span")
        if not heading_el:
            continue
        heading_text = heading_el.get_text(strip=True)
        area_key = name_to_key.get(heading_text.lower())
        if not area_key:
            _LOGGER.debug(
                "SnowScraper: okänd rubrik '%s' – ingen matchning i weather_areas",
                heading_text,
            )
            continue

        depth_el   = box.select_one(".c-lpv-info-snow__value-number")
        snow_items = box.select(".c-lpv-info-latest-snow .c-lpv-info-list__value")
        depth    = _int_from_text(text_of(depth_el))
        last_24h = _int_from_text(text_of(snow_items[0])) if snow_items else None
        last_72h = _int_from_text(text_of(snow_items[1])) if len(snow_items) > 1 else None

        result[area_key] = {
            "area_name":   weather_areas[area_key]["name"],
            "depth_cm":    depth,
            "last_24h_cm": last_24h,
            "last_72h_cm": last_72h,
        }

    return result


class SnowScraper(BaseScraper):
    """Hämtar snödjup för alla delområden i ett resort (ett HTTP-anrop)."""

    async def fetch(self) -> dict[str, Any]:
        weather_areas = self._resort.get("weather_areas", {})
        if not weather_areas:
            return {}

        # Alla delområden returneras i samma svar — hämta med första area_key
        first_key = next(iter(weather_areas))
        url = SNOW_GRAPH_URL.format(area_key=first_key)
        try:
            result = await self._fetch_parsed(url, _parse_snow, weather_areas)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("SnowScraper %s: %s", first_key, exc)
            return {}

        if not result:
            _LOGGER.warning(
                "SnowScraper %s: sidan hämtades men inget snödjup hittades – "
                "SkiStar kan ha ändrat sidans struktur", self._resort.get("slug"),
            )
        _LOGGER.debug(
            "SnowScraper %s: %d/%d delområden matchade",
            self._resort.get("slug"), len(result), len(weather_areas),
        )
        return result
