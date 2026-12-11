"""Lift parser for SkiStar's lift/slope list HTML.

Fetching lives in :mod:`.lifts_slopes`, which downloads each page once and
feeds it to both this parser and the slope parser.

HTML structure (confirmed against skistar.com 2026-12-11, classes are
prefixed with "c-" since autumn 2026):
    div.c-lpv-list
      div.c-lpv-list__header                   → "9 av 16 liftar öppna för säsongen"
      div.c-lpv-list__group
        button.c-lpv-list__group-toggle
          span.c-lpv-list__group-toggle-type-icon.fa-lift-chairlift  ← lift type
        ul.c-lpv-list__items
          li.c-lpv-list__item
            div.c-lpv-list__lift-icon
              div.c-lpv-list__lift-icon-text   → number, e.g. "Å22"
            div.c-lpv-list__item-text
              div.c-lpv-list__item-name        → name, e.g. "VM8:an"
              div.c-lpv-list__item-status.c-lpv-list__item-status--is-open / --is-closed
                span[0] = "Öppen"  span[1..] = "8:00 – 16:30", "18:00 – 20:00"
              div.c-lpv-list__item-queue-status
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

_OPEN_CLASS   = "c-lpv-list__item-status--is-open"
_CLOSED_CLASS = "c-lpv-list__item-status--is-closed"
_STATUS_SELECTOR = f".{_OPEN_CLASS}, .{_CLOSED_CLASS}"

# Mapping from the type icon's class (without the "fa-" prefix) to normalized
# lift type strings.  Unrecognized values are omitted (None) rather than
# published as "unknown".
_LIFT_TYPE_MAP: dict[str, str] = {
    "lift-chairlift":     "chairlift",
    "lift-gondola":       "gondola",
    "lift-cable-car":     "gondola",
    "lift-button-lift":   "buttonlift",
    "lift-t-bar":         "draglift",
    "lift-drag-lift":     "draglift",
    "lift-conveyor-belt": "conveyor",
    "lift-magic-carpet":  "conveyor",
    "lift-funicular":     "funicular",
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


def _lift_type(group: Any) -> str | None:
    """Read the lift type from the group's type icon (class fa-lift-*)."""
    icon = group.select_one(".c-lpv-list__group-toggle-type-icon")
    if icon is None:
        return None
    for css_class in icon.get("class", []):
        if css_class.startswith("fa-lift-"):
            return _LIFT_TYPE_MAP.get(css_class.removeprefix("fa-"))
    return None


def parse_lifts(soup: BeautifulSoup, area_name: str) -> list[dict[str, Any]]:
    """Parse all lifts in *soup*, tagging them with *area_name*."""
    lifts: list[dict[str, Any]] = []
    area_slug = slugify(area_name)

    for group in soup.select(".c-lpv-list__group"):
        lift_type = _lift_type(group)  # None if unrecognized

        for item in group.select("li.c-lpv-list__item"):
            if not item.select_one(".c-lpv-list__lift-icon"):
                continue

            name_el   = item.select_one(".c-lpv-list__item-name")
            number_el = item.select_one(".c-lpv-list__lift-icon-text")
            status_el = item.select_one(_STATUS_SELECTOR)

            name   = text_of(name_el) or ""
            number = text_of(number_el) or ""
            if not name and not number:
                continue

            classes   = status_el.get("class", []) if status_el else []
            is_open   = _OPEN_CLASS in classes
            is_closed = _CLOSED_CLASS in classes

            # Hours: only meaningful when open.  The first span is the label
            # ("Öppen"), the rest are one or more opening periods.
            hours: str | None = None
            if is_open and status_el:
                periods = [text_of(span) for span in status_el.select("span")[1:]]
                hours = ", ".join(p for p in periods if p) or None

            # Closed reason: extract status text when closed,
            # discard generic labels that carry no useful information
            closed_reason: str | None = None
            if is_closed and status_el:
                raw_reason = text_of(status_el) or ""
                if raw_reason.lower() not in _GENERIC_CLOSED:
                    closed_reason = normalize_closed_reason(raw_reason)

            # Queue: map modifier class to label; omit if no active queue signal
            queue_el    = item.select_one(".c-lpv-list__item-queue-status")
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
