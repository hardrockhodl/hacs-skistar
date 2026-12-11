"""Combined lift + slope scraper.

Lift and slope lists live on the same pages, so each page is downloaded once
and handed to both parsers (:mod:`.lifts` and :mod:`.slopes`).

Strategy:
  1. Fetch the main page (lifts_url) and extract every area URL from
     button[data-url].
  2. Fetch each area page in parallel and parse lifts, slopes and the
     overview rows (.c-lpv-list__header, "9 av 16 liftar …") from it.

Hemsedal exception: no button[data-url] → the lists are embedded directly in
the main page, which is parsed without extra requests.

Totals are the sum of the overview rows of all pages.  If any page lacks its
overview row (or could not be fetched) the parsed items are counted instead.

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
_NO_TOTALS: _Totals = (None, None)


# ---------------------------------------------------------------------------
# Parsers (run in the executor)
# ---------------------------------------------------------------------------

def _parse_lists(soup: Any, area_name: str) -> dict[str, Any]:
    """Parse the lift and slope lists (and their overview rows) of one page."""
    return {
        KEY_LIFTS:      parse_lifts(soup, area_name),
        KEY_SLOPES:     parse_slopes(soup, area_name),
        "lift_totals":  parse_overview_totals(soup, "liftar"),
        "slope_totals": parse_overview_totals(soup, "pister"),
    }


def _parse_main(html: str, resort_name: str) -> dict[str, Any]:
    """Parse the main page: area URLs, or (Hemsedal) the embedded lists."""
    soup = make_soup(html)

    areas: dict[str, str] = {}  # url → area name, first occurrence wins
    for btn in soup.select("button[data-url]"):
        data_url = btn.get("data-url", "")
        if data_url:
            areas.setdefault(urljoin(_BASE_URL, data_url), btn.get_text(strip=True))

    return {
        "areas": list(areas.items()),
        "page":  None if areas else _parse_lists(soup, resort_name),
    }


def _parse_area(html: str, area_name: str) -> dict[str, Any]:
    """Parse one area page."""
    return _parse_lists(make_soup(html), area_name)


def _dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in items:
        if item["name"] not in seen:
            seen.add(item["name"])
            unique.append(item)
    return unique


def _sum_totals(totals: list[_Totals]) -> _Totals:
    """Add up per-page overview rows; unknown if any page lacks one."""
    if not totals or any(opened is None or total is None for opened, total in totals):
        return _NO_TOTALS
    return sum(t[0] for t in totals), sum(t[1] for t in totals)  # type: ignore[misc]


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

        # One entry per page; None marks an area page that could not be fetched.
        pages: list[dict[str, Any] | None]
        if main["areas"]:
            pages = await asyncio.gather(
                *(self._fetch_area(url, name) for url, name in main["areas"])
            )
        else:
            pages = [main["page"]]

        parsed = [page for page in pages if page is not None]
        complete = len(parsed) == len(pages)

        result: dict[str, Any] = {}
        for kind, totals_key in ((KEY_LIFTS, "lift_totals"), (KEY_SLOPES, "slope_totals")):
            items = _dedupe([item for page in parsed for item in page[kind]])
            totals = (
                _sum_totals([page[totals_key] for page in parsed])
                if complete else _NO_TOTALS
            )
            result[kind] = _summarize(kind, items, totals)

        if not result[KEY_LIFTS] and not result[KEY_SLOPES]:
            _LOGGER.warning(
                "LiftsSlopesScraper [%s]: sidorna hämtades men inga liftar eller "
                "nedfarter hittades – SkiStar kan ha ändrat sidans struktur", slug,
            )
        _LOGGER.debug(
            "LiftsSlopesScraper [%s]: %d sidor, %d liftar, %d nedfarter",
            slug, len(parsed),
            len(result[KEY_LIFTS].get(KEY_LIFTS, [])),
            len(result[KEY_SLOPES].get(KEY_SLOPES, [])),
        )
        return result

    async def _fetch_area(self, url: str, area_name: str) -> dict[str, Any] | None:
        try:
            return await self._fetch_parsed(url, _parse_area, area_name)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("LiftsSlopesScraper %s: %s", url, exc)
            return None
