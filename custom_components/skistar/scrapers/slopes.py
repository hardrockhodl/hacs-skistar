"""Slope/piste scraper – mirrors LiftScraper's SimpleView-per-area strategy.

Fetches the base page to extract overview totals and area tab URLs,
then fetches each area's /SimpleView/ endpoint in parallel.

Hemsedal exception: no button[data-url] found → slope list is present
directly in the main page HTML, parsed without area context.

Deviation groups (lpv-list__group-toggle--deviation) are skipped —
those slopes also appear in the regular difficulty groups.

HTML structure in /SimpleView/ (confirmed):
    .lpvslopelistblock
      div.lpv-list__group
        button.lpv-list__group-toggle  (not a deviation toggle)
        ul.lpv-list__items
          li.lpv-list__item
            div.lpv-list__slope-icon.ssg-lpv__slope-icon--{difficulty}
              div.lpv-list__slope-icon-text     → number, e.g. "8"
            div.lpv-list__item-text
              div.lpv-list__item-name           → name, e.g. "Frida"
              div.lpv-list__item-status
                .lpv-list__item-status--is-open / --is-closed
              div.lpv-list__item-status--is-info
                span                            → closed_reason, e.g. "Snöbrist"

Difficulty classes on the slope icon div:
    ssg-lpv__slope-icon--green       Very easy
    ssg-lpv__slope-icon--blue        Easy
    ssg-lpv__slope-icon--red         Intermediate
    ssg-lpv__slope-icon--black       Difficult
    ssg-lpv__slope-icon--green-park  Park (green)
    ssg-lpv__slope-icon--blue-park   Park (blue)

Return structure:
    {
        "slopes": [
            {
                "name":          str,   # stable key: area_slug_number_name_slug
                "display_name":  str,
                "number":        str,
                "area":          str,
                "status":        "open"|"closed"|"unknown",
                "difficulty":    str,
                "closed_reason": str|None,
            }
        ],
        "slopes_open":   int,
        "slopes_closed": int,
        "slopes_total":  int,
    }
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_OPEN_CLASS   = "lpv-list__item-status--is-open"
_CLOSED_CLASS = "lpv-list__item-status--is-closed"
_OVERVIEW_RE  = re.compile(r"(\d+)\s+av\s+(\d+)")
_BASE_URL     = "https://www.skistar.com"

_CHAR_MAP = str.maketrans("åäöÅÄÖ", "aaoAAO")

# Ordered most-specific to least-specific to avoid prefix collisions
_DIFFICULTY_CLASSES = [
    ("ssg-lpv__slope-icon--green-park", "green-park"),
    ("ssg-lpv__slope-icon--blue-park",  "blue-park"),
    ("ssg-lpv__slope-icon--black",      "black"),
    ("ssg-lpv__slope-icon--red",        "red"),
    ("ssg-lpv__slope-icon--blue",       "blue"),
    ("ssg-lpv__slope-icon--green",      "green"),
]

# Generic status labels that carry no useful closed_reason
_GENERIC_CLOSED = {"stängd", "closed", "stengt", ""}


def normalize_closed_reason(reason: str | None) -> str | None:
    """Return a cleaned closed_reason, or None if the value is empty or missing.

    Does not invent implied meanings — a missing reason is treated as unknown,
    not as a default operating-hours closure.
    """
    if reason is None:
        return None
    cleaned = reason.strip()
    return cleaned if cleaned else None


def _slugify(text: str) -> str:
    return (
        text.translate(_CHAR_MAP)
        .lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace("-", "_")
    )


def _difficulty_from_classes(classes: list[str]) -> str | None:
    joined = " ".join(classes)
    for css_class, label in _DIFFICULTY_CLASSES:
        if css_class in joined:
            return label
    return None


class SlopesScraper(BaseScraper):
    """Fetches slope status via /SimpleView/ endpoint per area."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url or not self._resort.get("weather_areas"):
            return {}

        try:
            main_soup = await self._fetch_html(base_url)
        except Exception as exc:
            _LOGGER.warning("SlopesScraper [%s] main page: %s", self._resort.get("slug"), exc)
            return {}

        overview_open, overview_total = self._parse_overview_totals(main_soup)

        area_buttons = main_soup.select("button[data-url]")
        _LOGGER.debug(
            "SlopesScraper [%s]: found %d button[data-url]",
            self._resort.get("slug"), len(area_buttons),
        )

        if not area_buttons:
            # Hemsedal: slope list is embedded in the main page
            resort_name = self._resort.get("name", "")
            all_slopes = self._parse_slopes(main_soup, area_name=resort_name)
            _LOGGER.debug(
                "SlopesScraper [%s]: no data-url → parsed main page directly → %d slopes",
                self._resort.get("slug"), len(all_slopes),
            )
        else:
            tasks = []
            for btn in area_buttons:
                data_url = btn.get("data-url", "")
                if not data_url:
                    continue
                area_name  = btn.get_text(strip=True)
                simple_url = urljoin(_BASE_URL, data_url)
                _LOGGER.debug("SlopesScraper tab data-url=%s", data_url)
                _LOGGER.debug("SlopesScraper full_url=%s", simple_url)
                tasks.append(self._fetch_area_slopes(simple_url, area_name))

            results = await asyncio.gather(*tasks, return_exceptions=True)

            all_slopes: list[dict[str, Any]] = []
            seen: set[str] = set()
            for r in results:
                if isinstance(r, Exception):
                    _LOGGER.warning("SlopesScraper [%s] area: %s", self._resort.get("slug"), r)
                    continue
                for slope in r:
                    if slope["name"] not in seen:
                        seen.add(slope["name"])
                        all_slopes.append(slope)

        open_count   = sum(1 for s in all_slopes if s["status"] == "open")
        closed_count = sum(1 for s in all_slopes if s["status"] == "closed")

        final_open   = overview_open  if overview_open  is not None else open_count
        final_total  = overview_total if overview_total is not None else len(all_slopes)
        final_closed = final_total - final_open

        _LOGGER.debug(
            "SlopesScraper [%s]: %d slopes (%d open, %d closed) [overview: %s/%s]",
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
    # Helpers
    # ------------------------------------------------------------------

    async def _fetch_area_slopes(self, url: str, area_name: str) -> list[dict[str, Any]]:
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("SlopesScraper %s: %s", url, exc)
            return []
        slopes = self._parse_slopes(soup, area_name)
        _LOGGER.debug("SlopesScraper area '%s': %d slopes", area_name, len(slopes))
        return slopes

    def _parse_overview_totals(
        self, soup: BeautifulSoup
    ) -> tuple[int | None, int | None]:
        for header in soup.select(".lpv-list__header"):
            text = header.get_text(strip=True)
            if "pister" in text:
                m = _OVERVIEW_RE.search(text)
                if m:
                    return int(m.group(1)), int(m.group(2))
        return None, None

    def _parse_slopes(self, soup: BeautifulSoup, area_name: str) -> list[dict[str, Any]]:
        slopes: list[dict[str, Any]] = []
        area_slug = _slugify(area_name)

        for group in soup.select(".lpvslopelistblock .lpv-list__group"):
            # Skip deviation groups — slopes appear in regular groups too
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

                classes   = status_el.get("class", []) if status_el else []
                is_open   = _OPEN_CLASS in classes
                is_closed = _CLOSED_CLASS in classes

                # Closed reason: prefer .lpv-list__item-status--is-info span,
                # fall back to status element text when it contains a real reason
                closed_reason: str | None = None
                if is_closed:
                    info_el = item.select_one(".lpv-list__item-status--is-info span")
                    if info_el:
                        candidate = self._text(info_el) or ""
                        if candidate.lower() not in _GENERIC_CLOSED:
                            closed_reason = normalize_closed_reason(candidate)
                    if closed_reason is None and status_el:
                        candidate = self._text(status_el) or ""
                        if candidate.lower() not in _GENERIC_CLOSED:
                            closed_reason = normalize_closed_reason(candidate)

                difficulty = _difficulty_from_classes(slope_icon.get("class", []))

                name_slug  = _slugify(name or number)
                stable_key = f"{area_slug}_{number}_{name_slug}".strip("_")

                slopes.append({
                    "name":          stable_key,
                    "display_name":  name or number,
                    "number":        number,
                    "area":          area_name,
                    "status":        "open" if is_open else ("closed" if is_closed else "unknown"),
                    "difficulty":    difficulty,
                    "closed_reason": closed_reason,
                })

        return slopes
