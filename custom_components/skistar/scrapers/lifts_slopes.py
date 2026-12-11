"""Combined lift + slope scraper.

Lift and slope lists live on the same pages, so each page is downloaded once
and handed to both parsers (:mod:`.lifts` and :mod:`.slopes`).

Strategy:
  1. Fetch the main page (lifts_url) and extract
       a. overview totals from .lpv-list__header ("41 av 44 liftar …")
       b. every area URL from button[data-url]
  2. Fetch each area page in parallel and parse lifts + slopes from it.

Hemsedal exception: no button[data-url] → the lists are embedded directly in
the main page, which is parsed without extra requests.

Return structure:
    {
        "lifts":  {"lifts":  [...], "lifts_open":  int, "lifts_closed":  int, "lifts_total":  int},
        "slopes": {"slopes": [...], "slopes_open": int, "slopes_closed": int, "slopes_total": int},
    }
Either value is an empty dict when nothing could be read for it.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urljoin

from ..const import KEY_LIFTS, KEY_SLOPES
from .base import BaseScraper, make_soup, parse_overview_totals
from .lifts import parse_lifts
from .slopes import parse_slopes

_LOGGER = logging.getLogger(__name__)

_BASE_URL = "https://www.skistar.com"

_Totals = tuple[int | None, int | None]


# ---------------------------------------------------------------------------
# Parsers (run in the executor)
# ---------------------------------------------------------------------------

def _parse_main(html: str, resort_name: str) -> dict[str, Any]:
    """Parse the main page: totals, area URLs and (Hemsedal) embedded lists."""
    soup = make_soup(html)

    areas: dict[str, str] = {}  # url → area name, first occurrence wins
    for btn in soup.select("button[data-url]"):
        data_url = btn.get("data-url", "")
        if data_url:
            areas.setdefault(urljoin(_BASE_URL, data_url), btn.get_text(strip=True))

    parsed: dict[str, Any] = {
        "lift_totals":  parse_overview_totals(soup, "liftar"),
        "slope_totals": parse_overview_totals(soup, "pister"),
        "areas":        list(areas.items()),
        "lifts":        [],
        "slopes":       [],
    }
    if not areas:
        parsed["lifts"]  = parse_lifts(soup, resort_name)
        parsed["slopes"] = parse_slopes(soup, resort_name)
    return parsed


def _parse_area(
    html: str, area_name: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse one area page into (lifts, slopes)."""
    soup = make_soup(html)
    return parse_lifts(soup, area_name), parse_slopes(soup, area_name)


def _dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in items:
        if item["name"] not in seen:
            seen.add(item["name"])
            unique.append(item)
    return unique


def _summarize(kind: str, items: list[dict[str, Any]], totals: _Totals) -> dict[str, Any]:
    """Build the per-kind result dict; overview totals win over our own count."""
    overview_open, overview_total = totals
    if not items and overview_total is None:
        return {}

    open_count  = sum(1 for i in items if i["status"] == "open")
    final_open  = overview_open  if overview_open  is not None else open_count
    final_total = overview_total if overview_total is not None else len(items)
    return {
        kind:             items,
        f"{kind}_open":   final_open,
        f"{kind}_closed": final_total - final_open,
        f"{kind}_total":  final_total,
    }


# ---------------------------------------------------------------------------
# Scraper
# ---------------------------------------------------------------------------

class LiftsSlopesScraper(BaseScraper):
    """Fetches lift and slope status with one request per page."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url or not self._resort.get("weather_areas"):
            return {}

        slug = self._resort.get("slug")
        try:
            main = await self._fetch_parsed(
                base_url, _parse_main, self._resort.get("name", "")
            )
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("LiftsSlopesScraper [%s] huvudsida: %s", slug, exc)
            return {}

        lifts:  list[dict[str, Any]] = main["lifts"]
        slopes: list[dict[str, Any]] = main["slopes"]

        if main["areas"]:
            results = await asyncio.gather(
                *(self._fetch_area(url, name) for url, name in main["areas"])
            )
            for area_lifts, area_slopes in results:
                lifts.extend(area_lifts)
                slopes.extend(area_slopes)

        lifts, slopes = _dedupe(lifts), _dedupe(slopes)
        _LOGGER.debug(
            "LiftsSlopesScraper [%s]: %d delområden, %d liftar, %d nedfarter "
            "[overview: liftar %s, pister %s]",
            slug, len(main["areas"]), len(lifts), len(slopes),
            main["lift_totals"], main["slope_totals"],
        )
        return {
            KEY_LIFTS:  _summarize(KEY_LIFTS,  lifts,  main["lift_totals"]),
            KEY_SLOPES: _summarize(KEY_SLOPES, slopes, main["slope_totals"]),
        }

    async def _fetch_area(
        self, url: str, area_name: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        try:
            return await self._fetch_parsed(url, _parse_area, area_name)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("LiftsSlopesScraper %s: %s", url, exc)
            return [], []
