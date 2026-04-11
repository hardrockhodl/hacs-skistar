"""Lift-statusscraper – bekräftade CSS-selektorer från HTML-källan (2026-04-11).

Sidan hämtas från `vader-och-backar/?tab={tab_id}` med vanlig GET.
Datan är server-renderad.

HTML-struktur (bekräftad):
    div.lpv-list
      div.lpv-list__group                   ← en grupp per lifttyp
        button.lpv-list__group-toggle
          svg[data-icon="lift-chairlift"]   ← lifttyp på gruppenivå
        div.c-collapse__body
          ul.lpv-list__items
            li.lpv-list__item
              div.lpv-list__lift-icon       ← identifierar detta som en lift
                div.lpv-list__lift-icon-text  → liftnummer, t.ex. "L1"
              div.lpv-list__item-text
                div.lpv-list__item-name       → liftnamn, t.ex. "Söderåsen Express"
                div.lpv-list__item-status
                  .lpv-list__item-status--is-open   → öppen
                  .lpv-list__item-status--is-closed  → stängd
                  span (första) = "Öppen\xa0", span (andra) = "9:00 – 16:30"

Returstruktur:
    {
        "lifts":        [{"name": str, "number": str, "area_key": str,
                          "status": "open"|"closed", "lift_type": str, "hours": str|None}],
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

_OPEN_CLASS   = "lpv-list__item-status--is-open"
_CLOSED_CLASS = "lpv-list__item-status--is-closed"


class LiftScraper(BaseScraper):
    """Hämtar liftstatus per delområde och aggregerar resultaten."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url:
            _LOGGER.debug("LiftScraper: lifts_url saknas för '%s'", self._resort.get("slug"))
            return {}

        weather_areas = self._resort.get("weather_areas", {})
        if not weather_areas:
            return {}

        tasks = {
            area_key: self._fetch_area(base_url, info.get("tab_id"), area_key)
            for area_key, info in weather_areas.items()
        }
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)

        all_lifts: list[dict[str, Any]] = []
        for lifts in results:
            if isinstance(lifts, Exception):
                _LOGGER.warning("LiftScraper: fel vid hämtning – %s", lifts)
            else:
                all_lifts.extend(lifts)

        open_count   = sum(1 for l in all_lifts if l["status"] == "open")
        closed_count = sum(1 for l in all_lifts if l["status"] == "closed")

        _LOGGER.debug(
            "LiftScraper %s: %d liftar (%d öppna, %d stängda)",
            self._resort["slug"], len(all_lifts), open_count, closed_count,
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

        lifts: list[dict[str, Any]] = []

        # Iterera per grupp för att hämta lifttypen, som sitter på grupprubrikens SVG.
        for group in soup.select(".lpv-list__group"):
            type_icon = group.select_one(".lpv-list__group-toggle-type-icon[data-icon]")
            lift_type = type_icon.get("data-icon", "unknown") if type_icon else "unknown"

            for item in group.select("li.lpv-list__item"):
                # Identifiera att det är en lift (inte pist)
                if not item.select_one(".lpv-list__lift-icon"):
                    continue

                name_el   = item.select_one(".lpv-list__item-name")
                number_el = item.select_one(".lpv-list__lift-icon-text")
                status_el = item.select_one(".lpv-list__item-status")

                name   = self._text(name_el) or ""
                number = self._text(number_el) or ""
                if not name and not number:
                    continue

                classes  = status_el.get("class", []) if status_el else []
                is_open  = _OPEN_CLASS in classes
                is_closed = _CLOSED_CLASS in classes

                # Hämta tidsintervallet ur andra <span> inuti status-elementet
                hours: str | None = None
                if is_open and status_el:
                    spans = status_el.select("span")
                    if len(spans) >= 2:
                        hours = self._text(spans[1])

                lifts.append({
                    "name":      f"{area_key}_{number}_{name}".strip("_"),
                    "display_name": name or number,
                    "number":    number,
                    "area_key":  area_key,
                    "status":    "open" if is_open else ("closed" if is_closed else "unknown"),
                    "lift_type": lift_type,
                    "hours":     hours,
                })

        return lifts
