"""Lift-statusscraper.

OBS: CSS-selektorerna för skistar.com:s liftsida är ännu ej bekräftade via
DevTools (se TODO i CLAUDE.md). Nuvarande implementering använder heuristiska
selektorer och bör verifieras mot /liftar-pistor/-sidan.

Returstruktur:
    {
        "lifts":        [{"name": str, "status": "open"|"closed"|"unknown", "type": str}],
        "lifts_open":   int,
        "lifts_closed": int,
        "lifts_total":  int,
    }
"""
from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)

_OPEN_CLASSES   = frozenset({"open", "oppna", "åppen", "green"})
_CLOSED_CLASSES = frozenset({"closed", "stangd", "stängd", "red"})

# URL-mönster för liftsidan (svenska / norska)
_LIFTS_PATHS = {
    "sv": "liftar-och-pistor",
    "no": "heiser-og-loeper",
}


def _status_from_classes(classes: list[str]) -> str:
    joined = " ".join(c.lower() for c in classes)
    if any(c in joined for c in _OPEN_CLASSES):
        return "open"
    if any(c in joined for c in _CLOSED_CLASSES):
        return "closed"
    return "unknown"


class LiftScraper(BaseScraper):
    """Hämtar liftstatus från skistar.com/…/liftar-och-pistor/."""

    def _lifts_url(self) -> str:
        slug = self._resort["slug"]
        # Avgör språkprefixet baserat på area_id-konventioner
        lang = "no" if slug in ("trysil", "hemsedal") else "sv"
        path = _LIFTS_PATHS[lang]
        base = "https://www.skistar.com"
        prefix = "vare-skisteder" if lang == "no" else "vara-skidorter"
        return f"{base}/{lang}/{prefix}/{slug}/{path}/"

    async def fetch(self) -> dict[str, Any]:
        url = self._lifts_url()
        try:
            soup = await self._fetch_html(url)
        except Exception as exc:
            _LOGGER.warning("LiftScraper %s: %s", url, exc)
            return {}

        lifts = self._extract_lifts(soup)

        open_count   = sum(1 for l in lifts if l["status"] == "open")
        closed_count = sum(1 for l in lifts if l["status"] == "closed")

        _LOGGER.debug(
            "LiftScraper %s: %d liftar (%d öppna)", self._resort["slug"], len(lifts), open_count
        )
        return {
            "lifts":        lifts,
            "lifts_open":   open_count,
            "lifts_closed": closed_count,
            "lifts_total":  len(lifts),
        }

    def _extract_lifts(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        # Strategi 1 – dedikerade lift-items
        containers = soup.select(
            "[class*='lift-item'], [class*='liftitem'], "
            "[class*='lift-list'] li, [class*='lifts-list'] li"
        )
        # Strategi 2 – tabellrader
        if not containers:
            containers = soup.select("table tr[class*='lift'], table tr[class*='heiss']")
        # Strategi 3 – element med status-indikator
        if not containers:
            containers = [
                el for el in soup.find_all(["li", "tr"])
                if el.find(class_=re.compile(r"open|closed|oppna|stangd", re.I))
            ]

        seen: set[str] = set()
        result: list[dict[str, Any]] = []
        for item in containers:
            lift = self._parse_item(item)
            if lift and lift["name"] not in seen:
                seen.add(lift["name"])
                result.append(lift)
        return result

    def _parse_item(self, item: Tag) -> dict[str, Any] | None:
        classes: list[str] = item.get("class", [])
        status = _status_from_classes(classes)
        if status == "unknown":
            for child in item.find_all(True, recursive=True):
                s = _status_from_classes(child.get("class", []))
                if s != "unknown":
                    status = s
                    break

        name_el = item.select_one(
            "[class*='lift-name'], [class*='name'], [class*='title'], td:first-child"
        )
        name = self._text(name_el)
        if not name:
            cloned = BeautifulSoup(str(item), "html.parser")
            for tag in cloned.select("[class*='status'], [class*='icon'], svg"):
                tag.decompose()
            name = cloned.get_text(separator=" ", strip=True)

        if not name or len(name) < 2:
            return None

        lift_type = "unknown"
        type_el = item.select_one("[class*='type'], [class*='lift-type']")
        if type_el:
            lift_type = self._text(type_el) or "unknown"

        return {"name": name, "status": status, "type": lift_type}
