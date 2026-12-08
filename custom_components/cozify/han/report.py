"""A problem report the user sends from their own mail app.

Home Assistant cannot send mail. The integration prepares a finished mail instead: the user's
own words on top, and last a block with the data needed to find the fault. Nothing is sent by
the integration, and the user sees everything that is sent.

The format is shared by every kind of Cozify entry (docs/PROBLEM_REPORT_STANDARD.md), so that
support finds both kinds of report the same way and one tool decodes them.
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import zlib
from urllib.parse import quote

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from ..common import entries
from .const import DOMAIN, KIND_HAN

from ..problem_report import (  # noqa: F401 - the kinds' reports share these
    BEGIN, END, EVENTS_FILE, EVENTS_MAIL, LINK_VALID, LOG_LINES, MAILTO_MAX, PROBLEM_REPORT, SCHEMA, SUBJECT_WORD, SUPPORT, WHEN_EN, WHENS, _PRIVATE, ReportView, _Log, _serve, async_setup_report, known_private, log_lines, scrub,
)

PRODUCT = "han"
PRODUCT_NAME = "Cozify HAN"
AREAS = ("values", "price", "connection", "dashboard", "other")
AREA_EN = {"values": "wrong values", "price": "price and cost", "connection": "connection",
           "dashboard": "dashboard", "other": "other"}


# --- what goes into the report ---------------------------------------------------------------

def _sensors(hass: HomeAssistant, entry) -> dict:
    """Every sensor of this meter by what it is (never by its name), except the private ones."""
    prefix = f"{entry.entry_id}_"
    out: dict = {}
    for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if e.domain != "sensor" or not (e.unique_id or "").startswith(prefix):
            continue
        key = e.unique_id[len(prefix):]
        low = key.lower()                  # the meter's own keys mix cases: conf_ethIp
        if any(p in low for p in _PRIVATE) or low.endswith("ip") or key.startswith("nilm_"):
            continue
        state = hass.states.get(e.entity_id)
        if state is None:
            out[key] = None
            continue
        value = state.state[:60]
        unit = state.attributes.get("unit_of_measurement")
        out[key] = f"{value} {unit}" if unit and value not in ("unknown", "unavailable") else value
        if key == "data_source":
            out["stream"] = {k: state.attributes.get(k) for k in
                             ("stream_status", "stream_messages", "reconnects", "last_stream_message")}
            if state.attributes.get("last_error"):
                out["stream"]["last_error"] = scrub(str(state.attributes["last_error"])[:200], free=True,
                                                   hosts=known_private(hass)[0])
    return out


def _alarms(entry) -> dict | None:
    """The alarms' state as numbers and levels only: what a report about a false or missing alarm needs."""
    runtime = getattr(getattr(entry, "runtime_data", None), "alarms", None)
    alarms = getattr(runtime, "alarms", None)
    if alarms is None:
        return None
    return {"fuse_level": alarms.fuse_level, "fuse_a": alarms.fuse_a, "phase_a": round(alarms.phase_a, 1),
            "fuse_percent": round(alarms.fuse_ratio * 100), "effect_level": alarms.effect_level,
            "window_average_w": round(alarms.window_avg_w), "projected_w": round(alarms.projected_w),
            "limit_w": round(alarms.limit_w), "periods": int(alarms.periods), "month_peak_w": round(alarms.peak_w),
            "own_limit": alarms.effect_limit_w > 0, "warning_at_percent": alarms.warn_pct}


def _options(options) -> dict:
    out: dict = {}
    for key, value in dict(options).items():
        if key in ("described", "household_models", "household_heating", "household_appliances"):
            continue                    # left from appliance learning, which is no longer here
        if any(p in key for p in _PRIVATE):
            out[key] = len(value) if isinstance(value, (list, dict, str)) else bool(value)
        elif isinstance(value, (bool, int, float)) or value is None:
            out[key] = value
        elif isinstance(value, str):
            out[key] = value[:40]
        else:
            out[key] = len(value) if hasattr(value, "__len__") else str(type(value).__name__)
    return out


