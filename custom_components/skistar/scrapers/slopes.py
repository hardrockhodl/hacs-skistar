"""Slope/piste parser for SkiStar's lift/slope list HTML.

Fetching lives in :mod:`.lifts_slopes`, which downloads each page once and
feeds it to both this parser and the lift parser.

Deviation groups (lpv-list__group-toggle--deviation) are skipped —
those slopes also appear in the regular difficulty groups.

HTML structure (confirmed):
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

_OPEN_CLASS   = "lpv-list__item-status--is-open"
_CLOSED_CLASS = "lpv-list__item-status--is-closed"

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


def _difficulty_from_classes(classes: list[str]) -> str | None:
    joined = " ".join(classes)
    for css_class, label in _DIFFICULTY_CLASSES:
        if css_class in joined:
            return label
    return None


def parse_slopes(soup: BeautifulSoup, area_name: str) -> list[dict[str, Any]]:
    """Parse all slopes in *soup*, tagging them with *area_name*."""
    slopes: list[dict[str, Any]] = []
    area_slug = slugify(area_name)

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

            name   = text_of(name_el) or ""
            number = text_of(number_el) or ""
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
