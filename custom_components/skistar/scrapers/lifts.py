"""Lift parser for SkiStar's lift/slope list HTML.

Fetching lives in :mod:`.lifts_slopes`, which downloads each page once and
feeds it to both this parser and the slope parser.

HTML structure (confirmed 2026-04-11):
    div.lpv-list
      div.lpv-list__group
        button.lpv-list__group-toggle
          svg.lpv-list__group-toggle-type-icon[data-icon]  ← lift type
        ul.lpv-list__items
          li.lpv-list__item
            div.lpv-list__lift-icon
              div.lpv-list__lift-icon-text     → number, e.g. "L1"
            div.lpv-list__item-text
              div.lpv-list__item-name          → name, e.g. "Expresslift"
              div.lpv-list__item-status
                .lpv-list__item-status--is-open / --is-closed
                span[0] = "Öppen\xa0"  span[1] = "9:00 – 16:30"
            div.lpv-list__item-queue-status
                --green → none, --orange → light, --yellow → short, --red → long

Each parsed lift:
    {
        "name":          str,   # stable key: area_slug_number_name_slug
        "display_name":  str,
        "number":        str,
        "area":          str,   # e.g. "Lindvallen"
        "status":        "open"|"closed"|"unknown",
        "lift_type":     str|None,
        "hours":         str|None,
        "queue_status":  str|None,
        "closed_reason": str|None,
    }
"""
from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup

from .base import normalize_closed_reason, slugify, text_of

_OPEN_CLASS   = "lpv-list__item-status--is-open"
_CLOSED_CLASS = "lpv-list__item-status--is-closed"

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

# Generic status labels that carry no useful closed_reason
_GENERIC_CLOSED = {"stängd", "closed", "stengt", ""}


def parse_lifts(soup: BeautifulSoup, area_name: str) -> list[dict[str, Any]]:
    """Parse all lifts in *soup*, tagging them with *area_name*."""
    lifts: list[dict[str, Any]] = []
    area_slug = slugify(area_name)

    for group in soup.select(".lpv-list__group"):
        type_icon = group.select_one(".lpv-list__group-toggle-type-icon[data-icon]")
        raw_type  = type_icon.get("data-icon", "") if type_icon else ""
        lift_type = _LIFT_TYPE_MAP.get(raw_type)  # None if unrecognized

        for item in group.select("li.lpv-list__item"):
            if not item.select_one(".lpv-list__lift-icon"):
                continue

            name_el   = item.select_one(".lpv-list__item-name")
            number_el = item.select_one(".lpv-list__lift-icon-text")
            status_el = item.select_one(".lpv-list__item-status")

            name   = text_of(name_el) or ""
            number = text_of(number_el) or ""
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
                    hours = text_of(spans[1])

            # Closed reason: extract status text when closed,
            # discard generic labels that carry no useful information
            closed_reason: str | None = None
            if is_closed and status_el:
                raw_reason = text_of(status_el) or ""
                if raw_reason.lower() not in _GENERIC_CLOSED:
                    closed_reason = normalize_closed_reason(raw_reason)

            # Queue: map modifier class to label; omit if no active queue signal
            queue_el    = item.select_one(".lpv-list__item-queue-status")
            queue_class = " ".join(queue_el.get("class", [])) if queue_el else ""
            queue_status: str | None = next(
                (label for modifier, label in _QUEUE_MAP.items() if modifier in queue_class),
                None,
            )

            name_slug  = slugify(name or number)
            stable_key = f"{area_slug}_{number}_{name_slug}".strip("_")

            lifts.append({
                "name":          stable_key,
                "display_name":  name or number,
                "number":        number,
                "area":          area_name,
                "status":        "open" if is_open else ("closed" if is_closed else "unknown"),
                "lift_type":     lift_type,      # None if unrecognized
                "hours":         hours,          # None if closed or unavailable
                "queue_status":  queue_status,   # None if no queue data
                "closed_reason": closed_reason,  # None if open or no reason given
            })

    return lifts
