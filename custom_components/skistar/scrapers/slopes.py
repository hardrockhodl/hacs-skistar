"""Nedfarts-/pistescraper.

OBS: Nedfartdata på skistar.com laddas dynamiskt via JavaScript.
En statisk GET-request returnerar tom HTML utan pistdata.
CSS-selektorerna är ännu ej bekräftade via DevTools.

Tills vidare returnerar denna scraper alltid {} och loggar en debug-varning.
URL:en sparas i resort["lifts_url"] för framtida implementering.

Returstruktur (när implementerad):
    {
        "slopes":        [{"name": str, "status": "open"|"closed"|"unknown", "difficulty": str}],
        "slopes_open":   int,
        "slopes_closed": int,
        "slopes_total":  int,
    }
"""
from __future__ import annotations

import logging
from typing import Any

from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)


class SlopesScraper(BaseScraper):
    """Platshållare – nedfartdata kräver JS-rendering (ej implementerad)."""

    async def fetch(self) -> dict[str, Any]:
        url = self._resort.get("lifts_url", "(ingen lifts_url konfigurerad)")
        _LOGGER.debug(
            "SlopesScraper: nedfartdata för '%s' laddas via JavaScript och kan inte "
            "hämtas med statisk GET. URL för framtida implementering: %s",
            self._resort.get("slug", "?"),
            url,
        )
        return {}
