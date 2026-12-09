"""A problem report the user sends from their own mail app.

Home Assistant cannot send mail. The integration prepares a finished mail instead: the user's own words on top,
and below them what is needed to find the fault, as plain text anyone can read. Nothing is sent by the integration,
and the user sees everything that is sent.

The layout is the shared standard (docs/PROBLEM_REPORT_STANDARD.md): a head, "Summary of the data:" and as many
details as fit in a mail link; the report file has all of it and ends with the whole report as JSON between the
BEGIN and END lines. What is special to a hub: the hub's ID is sent on purpose (the first line and ``data.hub_id``),
so that support can find the hub; every other id, address, key and every name is replaced by a placeholder
(``device 3``, ``room 1``) or left out.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
import json
import re
import secrets
import time
from types import SimpleNamespace
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from ..problem_report import (  # noqa: F401 - the kinds' reports share these
    BEGIN, END, FILES_KEPT, LINK_VALID, LOG_LINES, MAILTO_MAX, PROBLEM_REPORT, SCHEMA, SUBJECT_WORD, SUPPORT, WHEN_EN,
    WHENS, ReportView, _is_version, _Log, _serve, async_setup_report, encode, known_private, mailto, scrub,
)
from .api import token_expiry
from .const import (
    CONF_CLOUD_TOKEN, CONF_EMAIL, CONF_HUB_HOST, CONF_HUB_ID, CONF_HUB_NAME, CONF_HUB_TOKEN, DOMAIN,
)
from .diagnostics import NEW_FAMILY_CAPS, Anonymizer
from .readonly import is_read_only

PRODUCT = "hub"
PRODUCT_NAME = "Cozify HUB"
AREAS = ("devices", "new_device", "rules", "scenes", "values", "connection", "dashboard", "other")
AREA_EN = {"devices": "devices", "new_device": "new device type", "rules": "rules", "scenes": "scenes",
           "values": "wrong values", "connection": "connection", "dashboard": "dashboard", "other": "other"}

# Where the device families built from the API documentation (curtains, valves, ventilation, air conditioners,
# setpoints, values) matter most: their raw state and mode_capabilities are reported, and they come first.
FAMILY_AREAS = ("devices", "new_device")
# Where the devices are listed in the mail (the file lists them for every area).
DEVICE_AREAS = ("devices", "values", "other")
SUMMARY_LOG = 5                          # the newest log lines, in the summary
SUMMARY_LINE = 110                       # a log line in the summary is cut to this
DETAIL_LINE = 200                        # a log line in the details
UNREACHABLE_SHOWN = 6                    # unreachable devices named in the summary; the rest are counted
# What the mail tries, in order, until the link fits: (devices listed, rules and scenes listed, older log lines)
MAIL_STEPS = ((60, True, 35), (30, True, 15), (15, True, 0), (8, False, 0), (0, False, 0))

# Keys of a device state that say who or where the user is are dropped.
_PRIVATE_KEY = re.compile(r"mac(?!hine)|serial|ssid|wifi|host|token|e-?mail|passw|secret|ipaddr|ip_addr|ipv4|address|"
                          r"^ip$|uuid|hub_?key|(?:^|_)name$|label", re.IGNORECASE)
_TOKEN = re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*")


class Cleaner:
    """Takes everything private out of a text or a structure before it goes in the report.

    The hub's own private values (its id, address, keys, the account's mail address, the entry's titles) are replaced
    exactly, every name of a device, room, scene, rule or the hub by the Anonymizer of the diagnostics (short names
    as whole words), and what is left by the shared patterns (addresses, MAC addresses, mail addresses, serial
    numbers, entity ids) and by the names and hosts Home Assistant knows (``known_private``).
    """

    def __init__(self, hass: HomeAssistant, entry, anon: Anonymizer) -> None:
        self.anon = anon
        self.hosts, self.names = known_private(hass)
        own = {entry.title, entry.unique_id, *(entry.data.get(k) for k in (
            CONF_HUB_ID, CONF_HUB_TOKEN, CONF_CLOUD_TOKEN, CONF_EMAIL, CONF_HUB_HOST, CONF_HUB_NAME))}
        # short values would damage ordinary words; the patterns catch what they can
        self._exact = sorted((v for v in own if isinstance(v, str) and len(v.strip()) >= 6), key=len, reverse=True)

    def text(self, value: str, free: bool = True) -> str:
        for secret in self._exact:
            value = value.replace(secret, "<private>")
        value = _TOKEN.sub("<token>", self.anon.scrub(value))
        return scrub(value, free=free, hosts=self.hosts, names=self.names)

    def deep(self, value: Any, key: Any = None) -> Any:
        """A copy with private keys dropped and every text cleaned (a version under a version key is kept)."""
        if isinstance(value, Mapping):
            return {scrub(k, free=True) if isinstance(k, str) else k: self.deep(v, k) for k, v in value.items()
                    if not (isinstance(k, str) and _PRIVATE_KEY.search(k))}
        if isinstance(value, (list, tuple, set)):
            return [self.deep(v, key) for v in value]
        if isinstance(value, str):
            return self.text(value, free=False) if _is_version(key, value) else self.text(value)
        return value


# --- what goes into the report ---------------------------------------------------------------

def _runtime(entry):
    """The coordinator, or a stand-in with nothing in it while the hub is not connected."""
    c = getattr(entry, "runtime_data", None)
    if c is not None:
        return c
    return SimpleNamespace(devices={}, rooms={}, scenes={}, rules={}, han_links={}, api=None,
                           capabilities=lambda device_id: [])


def _options(options: Mapping[str, Any]) -> dict[str, Any]:
    """The settings: what is on or off as it is, lists as counts, addresses and the like as "set"."""
    out: dict[str, Any] = {}
    for key, value in dict(options).items():
        if _PRIVATE_KEY.search(key):
            out[key] = bool(value) if not isinstance(value, (list, tuple, set, dict)) else len(value)
        elif isinstance(value, (list, tuple, set, dict)):
            out[key] = len(value)
        elif isinstance(value, (bool, int, float)) or value is None:
            out[key] = value
        else:
            out[key] = str(value)[:40]
    return out


def _days_left(token: str | None) -> int | None:
    exp = token_expiry(token or "")
    return None if exp is None else round((exp.timestamp() - time.time()) / 86400)


def _iso(ms: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(ms) / 1000, UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def problem_data(hass: HomeAssistant, entry, area: str, clean: Cleaner, anon: Anonymizer) -> dict[str, Any]:
    """The ``data`` of a problem report, named by what things are (never by entity id) and not yet cleaned.
    The hub's ID is not in it: it is added after the cleaning, on purpose."""
    c = _runtime(entry)
    loaded = getattr(entry, "runtime_data", None) is not None
    api = c.api
    devices, unreachable, types = [], [], {}
    for dev_id in sorted(c.devices, key=anon.id):
        dev = c.devices[dev_id]
        state = dev.get("state") or {}
        caps = sorted(c.capabilities(dev_id))
        room_raw = dev.get("room")
        room_id = (room_raw[0] if room_raw else None) if isinstance(room_raw, list) else room_raw
        item: dict[str, Any] = {
            "ref": anon.label(dev_id), "type": dev.get("type"), "manufacturer": dev.get("manufacturer"),
            "model": dev.get("model"), "room": anon.label(room_id) if room_id in c.rooms else None,
            "capabilities": caps, "reachable": bool(state.get("reachable", True)),
            "last_seen": _iso(state.get("lastSeen")),
            "new_family": bool(set(caps) & NEW_FAMILY_CAPS),
            "state": {k: v for k, v in state.items() if k not in ("reachable", "lastSeen")},
        }
        if item["new_family"] and dev.get("mode_capabilities") is not None:
            item["mode_capabilities"] = dev["mode_capabilities"]
        devices.append(item)
        types[str(dev.get("type"))] = types.get(str(dev.get("type")), 0) + 1
        if not item["reachable"]:
            unreachable.append({k: item[k] for k in ("ref", "type", "manufacturer", "model", "last_seen")})
    error = getattr(c, "last_exception", None) if loaded and not getattr(c, "last_update_success", True) else None
    return {
        "loaded": loaded,
        "hub_firmware": api.hub_version if loaded else None,
        "connection": ("local" if api.is_local else "cloud") if loaded else None,
        "access": "read-only" if is_read_only(entry) else "full",
        "last_update_ok": getattr(c, "last_update_success", None) if loaded else None,
        "last_error": str(error)[:300] if error else None,
        "credentials_days_left": {"hub": _days_left(entry.data.get(CONF_HUB_TOKEN)),
                                  "cloud": _days_left(entry.data.get(CONF_CLOUD_TOKEN))},
        "counts": {"devices": len(c.devices), "rooms": len(c.rooms), "scenes": len(c.scenes),
                   "rules": len(c.rules), "han_links": len(getattr(c, "han_links", {}) or {})},
        "device_types": dict(sorted(types.items())),
        "unreachable_devices": unreachable,
        "options": _options(entry.options),
        "issues": sorted({i.translation_key or i.issue_id.split("_")[0]
                          for (domain, _), i in ir.async_get(hass).issues.items() if domain == DOMAIN and i.active}),
        "log": _log(hass, clean),
        "devices": devices,
        "rules": [{"ref": anon.label(k), "type": (c.rules[k].get("config") or {}).get("configType"),
                   "on": bool(c.rules[k].get("is_on"))} for k in sorted(c.rules, key=anon.id)],
        "scenes": [{"ref": anon.label(k)} for k in sorted(c.scenes, key=anon.id)],
    }


