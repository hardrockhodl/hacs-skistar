"""Nedfarts-/pistescraper – bekräftade CSS-selektorer från HTML-källan (2026-04-11).

Samma URL som LiftScraper (`vader-och-backar/`, basadressen utan ?tab=).
?tab= är ett JS-tab-system på klientsidan — servern returnerar alltid
samma HTML oavsett tab-parameter.

HTML-struktur (bekräftad):
    .lpvslopelistblock
      div.lpv-list__group
        button.lpv-list__group-toggle
          span.ssg-lpv__slope-icon--green   ← svårighetsgrad på gruppenivå
        div.c-collapse__body
          ul.lpv-list__items
            li.lpv-list__item
              div.lpv-list__slope-icon.ssg-lpv__slope-icon.ssg-lpv__slope-icon--green
                div.lpv-list__slope-icon-text  → pistnummer, t.ex. "8"
              div.lpv-list__item-text
                div.lpv-list__item-name        → pistnamn, t.ex. "Frida"
                div.lpv-list__item-status
                  .lpv-list__item-status--is-open   → öppen (text: "Öppen")
                  .lpv-list__item-status--is-closed  → stängd

Avvikelsegrupper (lpv-list__group-toggle--deviation) hoppas över —
pisterna finns också i ordinarie grupper och räknas bara en gång.

Svårighetsgradsklasser på slope-icon-div:
    ssg-lpv__slope-icon--green       Mycket lätt
    ssg-lpv__slope-icon--blue        Lätt
    ssg-lpv__slope-icon--red         Medel
    ssg-lpv__slope-icon--black       Svår
    ssg-lpv__slope-icon--green-park  Parkbana (grön)
    ssg-lpv__slope-icon--blue-park   Parkbana (blå)

Totaler hämtas från .lpv-list__header:
    "61 av 62 pister öppna för säsongen" → open=61, total=62
Individuell räkning används som fallback.

Returstruktur:
    {
        "slopes":        [{"name": str, "number": str,
                           "status": "open"|"closed"|"unknown",
                           "difficulty": str}],
        "slopes_open":   int,
        "slopes_closed": int,
        "slopes_total":  int,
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

# Ordnat från mest specifik till minst specifik
_DIFFICULTY_CLASSES = [
    ("ssg-lpv__slope-icon--green-park", "green-park"),
    ("ssg-lpv__slope-icon--blue-park",  "blue-park"),
    ("ssg-lpv__slope-icon--black",      "black"),
    ("ssg-lpv__slope-icon--red",        "red"),
    ("ssg-lpv__slope-icon--blue",       "blue"),
    ("ssg-lpv__slope-icon--green",      "green"),
]


def _difficulty_from_classes(classes: list[str]) -> str:
    joined = " ".join(classes)
    for css_class, label in _DIFFICULTY_CLASSES:
        if css_class in joined:
            return label
    return "unknown"


class SlopesScraper(BaseScraper):
    """Hämtar pistestatus för hela orten i ett HTTP-anrop."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url:
            _LOGGER.debug("SlopesScraper: lifts_url saknas för '%s'", self._resort.get("slug"))
            return {}

        if not self._resort.get("weather_areas"):
            return {}

        try:
            soup = await self._fetch_html(base_url)
        except Exception as exc:
            _LOGGER.warning("SlopesScraper %s: %s", base_url, exc)
            return {}

        overview_open, overview_total = self._parse_overview_totals(soup)
        all_slopes = self._parse_slopes(soup)

        open_count   = sum(1 for s in all_slopes if s["status"] == "open")
        closed_count = sum(1 for s in all_slopes if s["status"] == "closed")

        final_open   = overview_open  if overview_open  is not None else open_count
        final_total  = overview_total if overview_total is not None else len(all_slopes)
        final_closed = final_total - final_open

        _LOGGER.debug(
            "SlopesScraper %s: %d pistor (%d öppna, %d stängda) [overview: %s/%s]",
            self._resort["slug"], len(all_slopes), open_count, closed_count,
            overview_open, overview_total,
        )
        return {
            "slopes":        all_slopes,
            "slopes_open":   final_open,
            "slopes_closed": final_closed,
            "slopes_total":  final_total,
        }

    # ------------------------------------------------------------------
    # Parsers (synkrona – tar emot redan hämtad soup)
    # ------------------------------------------------------------------

    def _parse_overview_totals(
        self, soup: BeautifulSoup
    ) -> tuple[int | None, int | None]:
        """Parsa öppen/total ur .lpv-list__header.

        Format: "61 av 62 pister öppna för säsongen"
        """
        for header in soup.select(".lpv-list__header"):
            text = header.get_text(strip=True)
            if "pister" in text:
                m = _OVERVIEW_RE.search(text)
                if m:
                    return int(m.group(1)), int(m.group(2))
        return None, None

    def _parse_slopes(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        """Parsa alla pister ur redan hämtad soup."""
        slopes: list[dict[str, Any]] = []
        seen: set[str] = set()

        for group in soup.select(".lpvslopelistblock .lpv-list__group"):
            # Hoppa över avvikelsegruppen (t.ex. Åre) – pisterna finns i ordinarie grupper
            if group.select_one(".lpv-list__group-toggle--deviation"):
                continue

            for item in group.select("li.lpv-list__item"):
                slope_icon = item.select_one(".lpv-list__slope-icon")
                if not slope_icon:
                    continue

                name_el   = item.select_one(".lpv-list__item-name")
                number_el = item.select_one(".lpv-list__slope-icon-text")
                status_el = item.select_one(".lpv-list__item-status")

                name   = self._text(name_el) or ""
                number = self._text(number_el) or ""
                if not name and not number:
                    continue

                dedup_key = f"{number}_{name}"
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)

                classes   = status_el.get("class", []) if status_el else []
                is_open   = _OPEN_CLASS in classes
                is_closed = _CLOSED_CLASS in classes

                difficulty = _difficulty_from_classes(slope_icon.get("class", []))

                slopes.append({
                    "name":       name or number,
                    "number":     number,
                    "status":     "open" if is_open else ("closed" if is_closed else "unknown"),
                    "difficulty": difficulty,
                })

        return slopes
