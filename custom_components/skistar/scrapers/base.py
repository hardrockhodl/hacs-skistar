"""Base class for all SkiStar scrapers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import aiohttp
from bs4 import BeautifulSoup

from ..const import REQUEST_TIMEOUT, USER_AGENT

_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


class BaseScraper(ABC):
    """Abstract base scraper.

    Subclasses receive the resort config dict and the shared aiohttp session.
    They implement :meth:`fetch` which returns a plain dict of scraped values.
    The base class provides :meth:`_fetch_html` for DOM retrieval.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        resort: dict[str, Any],
    ) -> None:
        self._session = session
        self._resort = resort

    # ------------------------------------------------------------------
    # Subclass contract
    # ------------------------------------------------------------------

    @abstractmethod
    async def fetch(self) -> dict[str, Any]:
        """Fetch and return scraped data.  Return empty dict on failure."""

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------

    async def _fetch_html(self, url: str) -> BeautifulSoup:
        """GET *url* and return a parsed BeautifulSoup document.

        Raises :class:`aiohttp.ClientError` or :class:`TimeoutError` on
        network failure so the caller can decide how to handle it.
        """
        async with self._session.get(
            url,
            headers=_HEADERS,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            allow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            html = await resp.text()
        return BeautifulSoup(html, "html.parser")

    async def _fetch_bytes(self, url: str) -> bytes:
        """GET *url* and return the raw response body."""
        async with self._session.get(
            url,
            headers=_HEADERS,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            allow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            return await resp.read()

    # ------------------------------------------------------------------
    # Type-conversion utilities
    # ------------------------------------------------------------------

    @staticmethod
    def _text(el) -> str | None:
        if el is None:
            return None
        return el.get_text(strip=True) or None

    @staticmethod
    def _int_or_none(value: str | None) -> int | None:
        if value is None:
            return None
        try:
            return int("".join(c for c in value if c.isdigit()))
        except ValueError:
            return None

    @staticmethod
    def _float_or_none(value: str | None) -> float | None:
        if value is None:
            return None
        cleaned = value.replace(",", ".").replace("\xa0", "").strip()
        digits = "".join(c for c in cleaned if c in "0123456789.-")
        try:
            return float(digits)
        except ValueError:
            return None
