"""The pure part of the shared appliance library: what a signature file may contain.

Design: docs/SHARED_LIBRARY.md. No Home Assistant imports, so the same checks serve the integration (reading
the shared library, exporting a contribution) and any tool a maintainer writes around the files.

One shape is used for a contribution and for an entry of the shared library:

    {"type": "sauna_heater", "brand": "Example", "model": "X1", "phases": 3, "power_w": [2300, 2300, 2300],
     "reactive_ratio": 0.02, "duration_min": [5, 60], "n": 14, "meter": "phases"}

Only the type, brand, model and numbers; never a name, an id, a time, a room or an address.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from .appliance_types import TYPES

# Where the shared library is read from: "owner/name" of the Cozify repository on GitHub. Empty on purpose:
# nothing is ever requested from the network until Cozify has published its library and set this.
LIBRARY_REPO = ""
LIBRARY_BRANCH = "main"
LIBRARY_PATH = "custom_components/cozify/energy/nilm/library/community.json"
RAW_URL = "https://raw.githubusercontent.com"

SCHEMA = 1
MIN_RUNS = 5                    # confirmed cycles behind a signature (docs/SHARED_LIBRARY.md)
MAX_BYTES = 1_000_000
MAX_ENTRIES = 5000
POWER_STEP = 50                 # W: the power per phase is rounded to this
POWER_RANGE = (50, 30000)
MAX_MINUTES = 1440
METERS = ("phases", "total")
FIELDS = {"type", "brand", "model", "phases", "power_w", "reactive_ratio", "duration_min", "n", "meter"}
REQUIRED = {"type", "phases", "power_w", "duration_min", "n", "meter"}

_TEXT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-_./+]*$")
_DIGITS = re.compile(r"\d{5,}")                                         # a serial number or a phone number
_ADDRESS = re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")


def library_url() -> str | None:
    """Where the shared library file is, or None while no repository is set."""
    if not LIBRARY_REPO:
        return None
    return f"{RAW_URL}/{LIBRARY_REPO}/{LIBRARY_BRANCH}/{LIBRARY_PATH}"


def clean_text(value: Any, limit: int = 40) -> str | None:
    """A brand or model that is safe to keep and to share: short and plain, never a link, an address, an
    e-mail, a serial number or a long number."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > limit or not _TEXT.match(text) or "://" in text:
        return None
    if _DIGITS.search(text) or _ADDRESS.search(text) or text.replace(" ", "").isdigit():
        return None
    return text


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def round_power(watts: float) -> int:
    return int(round(watts / POWER_STEP)) * POWER_STEP


def validate_item(item: Any) -> dict | None:
    """One signature, checked key by key and in its rounded form; None when anything is outside the shape."""
    if not isinstance(item, dict) or set(item) - FIELDS or REQUIRED - set(item):
        return None
    kind = item["type"]
    if not isinstance(kind, str) or kind not in TYPES or kind == "other":
        return None
    phases, power, minutes, n = item["phases"], item["power_w"], item["duration_min"], item["n"]
    if phases not in (1, 3) or isinstance(phases, bool) or item["meter"] not in METERS:
        return None
    if item["meter"] == "total" and phases != 1:
        return None                                     # a total power has no phases to tell apart
    if not (isinstance(power, list) and len(power) == phases and all(_number(w) for w in power)):
        return None
    watts = sorted((round_power(w) for w in power), reverse=True)
    if not all(POWER_RANGE[0] <= w <= POWER_RANGE[1] for w in watts):
        return None
    if not (isinstance(minutes, list) and len(minutes) == 2 and all(_number(m) for m in minutes)):
        return None
    lo, hi = (int(round(m / 5.0)) * 5 for m in minutes)
    if not 0 <= lo <= hi <= MAX_MINUTES:
        return None
    if not isinstance(n, int) or isinstance(n, bool) or not MIN_RUNS <= n <= 1_000_000:
        return None
    out: dict = {"type": kind, "phases": phases, "power_w": watts, "duration_min": [lo, hi], "n": n,
                 "meter": item["meter"]}
    for key in ("brand", "model"):
        if key in item:
            text = clean_text(item[key])
            if text is None:
                return None
            out[key] = text
    if "model" in out and "brand" not in out:
        return None                                     # a model alone is not a make
    if "reactive_ratio" in item:
        ratio = item["reactive_ratio"]
        if not _number(ratio) or not 0 <= ratio <= 2:
            return None
        out["reactive_ratio"] = round(ratio, 2)
    return out


def validate(data: Any) -> list[dict] | None:
    """The entries of a library file or of a contribution; None when the file is not acceptable. One entry
    that is wrong makes the whole file wrong: a file is taken as it is or not at all."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return None
    items = data.get("signatures")
    if not isinstance(items, list) or len(items) > MAX_ENTRIES:
        return None
    out = []
    for item in items:
        checked = validate_item(item)
        if checked is None:
            return None
        out.append(checked)
    return out


def decode(body: bytes) -> list[dict] | None:
    """The entries of a downloaded or shipped file, or None when it is too big, not JSON or not acceptable."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_BYTES:
        return None
    try:
        return validate(json.loads(bytes(body).decode("utf-8")))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None


def candidate(kind: str, brand: str | None, model: str | None, phases: int, watts: list[float],
              ratio: float | None, seconds: tuple[float, float], n: int, meter: str) -> dict | None:
    """The shareable form of one learned signature, or None when it is too thin or not safe to share. The result
    went through the same check as a file that is read, so an export is always a file the library accepts."""
    item: dict = {"type": kind, "phases": phases, "power_w": [w for w in watts],
                  "duration_min": [seconds[0] / 60.0, seconds[1] / 60.0], "n": n, "meter": meter}
    if brand:
        item["brand"] = brand
        if model:
            item["model"] = model
    if ratio is not None:
        item["reactive_ratio"] = ratio
    return validate_item(item)


def label(item: dict) -> str:
    """One entry as a line a person can read: for the preview of an export and for the report."""
    who = " ".join(x for x in (item.get("brand"), item.get("model")) if x)
    text = f"{who + ' ' if who else ''}({item['type'].replace('_', ' ')}): {item['phases']} phase(s), "
    return text + f"about {sum(item['power_w'])} W, {item['n']} runs"
