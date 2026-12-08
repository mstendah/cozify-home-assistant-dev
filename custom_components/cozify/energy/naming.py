"""Naming appliance events from a dashboard, without scripts or developer tools.

Entities that work together:
  select  "Event to name"  - the latest unknown events, newest first
  text    "Appliance name" - filled in with the suggestion, if there is one
  select  "Category"       - the group of the appliance, which decides the icon
  select  "Event type"     - what kind of appliance it is (washing machine, oven ...), optional
  text    "Event make", "Event model", "Event other type" - optional
  button  "Name event" / "Ignore event"
The appliance picked for a change has the same fields (nilm_edit_*).
"""
from __future__ import annotations

import re

from homeassistant.util import dt as dt_util

from .appliance_types import KIND_TYPE, TYPE_KEYS, TYPE_KIND, TYPES  # noqa: F401 - the entities import them from here
from .describe import _words
from .entity import EnergyEntity

NONE = "–"   # nothing picked; shown instead of "unknown"
CATEGORIES = ["other", "heating", "sauna", "kitchen", "laundry", "cooling", "water", "ev"]


def guess_type(name: str) -> str:
    """A likely type from the name the user gave (from the word lists in nilm/library/words.json, "types"),
    or "other". The longest matching word decides ("dishwasher" before "washer"). A word of three letters or
    fewer must start a word of the name ("tv"); a longer one may also be inside a word, so that compound
    words fit."""
    text = (name or "").lower()
    best, found = 0, "other"
    for kind, words in (_words().get("types") or {}).items():
        for word in words:
            hit = re.search(r"(?<![^\W\d_])" + re.escape(word), text) if len(word) <= 3 else word in text
            if hit and len(word) > best:
                best, found = len(word), kind
    return found


def category_of_type(kind: str | None) -> str:
    """The icon group of a type; a type that is typed in is read like a name."""
    if kind in TYPES and kind != "other":
        return TYPES[kind]
    if kind and kind != "other":
        from .nilm.categories import guess_category
        return guess_category(kind)
    return "other"


def event_option(ev: dict) -> str:
    """One unknown event as a short, language-neutral line: '#42 5.12. 08:12, 2.1 kW'."""
    start = dt_util.as_local(dt_util.utc_from_timestamp(ev["start"]))
    return f"#{ev['id']} {start.day}.{start.month}. {start:%H:%M}, {ev['power_w'] / 1000:.1f} kW"


def runtime_of(entry):
    """The learning runtime of the entry, or None when it runs for another entry."""
    return getattr(getattr(entry, "runtime_data", None), "nilm", None)


class NamingEntity(EnergyEntity):
    """Common base: refreshed with the background statistics and when naming changes."""

    is_status = True
    is_naming = True

    def __init__(self, entry, runtime, key: str, icon: str) -> None:
        super().__init__(entry, runtime, key)
        self._attr_icon = icon