def _log(hass: HomeAssistant, clean: Cleaner) -> list[str]:
    """The kept warnings, oldest first, cleaned (the names the hub gave included)."""
    handler = hass.data.get(DOMAIN, {}).get("report_log")
    return [clean.text(line) for line in (handler.lines if handler else ())]


async def async_build(hass: HomeAssistant, entry, area: str, when: str, text: str) -> dict:
    """The mail and the file for one report: {subject, body, mailto, file_url, fits, report}."""
    from homeassistant.components.http.auth import async_sign_path
    from homeassistant.const import __version__ as ha_version
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, DOMAIN)
    version = str(integration.version)
    c = _runtime(entry)
    anon = Anonymizer(c)
    clean = Cleaner(hass, entry, anon)
    hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id
    report = clean.deep({
        "schema": SCHEMA, "product": PRODUCT, "kind": "problem",
        "integration": {"domain": DOMAIN, "name": integration.name, "version": version},
        "ha": {"version": ha_version, "language": hass.config.language,
               "time_zone": hass.config.time_zone, "currency": hass.config.currency},
        "report": {"area": area, "when": when, "made": dt_util.utcnow().isoformat(timespec="seconds"), "text": text},
        "data": problem_data(hass, entry, area, clean, anon),
    })
    # the one id that is sent, on purpose: support finds the hub by it (put in after the cleaning, which masks ids)
    report["data"] = {"hub_id": hub_id, **report["data"]}

    area_en = AREA_EN.get(area, area)
    subject = f"{PRODUCT_NAME} {SUBJECT_WORD}: {area_en} ({version})"
    head = (f"{integration.name} {version} · Home Assistant {ha_version} · {hass.config.language}"
            f" · Hub ID {hub_id or 'unknown'}\n"
            f"Problem: {area_en}\nWhen: {WHEN_EN.get(when, when)}\n\nWhat happened:\n{text.strip() or '-'}\n")
    told = "\n" + summary(report)
    more = "\nMore is in the report file from the same page; attach it if you can.\n"
    file_text = (head + told + details(report, "devices", 10**6, True, 10**6)
                 + "\nAll the data once more, as JSON for the developer:\n\n" + encode(report) + "\n")
    body = head + told + more
    for devices, lists, older in MAIL_STEPS:
        candidate = head + told + details(report, area, devices, lists, older) + more
        body = candidate
        if len(mailto(subject, candidate)) <= MAILTO_MAX:
            break
    token = secrets.token_urlsafe(16)
    reports = hass.data.setdefault(DOMAIN, {}).setdefault("reports", {})
    while len(reports) >= FILES_KEPT:
        reports.pop(next(iter(reports)))
    stamp = dt_util.now().strftime("%Y%m%d-%H%M")
    reports[token] = (f"cozify-hub-report-{stamp}.txt", f"Subject: {subject}\nTo: {SUPPORT}\n\n{file_text}")
    file_url = async_sign_path(hass, ReportView.url.format(token=token), LINK_VALID) if _serve(hass) else ""
    link = mailto(subject, body)
    return {"subject": subject, "body": body, "mailto": link, "fits": len(link) <= MAILTO_MAX,
            "file_url": file_url, "report": report}


