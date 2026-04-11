"""Lift-statusscraper – bekräftade CSS-selektorer (2026-04-11).

Sidan hämtas från `vader-och-backar/?tab={tab_id}` med vanlig GET.
Datan är server-renderad.

HTML-struktur:
    div.lpvliftlistblock
      li.lpv-list__item
        .lpv-list__lift-icon-text          → liftnamn/-nummer
        [data-icon]                        → lifttyp
        .lpv-list__item-status             → status-div
          .lpv-list__item-status--is-open  → CSS-klass om öppen

Returstruktur:
    {
        "lifts":        [{"name": str, "status": "open"|"closed",
                          "lift_type": str, "hours": str}],
        "lifts_open":   int,
        "lifts_closed": int,
        "lifts_total":  int,
    }
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_OPEN_CLASS = "lpv-list__item-status--is-open"


class LiftScraper(BaseScraper):
    """Hämtar liftstatus per delområde och aggregerar resultaten."""

    async def fetch(self) -> dict[str, Any]:
        base_url  = self._resort.get("lifts_url", "")
        if not base_url:
            _LOGGER.debug("LiftScraper: lifts_url saknas för '%s'", self._resort.get("slug"))
            return {}

        weather_areas = self._resort.get("weather_areas", {})
        if not weather_areas:
            return {}

        # Hämta en URL per delområde parallellt
        tasks = {
            area_key: self._fetch_area(base_url, info.get("tab_id"), area_key)
            for area_key, info in weather_areas.items()
        }
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)

        all_lifts: list[dict[str, Any]] = []

        for lifts in results:
            if isinstance(lifts, Exception):
                _LOGGER.warning("LiftScraper: fel vid hämtning – %s", lifts)
                continue
            # Ingen deduplicering – samma liftnamn (t.ex. L1) förekommer i
            # olika delområden och är separata liftar. area_key särskiljer dem.
            all_lifts.extend(lifts)

        open_count   = sum(1 for l in all_lifts if l["status"] == "open")
        closed_count = sum(1 for l in all_lifts if l["status"] == "closed")

        _LOGGER.debug(
            "LiftScraper %s: %d liftar (%d öppna)",
            self._resort["slug"], len(all_lifts), open_count,
        )
        return {
            "lifts":        all_lifts,
            "lifts_open":   open_count,
            "lifts_closed": closed_count,
            "lifts_total":  len(all_lifts),
        }

    async def _fetch_area(self, base_url: str, tab_id: int | None, area_key: str) -> list[dict[str, Any]]:
        url = f"{base_url}?tab={tab_id}" if tab_id is not None else base_url
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("LiftScraper %s: %s", url, exc)
            return []

        lifts = []
        for item in soup.select(".lpvliftlistblock .lpv-list__item"):
            name_el   = item.select_one(".lpv-list__lift-icon-text")
            status_el = item.select_one(".lpv-list__item-status")
            icon_el   = item.select_one("[data-icon]")

            name = self._text(name_el)
            if not name:
                continue

            is_open = (
                _OPEN_CLASS in status_el.get("class", [])
                if status_el else False
            )

            # Strippa "Öppen"-prefixet – bara tidsintervallet är intressant
            hours_raw = self._text(status_el) or ""
            hours = hours_raw.replace("Öppen", "").strip() if is_open else None

            lift_type = icon_el.get("data-icon", "unknown") if icon_el else "unknown"

            lifts.append({
                "name":      f"{area_key}_{name}",   # unik nyckel (area + nummer)
                "display_name": name,                  # visningsnamn, t.ex. "L1"
                "area_key":  area_key,
                "status":    "open" if is_open else "closed",
                "lift_type": lift_type,
                "hours":     hours,
            })

        return lifts
