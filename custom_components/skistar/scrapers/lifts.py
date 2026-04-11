"""Lift-statusscraper – bekräftade CSS-selektorer från HTML-källan (2026-04-11).

Sidan hämtas från `vader-och-backar/` (basadressen, utan ?tab=).
?tab= är ett JS-tab-system på klientsidan — servern returnerar alltid
samma HTML oavsett tab-parameter. Liftlistan finns bara på basadressen.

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
                  --green  → ingen kö, --orange → lite kö,
                  --yellow → kort kö, --red → lång kö

Totaler hämtas från .lpv-list__header:
    "41 av 44 liftar öppna för säsongen" → open=41, total=44
Individuell räkning används som fallback.

Returstruktur:
    {
        "lifts":        [{"name": str, "display_name": str, "number": str,
                          "status": "open"|"closed"|"unknown",
                          "lift_type": str, "hours": str|None,
                          "queue_status": str|None}],
        "lifts_open":   int,
        "lifts_closed": int,
        "lifts_total":  int,
    }
"""
from __future__ import annotations

import logging
import re
from typing import Any

from bs4 import BeautifulSoup

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_OPEN_CLASS   = "lpv-list__item-status--is-open"
_CLOSED_CLASS = "lpv-list__item-status--is-closed"
_OVERVIEW_RE  = re.compile(r"(\d+)\s+av\s+(\d+)")


class LiftScraper(BaseScraper):
    """Hämtar liftstatus för hela orten i ett HTTP-anrop."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url:
            _LOGGER.debug("LiftScraper: lifts_url saknas för '%s'", self._resort.get("slug"))
            return {}

        if not self._resort.get("weather_areas"):
            return {}

        try:
            soup = await self._fetch_html(base_url)
        except Exception as exc:
            _LOGGER.warning("LiftScraper %s: %s", base_url, exc)
            return {}

        overview_open, overview_total = self._parse_overview_totals(soup, "lifts")
        all_lifts = self._parse_lifts(soup)

        open_count   = sum(1 for l in all_lifts if l["status"] == "open")
        closed_count = sum(1 for l in all_lifts if l["status"] == "closed")

        final_open   = overview_open  if overview_open  is not None else open_count
        final_total  = overview_total if overview_total is not None else len(all_lifts)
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

    # ------------------------------------------------------------------
    # Parsers (synkrona – tar emot redan hämtad soup)
    # ------------------------------------------------------------------

    def _parse_overview_totals(
        self, soup: BeautifulSoup, kind: str
    ) -> tuple[int | None, int | None]:
        """Parsa öppen/total ur .lpv-list__header.

        Format: "41 av 44 liftar öppna för säsongen"
        kind = "lifts" → keyword "liftar"; "slopes" → "pister"
        """
        keyword = "liftar" if kind == "lifts" else "pister"
        for header in soup.select(".lpv-list__header"):
            text = header.get_text(strip=True)
            if keyword in text:
                m = _OVERVIEW_RE.search(text)
                if m:
                    return int(m.group(1)), int(m.group(2))
        return None, None

    def _parse_lifts(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        """Parsa alla liftar ur redan hämtad soup."""
        lifts: list[dict[str, Any]] = []

        groups = soup.select(".lpv-list__group")
        _LOGGER.debug(
            "LiftScraper %s: hittade %d grupper",
            self._resort.get("slug"), len(groups),
        )

        for group in groups:
            type_icon = group.select_one(".lpv-list__group-toggle-type-icon[data-icon]")
            lift_type = type_icon.get("data-icon", "unknown") if type_icon else "unknown"

            for item in group.select("li.lpv-list__item"):
                if not item.select_one(".lpv-list__lift-icon"):
                    continue

                name_el   = item.select_one(".lpv-list__item-name")
                number_el = item.select_one(".lpv-list__lift-icon-text")
                status_el = item.select_one(".lpv-list__item-status")

                name   = self._text(name_el) or ""
                number = self._text(number_el) or ""
                if not name and not number:
                    continue

                classes   = status_el.get("class", []) if status_el else []
                is_open   = _OPEN_CLASS in classes
                is_closed = _CLOSED_CLASS in classes

                hours: str | None = None
                if is_open and status_el:
                    spans = status_el.select("span")
                    if len(spans) >= 2:
                        hours = self._text(spans[1])

                queue_el    = item.select_one(".lpv-list__item-queue-status")
                queue_class = " ".join(queue_el.get("class", [])) if queue_el else ""
                if "--green" in queue_class:
                    queue_status: str | None = "none"
                elif "--orange" in queue_class:
                    queue_status = "light"
                elif "--yellow" in queue_class:
                    queue_status = "short"
                elif "--red" in queue_class:
                    queue_status = "long"
                else:
                    queue_status = None

                lifts.append({
                    "name":         f"{number}_{name}".strip("_"),
                    "display_name": name or number,
                    "number":       number,
                    "status":       "open" if is_open else ("closed" if is_closed else "unknown"),
                    "lift_type":    lift_type,
                    "hours":        hours,
                    "queue_status": queue_status,
                })

        _LOGGER.debug(
            "LiftScraper %s: returnerar %d liftar",
            self._resort.get("slug"), len(lifts),
        )
        return lifts