# --- the text of the mail and the file -----------------------------------------------------------

def _short(line: str, limit: int) -> str:
    line = " ".join(line.split())
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "…"


def _what(dev: Mapping[str, Any]) -> str:
    made = " ".join(str(x) for x in (dev.get("manufacturer"), dev.get("model")) if x)
    return ", ".join(str(x) for x in (dev.get("type"), made) if x)


def _value(value: Any) -> str:
    """A value on one line: words as they are, anything with spaces or punctuation quoted, structures compact."""
    if isinstance(value, str):
        return value if value and not re.search(r"[\s,=\"]", value) else json.dumps(value, ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def summary(report: dict) -> str:
    """The main things in the report as text anyone can read: the user before sending, support in the ticket."""
    d = report.get("data") or {}
    counts = d.get("counts") or {}
    lines = ["Summary of the data:"]

    def add(label: str, *parts) -> None:
        got = [str(p) for p in parts if p not in (None, "", [], {}, False)]
        if got:
            lines.append(f"{label}: {', '.join(got)}")

    add("Hub", d.get("hub_firmware") and f"firmware {d['hub_firmware']}", d.get("connection"),
        d.get("access") and f"{d['access']} access", d.get("loaded") is False and "not connected",
        d.get("last_update_ok") is False and "last poll failed",
        d.get("last_error") and f"last error: {_short(d['last_error'], 120)}")
    days = d.get("credentials_days_left") or {}
    add("Credentials", days.get("hub") is not None and f"hub key {days['hub']} days left",
        days.get("cloud") is not None and f"cloud token {days['cloud']} days left")
    types = ", ".join(f"{n} {t}" for t, n in (d.get("device_types") or {}).items())
    add("Devices", counts.get("devices") is not None and f"{counts.get('devices')} ({types})" if types
        else counts.get("devices"))
    gone = d.get("unreachable_devices") or []
    named = [f"{u.get("ref")} ({_what(u)})" for u in gone[:UNREACHABLE_SHOWN]]
    if len(gone) > UNREACHABLE_SHOWN:
        named.append(f"{len(gone) - UNREACHABLE_SHOWN} more")
    add("Unreachable devices", *(named or ["none"]) if counts.get("devices") else [])
    add("Rooms, scenes, rules", f"{counts.get('rooms', 0)}, {counts.get('scenes', 0)}, {counts.get('rules', 0)}")
    add("Open issues", *(d.get("issues") or []))
    log = d.get("log") or []
    if log:
        lines.append(f"Warnings and errors since start ({len(log)}), the newest first:")
        lines.extend("  " + _short(line, SUMMARY_LINE) for line in reversed(log[-SUMMARY_LOG:]))
    return "\n".join(lines) + "\n"


def details(report: dict, area: str, devices: int, lists: bool, older: int) -> str:
    """More of the report as plain text: the settings, rules and scenes, the devices and the older log lines.
    devices, older: how many of each are written; lists: the settings, rules and scenes."""
    d = report.get("data") or {}
    out: list[str] = []
    if lists:
        opts = d.get("options") or {}
        if opts:
            out.append("Settings: " + ", ".join(f"{k}={v}" for k, v in sorted(opts.items())))
        if d.get("rules"):
            out.append("Rules: " + "; ".join(
                f"{r.get("ref")} ({r.get('type')}, {'on' if r.get('on') else 'off'})" for r in d["rules"]))
        if d.get("scenes"):
            out.append("Scenes: " + "; ".join(str(s.get("ref")) for s in d["scenes"]))
    shown = _devices_for(d, area, devices)
    if shown:
        out.append(f"Devices ({len(shown)} of {len(d.get('devices') or [])}):")
        for dev in shown:
            state = " ".join(f"{k}={_value(v)}" for k, v in {**dev.get("state", {}),
                             **({"mode_capabilities": dev["mode_capabilities"]} if "mode_capabilities" in dev else {})
                             }.items())
            out.append(f"  {dev.get("ref")} ({_what(dev)}{', not reachable' if not dev.get('reachable') else ''})"
                       + (f": {state}" if state else ""))
    log = list(reversed(d.get("log") or []))[SUMMARY_LOG:][:older]
    if log:
        out.append("Older warnings and errors (newest first):")
        out.extend("  " + _short(line, DETAIL_LINE) for line in log)
    left = _left_out(d, area, devices, lists, older, len(shown), len(log))
    if left:
        out.append("Not in this mail (they are in the report file): " + ", ".join(left))
    return ("\n" + "\n".join(out) + "\n") if out else ""


def _devices_for(d: Mapping[str, Any], area: str, limit: int) -> list[dict[str, Any]]:
    """The devices to list: all for the areas that are about devices, the new families for a new device type;
    for the families' areas those come first."""
    devices = [x for x in d.get("devices") or [] if x.get("reachable", True) or area in DEVICE_AREAS]
    if area == "new_device":
        devices = [x for x in devices if x.get("new_family")]
    elif area in FAMILY_AREAS:
        devices = sorted(devices, key=lambda x: not x.get("new_family"))
    elif area not in DEVICE_AREAS:
        return []
    return devices[:limit]


def _left_out(d: Mapping[str, Any], area: str, devices: int, lists: bool, older: int, n_dev: int, n_log: int) -> list[str]:
    left = []
    all_dev = len(_devices_for(d, area, 10**6))
    if all_dev > n_dev:
        left.append(f"{all_dev - n_dev} devices")
    more_log = max(0, len(d.get("log") or []) - SUMMARY_LOG - n_log)
    if more_log:
        left.append(f"{more_log} log lines")
    if not lists and (d.get("options") or d.get("rules") or d.get("scenes")):
        left.append("settings, rules and scenes")
    return left