async def async_build(hass: HomeAssistant, entry, area: str, when: str, text: str) -> dict:
    """The mail and the file for one report: {subject, body, mailto, file_url, fits}."""
    from homeassistant.components.http.auth import async_sign_path
    from homeassistant.const import __version__ as ha_version
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, DOMAIN)
    version = str(integration.version)
    base = {
        "schema": SCHEMA, "product": PRODUCT, "kind": "problem",
        "integration": {"domain": DOMAIN, "name": integration.name, "version": version},
        "ha": {"version": ha_version, "language": hass.config.language,
               "time_zone": hass.config.time_zone, "currency": hass.config.currency},
        "report": {"area": area, "when": when, "made": dt_util.utcnow().isoformat(timespec="seconds"),
                   "text": text},
    }
    log = log_lines(hass)              # the house's, the devices' and the areas' names and the hosts masked too
    issues = sorted({i.translation_key or i.issue_id.split("_")[0]
                     for (domain, _), i in ir.async_get(hass).issues.items() if domain == DOMAIN and i.active})
    common = {"meter": _sensors(hass, entry), "options": _options(entry.options), "issues": issues, "log": log,
              "meters_configured": len(entries(hass, KIND_HAN)), "alarms": _alarms(entry)}

    async def data(limit: int) -> dict:
        return json.loads(scrub(json.dumps({**base, "data": common}, ensure_ascii=False, default=str)))

    area_en = AREA_EN.get(area, area)
    subject = f"{PRODUCT_NAME} {SUBJECT_WORD}: {area_en} ({version})"
    head = (f"{integration.name} {version} · Home Assistant {base['ha']['version']} · {hass.config.language}\n"
            f"Problem: {area_en}\nWhen: {WHEN_EN.get(when, when)}\n\nWhat happened:\n{text.strip() or '-'}\n")
    # Everything in the mail is plain text the user can read. What does not fit in a mail link is left
    # out of the mail and is in the file, which is plain text too.
    full = await data(EVENTS_FILE)
    told = "\n" + summary(full)
    more = "\nMore is in the report file from the same page; attach it if you can.\n"
    file_text = (head + told + details(full, EVENTS_FILE, True)
                 + "\nAll the data once more, as JSON for the developer:\n\n" + encode(full) + "\n")
    body = head + told + more
    for events, extra in EVENTS_MAIL:
        candidate = head + told + details(full, events, extra) + more
        if len(mailto(subject, candidate)) <= MAILTO_MAX:
            body = candidate
            break
    fits = True                         # the mail is always complete in itself; the file only adds detail
    token = secrets.token_urlsafe(16)
    reports = hass.data.setdefault(DOMAIN, {}).setdefault("reports", {})
    while len(reports) >= 5:
        reports.pop(next(iter(reports)))
    stamp = dt_util.now().strftime("%Y%m%d-%H%M")
    reports[token] = (f"cozify-han-report-{stamp}.txt", f"Subject: {subject}\nTo: {SUPPORT}\n\n{file_text}")
    path = ReportView.url.format(token=token)
    file_url = async_sign_path(hass, path, LINK_VALID) if _serve(hass) else ""
    return {"subject": subject, "body": body, "mailto": mailto(subject, body), "fits": fits,
            "file_url": file_url, "report": full}


def summary(report: dict) -> str:
    """The main things in the report as text anyone can read: the user before sending, support in the ticket."""
    d = report.get("data") or {}
    meter = d.get("meter") or {}
    stream = meter.get("stream") or {}
    lines = ["Summary of the data:"]

    def add(label: str, *parts) -> None:
        got = [str(p) for p in parts if p not in (None, "", [], {})]
        if got:
            lines.append(f"{label}: {', '.join(got)}")

    add("Meter", meter.get("conf_v") and f"firmware {meter['conf_v']}", meter.get("conf_channel"),
        meter.get("conf_fuse") and f"fuse {meter['conf_fuse']}", meter.get("conf_online") and f"cloud {meter['conf_online']}")
    add("Readings", meter.get("data_source"), stream.get("stream_status"),
        stream.get("reconnects") is not None and f"{stream.get('reconnects')} reconnects",
        stream.get("last_error") and f"last error: {stream['last_error']}")
    add("Now", meter.get("pi_0"), meter.get("price_total"), meter.get("cost_today") and f"cost today {meter['cost_today']}")
    al = d.get("alarms") or {}
    add("Alarms", al and f"fuse {al.get('fuse_level')} ({al.get('fuse_percent')} % of {al.get('fuse_a')} A)",
        al and f"effect {al.get('effect_level')} (window {al.get('window_average_w')} W of {al.get('limit_w')} W,"
               f" month peak {al.get('month_peak_w')} W)")
    add("Meters set up", d.get("meters_configured"))
    add("Open issues", *(d.get("issues") or []))
    log = d.get("log") or []
    if log:
        lines.append(f"Warnings and errors since start ({len(log)}), the latest:")
        lines.extend("  " + line[:120] for line in log[-2:])
    return "\n".join(lines) + "\n"


def details(report: dict, events: int, extra: bool) -> str:
    """More of the report as plain text: the settings (a Cozify HAN entry has no events of its own)."""
    d = report.get("data") or {}
    out: list[str] = []
    if extra:
        opts = d.get("options") or {}
        if opts:
            out.append("Settings: " + ", ".join(f"{k}={v}" for k, v in sorted(opts.items())))
    return ("\n" + "\n".join(out) + "\n") if out else ""


def encode(report: dict) -> str:
    """The whole report as JSON between two marker lines: readable, and a tool can find it."""
    return "\n".join([BEGIN, json.dumps(report, ensure_ascii=False, indent=1, default=str), END])


def decode(text: str) -> dict:
    """The report in a saved file or mail, also when the mail app quoted it ("> ") or used CRLF.

    From 1.1.0 the data between the markers is plain JSON. Earlier reports had it packed
    (base64 of zlib); those are still read.
    """
    lines = [re.sub(r"^(?:>\s?)+", "", ln) for ln in text.replace("\r", "").split("\n")]
    marks = [ln.strip() for ln in lines]
    start, end = marks.index(BEGIN), marks.index(END)
    inner = lines[start + 1:end]
    if "".join(inner).lstrip().startswith("{"):
        return json.loads("\n".join(inner))
    packed = "".join(ln.strip() for ln in inner).replace("-", "+").replace("_", "/")
    return json.loads(zlib.decompress(base64.b64decode(packed)).decode("utf-8"))


def mailto(subject: str, body: str) -> str:
    return f"mailto:{SUPPORT}?subject={quote(subject, safe='')}&body={quote(body, safe='')}"
