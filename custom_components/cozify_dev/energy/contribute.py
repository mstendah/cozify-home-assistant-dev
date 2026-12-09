"""Contribute learned signatures to the shared library: a file the user makes on purpose and attaches to a pull
request. Design: docs/SHARED_LIBRARY.md.

Nothing is sent from here, ever: there is no network write and no token. The action `export_signatures` only
builds the file and offers it behind the same signed, half-hour link as the problem report. What the file
contains is, per learned appliance, its type, its brand and model when the user wrote them, and the rounded
numbers of its signature (library_core.py). Never the name the user gave, a room, an id, a time, an address or any
text the user wrote about the home. The user reads the preview, and the file, before attaching it.
"""
from __future__ import annotations

import json
import secrets

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from . import household, library_core as core
from .appliance_types import TYPE_KEY_SET, TYPE_KIND
from .const import DOMAIN
from .naming import guess_type

FILE_PREFIX = "cozify-signatures-"


def _absent_kinds(options: dict) -> set[str]:
    """Kinds of appliance the household said it does not have: they are not contributed."""
    if household.HAVE not in options:
        return set()
    have = set(options.get(household.HAVE) or [])
    if options.get(household.HEATING) == "heat_pump":
        have.add("air_heat_pump")
    return set(household.KINDS) - have


def candidates(rt) -> tuple[list[dict], dict[str, int]]:
    """(entries, how many were left out and why) from the signatures learned from the user's own labels."""
    options = rt.entry.options
    absent = _absent_kinds(options)
    blind = bool(rt.engine.library.blind)
    out: list[dict] = []
    left = {"too_few_runs": 0, "no_type": 0, "phases": 0, "not_in_household": 0, "not_shareable": 0}
    for row in rt.store.personal_rows():
        if row["n"] < core.MIN_RUNS:
            left["too_few_runs"] += 1
            continue
        details = rt.details_of(row["name"])
        kind = details["type"] if details["type"] in TYPE_KEY_SET else guess_type(row["name"])
        if kind == "other" or kind not in TYPE_KEY_SET:
            left["no_type"] += 1
            continue
        if TYPE_KIND.get(kind) in absent:
            left["not_in_household"] += 1
            continue
        if row["phases"] not in (1, 3):
            left["phases"] += 1
            continue
        total = float(row["power_w"])
        shares = [row["s1"], row["s2"], row["s3"]]
        if row["phases"] == 3:
            shares = [1 / 3] * 3 if None in shares else shares
            watts = [total * s for s in shares]
        else:
            watts = [total]
        numbers = (row["phases"], watts, row["q_ratio"], (row["dur_min"], row["dur_max"]), row["n"],
                   "total" if blind else "phases")
        item = core.candidate(kind, details["make"], details["model"], *numbers)
        if item is None and (details["make"] or details["model"]):
            item = core.candidate(kind, None, None, *numbers)           # unusable brand or model text: numbers only
        if item is None:
            left["not_shareable"] += 1
            continue
        out.append(item)
    return out, left


def build(items: list[dict]) -> dict:
    return {"schema": core.SCHEMA, "signatures": items}


def preview(items: list[dict]) -> str:
    return "\n".join(core.label(i) for i in items)


async def async_export(hass: HomeAssistant, rt) -> dict:
    """The file for a pull request: {count, left_out, preview, file_name, file_url, contribution}."""
    from homeassistant.components.http.auth import async_sign_path

    from ..problem_report import LINK_VALID, ReportView, _serve
    items, left = await hass.async_add_executor_job(candidates, rt)
    if not items:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nothing_to_contribute")
    data = build(items)
    name = f"{FILE_PREFIX}{secrets.token_hex(8)}.json"
    reports = hass.data.setdefault(DOMAIN, {}).setdefault("reports", {})
    while len(reports) >= 5:
        reports.pop(next(iter(reports)))
    token = secrets.token_urlsafe(16)
    reports[token] = (name, json.dumps(data, indent=2, sort_keys=True) + "\n")
    url = async_sign_path(hass, ReportView.url.format(token=token), LINK_VALID) if _serve(hass) else ""
    return {"count": len(items), "left_out": left, "preview": preview(items), "file_name": name,
            "file_url": url, "made": dt_util.utcnow().isoformat(timespec="minutes"), "contribution": data}
