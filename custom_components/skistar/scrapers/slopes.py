"""Slope/piste parser for SkiStar's lift/slope list HTML.

Fetching lives in :mod:`.lifts_slopes`, which downloads each page once and
feeds it to both this parser and the lift parser.

Deviation groups (lpv-list__group-toggle--deviation) are skipped —
those slopes also appear in the regular difficulty groups.

HTML structure (confirmed against skistar.com 2026-12-11, classes are
prefixed with "c-" since autumn 2026):
    .lpvslopelistblock
      div.c-lpv-list__header                    → "13 av 40 pister öppna för säsongen"
      div.c-lpv-list__group
        button.c-lpv-list__group-toggle  (not a deviation toggle)
        ul.c-lpv-list__items
          li.c-lpv-list__item
            div.c-lpv-list__slope-icon.c-lpv__slope-icon--{difficulty}
              div.c-lpv-list__slope-icon-text   → number, e.g. "34"
            div.c-lpv-list__item-text
              div.c-lpv-list__item-name         → name, e.g. "Långsvängen Lågzon"
              div.c-lpv-list__item-status.c-lpv-list__item-status--is-open / --is-closed
              div.c-lpv-list__item-status--is-info
                span                            → extra info, e.g. "Snöbrist"

Difficulty is the suffix of the c-lpv__slope-icon--{difficulty} class:
    green, blue, red, black                     regular slopes
    green-park, blue-park, red-park, black-park parks
    transportation-route-park                   park transport route

Each parsed slope:
    {
        "name":          str,   # stable key: area_slug_number_name_slug
        "display_name":  str,
        "number":        str,
        "area":          str,
        "status":        "open"|"closed"|"unknown",
        "difficulty":    str|None,
        "closed_reason": str|None,
    }
"""
from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup

from .base import normalize_closed_reason, slugify, text_of

_OPEN_CLASS   = "c-lpv-list__item-status--is-open"
_CLOSED_CLASS = "c-lpv-list__item-status--is-closed"
_STATUS_SELECTOR = f".{_OPEN_CLASS}, .{_CLOSED_CLASS}"
_DIFFICULTY_PREFIX = "c-lpv__slope-icon--"

# Generic labels that carry no useful closed_reason
_GENERIC_CLOSED = {"stängd", "closed", "stengt", "information", ""}


def _difficulty_from_classes(classes: list[str]) -> str | None:
    for css_class in classes:
        if css_class.startswith(_DIFFICULTY_PREFIX):
            return css_class.removeprefix(_DIFFICULTY_PREFIX)
    return None


def parse_slopes(soup: BeautifulSoup, area_name: str) -> list[dict[str, Any]]:
    """Parse all slopes in *soup*, tagging them with *area_name*."""
    slopes: list[dict[str, Any]] = []
    area_slug = slugify(area_name)

    for group in soup.select(".lpvslopelistblock .c-lpv-list__group"):
        # Skip deviation groups — slopes appear in regular groups too
        if group.select_one(".c-lpv-list__group-toggle--deviation"):
            continue

        for item in group.select("li.c-lpv-list__item"):
            slope_icon = item.select_one(".c-lpv-list__slope-icon")
            if not slope_icon:
                continue

            name_el   = item.select_one(".c-lpv-list__item-name")
            number_el = item.select_one(".c-lpv-list__slope-icon-text")
            status_el = item.select_one(_STATUS_SELECTOR)

            name   = text_of(name_el) or ""
            number = text_of(number_el) or ""
            if not name and not number:
                continue

            classes   = status_el.get("class", []) if status_el else []
            is_open   = _OPEN_CLASS in classes
            is_closed = _CLOSED_CLASS in classes

            # Closed reason: prefer the .c-lpv-list__item-status--is-info text,
            # fall back to status element text when it contains a real reason
            closed_reason: str | None = None
            if is_closed:
                info_el = item.select_one(".c-lpv-list__item-status--is-info")
                if info_el:
                    candidate = text_of(info_el) or ""
                    if candidate.lower() not in _GENERIC_CLOSED:
                        closed_reason = normalize_closed_reason(candidate)
                if closed_reason is None and status_el:
                    candidate = text_of(status_el) or ""
                    if candidate.lower() not in _GENERIC_CLOSED:
                        closed_reason = normalize_closed_reason(candidate)

            difficulty = _difficulty_from_classes(slope_icon.get("class", []))

            name_slug  = slugify(name or number)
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
