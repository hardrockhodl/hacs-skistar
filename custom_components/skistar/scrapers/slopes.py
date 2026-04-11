"""Nedfarts-/pistescraper – bekräftade CSS-selektorer från HTML-källan (2026-04-11).

Samma URL som LiftScraper (`vader-och-backar/?tab={tab_id}`), server-renderad.

HTML-struktur (bekräftad):
    div.lpv-list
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

Svårighetsgradsklasser på slope-icon-div:
    ssg-lpv__slope-icon--green       Mycket lätt
    ssg-lpv__slope-icon--blue        Lätt
    ssg-lpv__slope-icon--red         Medel
    ssg-lpv__slope-icon--black       Svår
    ssg-lpv__slope-icon--green-park  Parkbana (grön)
    ssg-lpv__slope-icon--blue-park   Parkbana (blå)

Returstruktur:
    {
        "slopes":        [{"name": str, "number": str, "area_key": str,
                           "status": "open"|"closed", "difficulty": str}],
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

_OPEN_CLASS   = "lpv-list__item-status--is-open"
_CLOSED_CLASS = "lpv-list__item-status--is-closed"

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
                key = f"{slope['area_key']}_{slope['number']}_{slope['name']}"
                if key not in seen:
                    seen.add(key)
                    all_slopes.append(slope)

        open_count   = sum(1 for s in all_slopes if s["status"] == "open")
        closed_count = sum(1 for s in all_slopes if s["status"] == "closed")

        _LOGGER.debug(
            "SlopesScraper %s: %d pistor (%d öppna, %d stängda)",
            self._resort["slug"], len(all_slopes), open_count, closed_count,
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

        slopes: list[dict[str, Any]] = []

        for item in soup.select("li.lpv-list__item"):
            # Identifiera att det är en pist (inte lift)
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

            classes   = status_el.get("class", []) if status_el else []
            is_open   = _OPEN_CLASS in classes
            is_closed = _CLOSED_CLASS in classes

            difficulty = _difficulty_from_classes(slope_icon.get("class", []))

            slopes.append({
                "name":       name or number,
                "number":     number,
                "area_key":   area_key,
                "status":     "open" if is_open else ("closed" if is_closed else "unknown"),
                "difficulty": difficulty,
            })

        return slopes
