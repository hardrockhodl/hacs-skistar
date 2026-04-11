"""Snödjupsscraper – bekräftade selektorer (2026-04-11).

Endpoint: GET /Lpv/SnowGraph?lang=sv&area={area_key}
Server-renderad HTML, ingen JavaScript-rendering krävs.

HTML-selektorer:
    .lpv-info-snow__value-number              → aktuellt snödjup (cm)
    .lpv-info-latest-snow .lpv-info-list__value[0] → snö senaste 24h (cm)
    .lpv-info-latest-snow .lpv-info-list__value[1] → snö senaste 72h (cm)

area_key:
    Samma nyckel som för /Lpv/Forecast. Hemsedal använder "hemsedalskisenter".

Returstruktur:
    {
        "areby": {
            "area_name":    "Åre by",
            "depth_cm":     54,
            "last_24h_cm":  0,
            "last_72h_cm":  2,
        },
        …
    }
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from ..const import SNOW_GRAPH_URL
from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _int_from_text(text: str | None) -> int | None:
    if not text:
        return None
    m = _NUM_RE.search(text)
    return int(float(m.group())) if m else None


class SnowScraper(BaseScraper):
    """Hämtar snödjup för alla delområden i ett resort."""

    async def fetch(self) -> dict[str, Any]:
        weather_areas = self._resort.get("weather_areas", {})
        if not weather_areas:
            return {}

        tasks = {
            area_key: self._fetch_area(area_key, info["name"])
            for area_key, info in weather_areas.items()
        }
        raw_results = await asyncio.gather(*tasks.values(), return_exceptions=True)

        result: dict[str, Any] = {}
        for area_key, res in zip(tasks.keys(), raw_results):
            if isinstance(res, Exception):
                _LOGGER.warning("SnowScraper %s: %s", area_key, res)
            elif res:
                result[area_key] = res

        _LOGGER.debug("SnowScraper: %d delområdesposter", len(result))
        return result

    async def _fetch_area(self, area_key: str, area_name: str) -> dict[str, Any] | None:
        url = SNOW_GRAPH_URL.format(area_key=area_key)
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("SnowScraper %s: nätverksfel – %s", area_key, exc)
            return None

        depth_el = soup.select_one(".lpv-info-snow__value-number")
        depth    = _int_from_text(self._text(depth_el))

        snow_items = soup.select(".lpv-info-latest-snow .lpv-info-list__value")
        last_24h = _int_from_text(self._text(snow_items[0])) if len(snow_items) > 0 else None
        last_72h = _int_from_text(self._text(snow_items[1])) if len(snow_items) > 1 else None

        if depth is None and last_24h is None:
            _LOGGER.debug("SnowScraper %s: inga snödata hittades", area_key)
            return None

        return {
            "area_name":   area_name,
            "depth_cm":    depth,
            "last_24h_cm": last_24h,
            "last_72h_cm": last_72h,
        }
