"""Nedfarts-/pistescraper.

OBS: CSS-selektorerna är heuristiska – ej bekräftade via DevTools (se TODO).
Pistor och liftar ligger på samma sida; SlopesScraper hämtar samma URL
som LiftScraper men parsear nedfartselement.

Returstruktur:
    {
        "slopes":        [{"name": str, "status": "open"|"closed"|"unknown", "difficulty": str}],
        "slopes_open":   int,
        "slopes_closed": int,
        "slopes_total":  int,
    }
"""
from __future__ import annotations

import logging
import re
from typing import Any

from bs4 import BeautifulSoup, Tag

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_DIFFICULTY_MAP = {
    "green": "easy",   "grön": "easy",
    "blue":  "intermediate", "blå": "intermediate",
    "red":   "advanced",     "röd": "advanced",
    "black": "expert",       "svart": "expert",
}

_LIFTS_PATHS = {
    "sv": "liftar-och-pistor",
    "no": "heiser-og-loeper",
}


class SlopesScraper(BaseScraper):
    """Hämtar pistestatus från samma sida som liftar."""

    def _url(self) -> str:
        slug = self._resort["slug"]
        lang = "no" if slug in ("trysil", "hemsedal") else "sv"
        path = _LIFTS_PATHS[lang]
        base = "https://www.skistar.com"
        prefix = "vare-skisteder" if lang == "no" else "vara-skidorter"
        return f"{base}/{lang}/{prefix}/{slug}/{path}/"

    async def fetch(self) -> dict[str, Any]:
        url = self._url()
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("SlopesScraper %s: %s", url, exc)
            return {}

        slopes = self._extract_slopes(soup)
        open_count   = sum(1 for s in slopes if s["status"] == "open")
        closed_count = sum(1 for s in slopes if s["status"] == "closed")

        _LOGGER.debug(
            "SlopesScraper %s: %d pistor (%d öppna)", self._resort["slug"], len(slopes), open_count
        )
        return {
            "slopes":        slopes,
            "slopes_open":   open_count,
            "slopes_closed": closed_count,
            "slopes_total":  len(slopes),
        }

    def _extract_slopes(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        containers = soup.select(
            "[class*='slope-item'], [class*='piste-item'], [class*='run-item'], "
            "[class*='slopes-list'] li, [class*='piste-list'] li"
        )
        if not containers:
            containers = soup.select(
                "table tr[class*='slope'], table tr[class*='piste'], table tr[class*='loype']"
            )
        if not containers:
            containers = [
                el for el in soup.find_all(["li", "tr"])
                if el.find(class_=re.compile(r"green|blue|red|black|grön|blå|röd|svart", re.I))
            ]

        seen: set[str] = set()
        result: list[dict[str, Any]] = []
        for item in containers:
            slope = self._parse_item(item)
            if slope and slope["name"] not in seen:
                seen.add(slope["name"])
                result.append(slope)
        return result

    def _parse_item(self, item: Tag) -> dict[str, Any] | None:
        classes: list[str] = item.get("class", [])
        joined = " ".join(c.lower() for c in classes)

        # Status
        status = "unknown"
        if any(k in joined for k in ("open", "oppna", "åppen")):
            status = "open"
        elif any(k in joined for k in ("closed", "stangd", "stängd")):
            status = "closed"
        else:
            ind = item.find(class_=re.compile(r"open|closed|oppna|stangd", re.I))
            if ind:
                ic = " ".join(c.lower() for c in ind.get("class", []))
                if any(k in ic for k in ("open", "oppna")):
                    status = "open"
                elif any(k in ic for k in ("closed", "stangd")):
                    status = "closed"

        # Svårighetsgrad
        difficulty = "unknown"
        for color, label in _DIFFICULTY_MAP.items():
            if color in joined:
                difficulty = label
                break

        # Namn
        name_el = item.select_one(
            "[class*='slope-name'], [class*='piste-name'], [class*='name'], td:first-child"
        )
        name = self._text(name_el)
        if not name:
            cloned = BeautifulSoup(str(item), "html.parser")
            for tag in cloned.select("[class*='status'], [class*='icon'], [class*='difficulty'], svg"):
                tag.decompose()
            name = cloned.get_text(separator=" ", strip=True)

        if not name or len(name) < 2:
            return None

        return {"name": name, "status": status, "difficulty": difficulty}
