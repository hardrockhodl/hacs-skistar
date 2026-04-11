"""Nedfarts-/pistescraper – bekräftade CSS-selektorer (2026-04-11).

Samma URL som LiftScraper (`vader-och-backar/?tab={tab_id}`), server-renderad.

HTML-struktur:
    div.lpvslopelistblock
      li.lpv-list__item
        .lpv-list__item-text [aria-hidden='true']  → nedfartnamn
        .lpv-list__slope-icon-text                 → nummer
        .lpv-list__item-status                     → status-div
          .lpv-list__item-status--is-open          → CSS-klass om öppen
        .lpv-list__slope-icon                      → svårighetsgradsklass

Svårighetsgradsklasser (suffix på .lpv-list__slope-icon):
    --green-park | --blue-park | --green | --blue | --red | --black

Returstruktur:
    {
        "slopes":        [{"name": str, "number": str, "status": "open"|"closed",
                           "difficulty": str}],
        "slopes_open":   int,
        "slopes_closed": int,
        "slopes_total":  int,
    }
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_OPEN_CLASS = "lpv-list__item-status--is-open"

_DIFFICULTY_SUFFIXES = [
    "--green-park", "--blue-park", "--green", "--blue", "--red", "--black",
]


def _difficulty(icon_el) -> str:
    if not icon_el:
        return "unknown"
    classes = " ".join(icon_el.get("class", []))
    for suffix in _DIFFICULTY_SUFFIXES:
        if suffix in classes:
            return suffix.lstrip("-")
    return "unknown"


class SlopesScraper(BaseScraper):
    """Hämtar pistestatus per delområde och aggregerar resultaten."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url:
            _LOGGER.debug("SlopesScraper: lifts_url saknas för '%s'", self._resort.get("slug"))
            return {}

        weather_areas = self._resort.get("weather_areas", {})
        if not weather_areas:
            return {}

        tasks = {
            area_key: self._fetch_area(base_url, info.get("tab_id"), area_key)
            for area_key, info in weather_areas.items()
        }
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)

        all_slopes: list[dict[str, Any]] = []
        seen: set[str] = set()

        for slopes in results:
            if isinstance(slopes, Exception):
                _LOGGER.warning("SlopesScraper: fel vid hämtning – %s", slopes)
                continue
            for slope in slopes:
                # Unik nyckel per område – samma nummer förekommer i flera delområden
                key = f"{slope['area_key']}_{slope['number']}_{slope['name']}"
                if key not in seen:
                    seen.add(key)
                    all_slopes.append(slope)

        open_count   = sum(1 for s in all_slopes if s["status"] == "open")
        closed_count = sum(1 for s in all_slopes if s["status"] == "closed")

        _LOGGER.debug(
            "SlopesScraper %s: %d nedfarter (%d öppna)",
            self._resort["slug"], len(all_slopes), open_count,
        )
        return {
            "slopes":        all_slopes,
            "slopes_open":   open_count,
            "slopes_closed": closed_count,
            "slopes_total":  len(all_slopes),
        }

    async def _fetch_area(self, base_url: str, tab_id: int | None, area_key: str) -> list[dict[str, Any]]:
        url = f"{base_url}?tab={tab_id}" if tab_id is not None else base_url
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("SlopesScraper %s: %s", url, exc)
            return []

        slopes = []
        for item in soup.select(".lpvslopelistblock .lpv-list__item"):
            name_el   = item.select_one(".lpv-list__item-text [aria-hidden='true']")
            number_el = item.select_one(".lpv-list__slope-icon-text")
            status_el = item.select_one(".lpv-list__item-status")
            icon_el   = item.select_one(".lpv-list__slope-icon")

            name   = self._text(name_el) or ""
            number = self._text(number_el) or ""

            if not name and not number:
                continue

            is_open = (
                _OPEN_CLASS in status_el.get("class", [])
                if status_el else False
            )

            slopes.append({
                "name":       name or number,
                "number":     number,
                "area_key":   area_key,
                "status":     "open" if is_open else "closed",
                "difficulty": _difficulty(icon_el),
            })

        return slopes
