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
              div.lpv-list__item-queue-status
                  --green  → ingen kö, --yellow → kort kö, --red → lång kö

Totaler hämtas primärt från div.c-lpv-overview__complementary-item på
basurlen (utan ?tab): heading-text "95 / 105" → open=95, total=105.
Individuell räkning används som fallback.

Returstruktur:
    {
        "lifts":        [{"name": str, "number": str, "area_key": str,
                          "status": "open"|"closed", "lift_type": str,
                          "hours": str|None, "queue_status": str|None}],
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

        # Hämta totaler från översiktssidan (utan ?tab) och per-area parallellt
        tasks = {
            area_key: self._fetch_area(base_url, info.get("tab_id"), area_key)
            for area_key, info in weather_areas.items()
        }
        overview_coro = self._fetch_overview_totals(base_url, "lifts")
        all_results = await asyncio.gather(
            overview_coro, *tasks.values(), return_exceptions=True
        )

        overview_open, overview_total = None, None
        if not isinstance(all_results[0], Exception):
            overview_open, overview_total = all_results[0]

        all_lifts: list[dict[str, Any]] = []
        for lifts in all_results[1:]:
            if isinstance(lifts, Exception):
                _LOGGER.warning("LiftScraper: fel vid hämtning – %s", lifts)
            else:
                all_lifts.extend(lifts)

        open_count   = sum(1 for l in all_lifts if l["status"] == "open")
        closed_count = sum(1 for l in all_lifts if l["status"] == "closed")

        # Använd HTML-räknarna som primär källa om de är tillgängliga
        final_open  = overview_open  if overview_open  is not None else open_count
        final_total = overview_total if overview_total is not None else len(all_lifts)
        final_closed = final_total - final_open

        _LOGGER.debug(
            "LiftScraper %s: %d liftar (%d öppna, %d stängda) [overview: %s/%s]",
            self._resort["slug"], len(all_lifts), open_count, closed_count,
            overview_open, overview_total,
        )
        return {
            "lifts":        all_lifts,
            "lifts_open":   final_open,
            "lifts_closed": final_closed,
            "lifts_total":  final_total,
        }

    async def _fetch_overview_totals(
        self, base_url: str, kind: str
    ) -> tuple[int | None, int | None]:
        """Hämta öppen/total-räknare från div.c-lpv-overview__complementary.

        Returnerar (open, total) eller (None, None) vid fel.
        kind = "lifts" → index 0; "slopes" → index 1.
        """
        index = 0 if kind == "lifts" else 1
        try:
            soup = await self._fetch_html(base_url)
            items = soup.select(".c-lpv-overview__complementary-item")
            if index >= len(items):
                return None, None
            text = items[index].get_text(strip=True)
            # Förväntat format: "95 / 105" eller "95/105"
            parts = [p.strip() for p in text.split("/")]
            if len(parts) >= 2:
                open_val  = self._int_or_none(parts[0])
                total_val = self._int_or_none(parts[1])
                return open_val, total_val
        except Exception as exc:
            _LOGGER.debug("LiftScraper overview: kunde inte hämta totaler – %s", exc)
        return None, None

    async def _fetch_area(self, base_url: str, tab_id: int | None, area_key: str) -> list[dict[str, Any]]:
        url = f"{base_url}?tab={tab_id}" if tab_id is not None else base_url
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("LiftScraper %s: %s", url, exc)
            return []

        lifts: list[dict[str, Any]] = []

        groups = soup.select(".lpv-list__group")
        _LOGGER.debug("LiftScraper %s: hittade %d grupper på %s", area_key, len(groups), url)

        # Iterera per grupp för att hämta lifttypen, som sitter på grupprubrikens SVG.
        for group in groups:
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

                # Köstatus: --green=ingen kö, --yellow=kort kö, --red=lång kö
                queue_el = item.select_one(".lpv-list__item-queue-status")
                queue_class = " ".join(queue_el.get("class", [])) if queue_el else ""
                if "--green" in queue_class:
                    queue_status: str | None = "none"
                elif "--yellow" in queue_class:
                    queue_status = "short"
                elif "--red" in queue_class:
                    queue_status = "long"
                else:
                    queue_status = None

                lifts.append({
                    "name":         f"{area_key}_{number}_{name}".strip("_"),
                    "display_name": name or number,
                    "number":       number,
                    "area_key":     area_key,
                    "status":       "open" if is_open else ("closed" if is_closed else "unknown"),
                    "lift_type":    lift_type,
                    "hours":        hours,
                    "queue_status": queue_status,
                })

        _LOGGER.debug("LiftScraper %s: returnerar %d liftar", area_key, len(lifts))
        return lifts
