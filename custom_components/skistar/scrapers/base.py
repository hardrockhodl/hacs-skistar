"""Base class and shared helpers for all SkiStar scrapers.

HTML parsing with BeautifulSoup is CPU-bound, so it never runs in the event
loop: scrapers fetch the page text asynchronously and hand it to a plain
(synchronous) parser function that runs in the executor.
"""
from __future__ import annotations

import asyncio
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any, TypeVar

import aiohttp
from bs4 import BeautifulSoup

from ..const import REQUEST_TIMEOUT, USER_AGENT

_T = TypeVar("_T")

_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_OVERVIEW_RE = re.compile(r"(\d+)\s+av\s+(\d+)")
_CHAR_MAP = str.maketrans("åäöÅÄÖ", "aaoAAO")


# ---------------------------------------------------------------------------
# Parser helpers (synchronous – call them from parser functions only)
# ---------------------------------------------------------------------------

def make_soup(html: str) -> BeautifulSoup:
    """Parse *html*.  Blocking – must run in the executor."""
    return BeautifulSoup(html, "html.parser")


def text_of(el: Any) -> str | None:
    """Return the stripped text of *el*, or None if missing or empty."""
    if el is None:
        return None
    return el.get_text(strip=True) or None


def slugify(text: str) -> str:
    """Convert text to a stable slug used in entity keys."""
    return (
        text.translate(_CHAR_MAP)
        .lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace("-", "_")
    )


def normalize_closed_reason(reason: str | None) -> str | None:
    """Return a cleaned closed_reason, or None if the value is empty or missing.

    Does not invent implied meanings — a missing reason is treated as unknown,
    not as a default operating-hours closure.
    """
    if reason is None:
        return None
    cleaned = reason.strip()
    return cleaned if cleaned else None


def parse_overview_totals(
    soup: BeautifulSoup, keyword: str
) -> tuple[int | None, int | None]:
    """Parse (open, total) from the .c-lpv-list__header that mentions *keyword*.

    Format: "41 av 44 liftar öppna för säsongen"
    """
    for header in soup.select(".c-lpv-list__header"):
        text = header.get_text(strip=True)
        if keyword in text:
            m = _OVERVIEW_RE.search(text)
            if m:
                return int(m.group(1)), int(m.group(2))
    return None, None


# ---------------------------------------------------------------------------
# Base scraper
# ---------------------------------------------------------------------------

class BaseScraper(ABC):
    """Abstract base scraper.

    Subclasses receive the shared aiohttp session, the resort config dict and
    an optional semaphore that caps the number of simultaneous requests.
    They implement :meth:`fetch`, which returns a plain dict of scraped values.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        resort: dict[str, Any],
        semaphore: asyncio.Semaphore | None = None,
    ) -> None:
        self._session = session
        self._resort = resort
        self._semaphore = semaphore

    @abstractmethod
    async def fetch(self) -> dict[str, Any]:
        """Fetch and return scraped data.  Return empty dict on failure."""

    async def _fetch_text(self, url: str) -> str:
        """GET *url* and return the response body as text.

        Raises :class:`aiohttp.ClientError` or :class:`TimeoutError` on
        network failure so the caller can decide how to handle it.
        """
        if self._semaphore is None:
            return await self._get_text(url)
        async with self._semaphore:
            return await self._get_text(url)

    async def _get_text(self, url: str) -> str:
        async with self._session.get(
            url,
            headers=_HEADERS,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            allow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            return await resp.text()

    async def _fetch_parsed(
        self, url: str, parser: Callable[..., _T], *args: Any
    ) -> _T:
        """GET *url* and return ``parser(html, *args)``, parsed in the executor."""
        html = await self._fetch_text(url)
        return await asyncio.get_running_loop().run_in_executor(
            None, parser, html, *args
        )
