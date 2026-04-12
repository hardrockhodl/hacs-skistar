"""Lift-statusscraper – hämtar /SimpleView/-endpoint per delområde (2026-04-11).

Liftdata laddas dynamiskt via AsyncContentLoader på klientsidan.
Servern exponerar per-delområde-endpoints som returnerar server-renderad HTML:

    https://www.skistar.com{data-url}SimpleView/

Strategin:
  1. Hämta huvudsidan (lifts_url) för att extrahera:
       a. Overview-totaler från .lpv-list__header
       b. Alla delområdes-URL:er från button[data-url]-element
  2. Hämta /SimpleView/ per delområde parallellt
  3. Parsa liftar ur varje SimpleView-svar

Hemsedal-undantag: inga button[data-url] → liftlistan finns direkt i
huvudsidans HTML → parsas i steg 1 utan extra requests.

HTML-struktur i /SimpleView/ (bekräftad):
    div.lpv-list
      div.lpv-list__group
        button.lpv-list__group-toggle
          svg.lpv-list__group-toggle-type-icon[data-icon]  ← lifttyp
        ul.lpv-list__items
          li.lpv-list__item
            div.lpv-list__lift-icon
              div.lpv-list__lift-icon-text     → nummer, t.ex. "L1"
            div.lpv-list__item-text
              div.lpv-list__item-name          → namn, t.ex. "Expresslift"
              div.lpv-list__item-status
                .lpv-list__item-status--is-open / --is-closed
                span[0] = "Öppen\xa0"  span[1] = "9:00 – 16:30"
            div.lpv-list__item-queue-status
                --green → none, --orange → light, --yellow → short, --red → long

Returstruktur:
    {
        "lifts": [
            {
                "name":         str,   # stabil nyckel: area_slug_number_name_slug
                "display_name": str,   # liftens eget namn
                "number":       str,
                "area":         str,   # delområdesnamn, t.ex. "Lindvallen"
                "status":       "open"|"closed"|"unknown",
                "lift_type":    str,
                "hours":        str|None,
                "queue_status": str|None,
            }
        ],
        "lifts_open":   int,
        "lifts_closed": int,
        "lifts_total":  int,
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
_OVERVIEW_RE = re.compile(r"(\d+)\s+av\s+(\d+)")
_BASE_URL    = "https://www.skistar.com"

_CHAR_MAP = str.maketrans("åäöÅÄÖ", "aaoAAO")

# Mapping from raw data-icon values to normalized lift type strings.
# Unrecognized values are omitted (None) rather than published as "unknown".
_LIFT_TYPE_MAP: dict[str, str] = {
    "lift-chairlift":     "chairlift",
    "lift-gondola":       "gondola",
    "lift-cable-car":     "gondola",
    "lift-button-lift":   "buttonlift",
    "lift-t-bar":         "draglift",
    "lift-drag-lift":     "draglift",
    "lift-conveyor-belt": "conveyor",
    "lift-magic-carpet":  "conveyor",
}

# Queue modifier classes → normalized labels.
# "--green" (no queue) is intentionally omitted — it adds no useful information.
_QUEUE_MAP: dict[str, str] = {
    "--orange": "light",
    "--yellow": "short",
    "--red":    "long",
}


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
    """Convert text to a stable, URL-safe slug."""
    return (
        text.translate(_CHAR_MAP)
        .lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace("-", "_")
    )


class LiftScraper(BaseScraper):
    """Hämtar liftstatus via /SimpleView/-endpoint per delområde."""

    async def fetch(self) -> dict[str, Any]:
        base_url = self._resort.get("lifts_url", "")
        if not base_url or not self._resort.get("weather_areas"):
            return {}

        # Steg 1: Hämta huvudsidan
        try:
            main_soup = await self._fetch_html(base_url)
        except Exception as exc:
            _LOGGER.warning("LiftScraper [%s] huvudsida: %s", self._resort.get("slug"), exc)
            return {}

        overview_open, overview_total = self._parse_overview_totals(main_soup)

        # Steg 2: Identifiera delområdes-URL:er
        area_buttons = main_soup.select("button[data-url]")
        _LOGGER.debug(
            "LiftScraper [%s]: hittade %d button[data-url]",
            self._resort.get("slug"), len(area_buttons),
        )

        if not area_buttons:
            # Hemsedal-fall: liftlistan finns direkt i huvudsidans HTML
            resort_name = self._resort.get("name", "")
            all_lifts = self._parse_lifts(main_soup, area_name=resort_name)
            _LOGGER.debug(
                "LiftScraper [%s]: ingen data-url → parsar huvudsida direkt → %d liftar",
                self._resort.get("slug"), len(all_lifts),
            )
        else:
            # Steg 3: Hämta SimpleView per delområde parallellt
            tasks = []
            for btn in area_buttons:
                data_url = btn.get("data-url", "")
                if not data_url:
                    continue
                area_name  = btn.get_text(strip=True)
                simple_url = urljoin(_BASE_URL, data_url)
                _LOGGER.debug("LiftScraper tab data-url=%s", data_url)
                _LOGGER.debug("LiftScraper full_url=%s", simple_url)
                tasks.append(self._fetch_area_lifts(simple_url, area_name))

            results = await asyncio.gather(*tasks, return_exceptions=True)

            all_lifts: list[dict[str, Any]] = []
            for r in results:
                if isinstance(r, Exception):
                    _LOGGER.warning("LiftScraper [%s] area: %s", self._resort.get("slug"), r)
                else:
                    all_lifts.extend(r)

        open_count   = sum(1 for l in all_lifts if l["status"] == "open")
        closed_count = sum(1 for l in all_lifts if l["status"] == "closed")

        final_open   = overview_open  if overview_open  is not None else open_count
        final_total  = overview_total if overview_total is not None else len(all_lifts)
        final_closed = final_total - final_open

        _LOGGER.debug(
            "LiftScraper [%s]: %d liftar totalt (%d öppna, %d stängda) [overview: %s/%s]",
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
    # Hjälpmetoder
    # ------------------------------------------------------------------

    async def _fetch_area_lifts(self, url: str, area_name: str) -> list[dict[str, Any]]:
        """Hämta och parsa liftar från en /SimpleView/-URL."""
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("LiftScraper %s: %s", url, exc)
            return []
        lifts = self._parse_lifts(soup, area_name)
        _LOGGER.debug("LiftScraper area '%s': %d liftar", area_name, len(lifts))
        return lifts

    def _parse_overview_totals(
        self, soup: BeautifulSoup
    ) -> tuple[int | None, int | None]:
        """Parsa öppen/total ur .lpv-list__header.

        Format: "41 av 44 liftar öppna för säsongen"
        """
        for header in soup.select(".lpv-list__header"):
            text = header.get_text(strip=True)
            if "liftar" in text:
                m = _OVERVIEW_RE.search(text)
                if m:
                    return int(m.group(1)), int(m.group(2))
        return None, None

    def _parse_lifts(self, soup: BeautifulSoup, area_name: str) -> list[dict[str, Any]]:
        """Parsa alla liftar ur en BeautifulSoup-instans med delområdeskontext."""
        lifts: list[dict[str, Any]] = []
        area_slug = _slugify(area_name)

        groups = soup.select(".lpv-list__group")
        _LOGGER.debug(
            "LiftScraper _parse_lifts('%s'): %d grupper", area_name, len(groups)
        )

        for group in groups:
            type_icon = group.select_one(".lpv-list__group-toggle-type-icon[data-icon]")
            raw_type  = type_icon.get("data-icon", "") if type_icon else ""
            lift_type = _LIFT_TYPE_MAP.get(raw_type)  # None if unrecognized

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

                # Hours: only meaningful when open; strip if empty
                hours: str | None = None
                if is_open and status_el:
                    spans = status_el.select("span")
                    if len(spans) >= 2:
                        hours = self._text(spans[1]) or None

                # Closed reason: extract status text when closed,
                # discard generic labels that carry no useful information
                closed_reason: str | None = None
                if is_closed and status_el:
                    raw_reason = self._text(status_el) or ""
                    if raw_reason.lower() not in {"stängd", "closed", "stengt", ""}:
                        closed_reason = normalize_closed_reason(raw_reason)

                # Queue: map modifier class to label; omit if no active queue signal
                queue_el    = item.select_one(".lpv-list__item-queue-status")
                queue_class = " ".join(queue_el.get("class", [])) if queue_el else ""
                queue_status: str | None = next(
                    (label for modifier, label in _QUEUE_MAP.items() if modifier in queue_class),
                    None,
                )

                name_slug  = _slugify(name or number)
                stable_key = f"{area_slug}_{number}_{name_slug}".strip("_")

                lifts.append({
                    "name":          stable_key,
                    "display_name":  name or number,
                    "number":        number,
                    "area":          area_name,
                    "status":        "open" if is_open else ("closed" if is_closed else "unknown"),
                    "lift_type":     lift_type,     # None if unrecognized
                    "hours":         hours,          # None if closed or unavailable
                    "queue_status":  queue_status,   # None if no queue data
                    "closed_reason": closed_reason,  # None if open or no reason given
                })

        return lifts
