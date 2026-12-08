"""The problem report's common parts: what it may contain, how it is masked, and the file view.

Every kind of entry that offers "Report a problem" (han/report.py, energy/report.py) builds its own report in
the shared format (docs/PROBLEM_REPORT_STANDARD.md); the warnings kept since start and the signed file link
are one for the whole integration.
"""
from __future__ import annotations

import base64
from collections import deque
from datetime import timedelta
import json
import logging
import re
from urllib.parse import quote
import zlib

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN

# One switch turns the whole feature off for a build that must not offer it.
PROBLEM_REPORT = True

SCHEMA = 1
SUPPORT = "support@cozify.fi"
SUBJECT_WORD = "HomeAssistant"          # in every subject: how support finds these reports
BEGIN = "-----BEGIN COZIFY HOMEASSISTANT REPORT-----"
END = "-----END COZIFY HOMEASSISTANT REPORT-----"
MAILTO_MAX = 6000                        # longer links are cut by some mail apps
LINK_VALID = timedelta(minutes=30)
FILES_KEPT = 5                           # report files kept for download at the same time
WHENS = {"hour": 3600, "today": None, "day": 86400, "week": 7 * 86400}
WHEN_EN = {"hour": "within the last hour", "today": "today", "day": "within the last 24 hours",
           "week": "within the last week"}
EVENTS_FILE = 2000                       # events in the file ...
EVENTS_MAIL = ((40, True), (25, True), (15, True), (8, True), (8, False), (0, False))   # (latest events, the other lists)            # ... and in the mail: as many as fit
LOG_LINES = 40

# Sensors and options that say who or where the user is are never read.
_PRIVATE = ("mac", "serial", "uuid", "ip_address", "ssid", "wifi", "host", "name", "token", "email", "area", "entit")
_SCRUB_TEXT = (                           # in free text only: a firmware version looks like an address
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
)
_SCRUB = (
    (re.compile(r"\b[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}\b"), "<uuid>"),
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "<mac>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<mail>"),
    (re.compile(r"\b(?:SN-)?[A-Z]\d{2}-\d{4}\b"), "<serial>"),
    (re.compile(r"\b(?:sensor|switch|binary_sensor|climate|select|text|button|update|light|fan|water_heater)"
                r"\.[a-z0-9_]+\b"), "<entity>"),
    (re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b"), "<id>"),
    (re.compile(r"\b[0-9a-f]{32}\b"), "<id>"),
)


# A host name is only known as one where the text says so: a generic dotted-word pattern would also take
# firmware versions, logger and file names. The configured hosts are masked by name (known_private).
_SCRUB_HOST = (
    (re.compile(r"(?i)\b(to\s+host\s+)[\w.-]*\w"), r"\1<host>"),            # aiohttp: Cannot connect to host x:80
    (re.compile(r"(?i)\b(host\s+)[\w.-]*\w(?=:\d)"), r"\1<host>"),
    (re.compile(r"(?i)\b(host\s*=\s*['\"]?)[\w.-]*\w"), r"\1<host>"),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)(?:[^/\s@]*@)?(?:\[[0-9a-f:.]+\]|[\w.-]+)"), r"\1<host>"),
    (re.compile(r"(?i)\b[\w-]+(?:\.[\w-]+)*\.local\b"), "<host>"),
)
# Names that are the product's own, never the user's: masking them would only hide what the line is about.
_GENERIC_NAMES = {"cozify", "cozify han", "cozify hub", "cozify energy", "home assistant"}
# Keys whose value is a firmware or software version: 1.0.1.17 looks like an address but is kept.
_VERSION_WORDS = {"v", "sw", "fw", "ver", "version", "firmware"}
_VERSION_VALUE = re.compile(r"[vV]?\d+(?:\.\d+){1,3}(?:[-+.]?[A-Za-z][\w.]*)?")


def _known(words, name: bool) -> re.Pattern | None:
    """A host whole (not a part of a longer host name), whatever its case; a name as a whole word in its own case,
    also after an underscore (Home Assistant names a coordinator cozify_<hub name>)."""
    words = sorted({w.strip() for w in words if isinstance(w, str) and w.strip()}, key=len, reverse=True)
    if not words:
        return None
    if name:
        return re.compile(r"(?<![^\W_])(?:" + "|".join(map(re.escape, words)) + r")(?![^\W_])")
    return re.compile(r"(?<![\w.-])(?:" + "|".join(map(re.escape, words)) + r")(?![\w-]|\.\w)", re.IGNORECASE)


def scrub(text: str, free: bool = False, hosts=(), names=()) -> str:
    """Mask what says who or where the user is. free: the text is a message, not data (addresses and host
    names are masked too). hosts, names: the configured hosts and the user's own names, masked first."""
    for words, label, name in ((hosts, "<host>", False), (names, "<name>", True)):
        pattern = _known(words, name)
        if pattern is not None:
            text = pattern.sub(label, text)
    for pattern, word in (*(_SCRUB_HOST + _SCRUB_TEXT if free else ()), *_SCRUB):
        text = pattern.sub(word, text)
    return text


def _is_version(key, value: str) -> bool:
    if not isinstance(key, str) or not _VERSION_VALUE.fullmatch(value.strip()):
        return False
    words = {w.lower() for w in re.split(r"[\W_]+|(?<=[a-z])(?=[A-Z])", key) if w}   # sw_version, swVersion, v
    return bool(words & _VERSION_WORDS) or "version" in key.lower()


def scrub_data(value, hosts=(), key=None):
    """scrub() for every text in a structure, keys too, except a version under a version key (sw_version, v)."""
    if isinstance(value, dict):
        return {(scrub(k, free=True, hosts=hosts) if isinstance(k, str) else k): scrub_data(v, hosts, k)
                for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [scrub_data(v, hosts, key) for v in value]
    if isinstance(value, str):
        return scrub(value) if _is_version(key, value) else scrub(value, free=True, hosts=hosts)
    return value


def known_private(hass: HomeAssistant) -> tuple[set[str], set[str]]:
    """The configured hosts, and the names the user gave: the entries' titles, the devices' and entities'
    names and their areas' names. For masking these in log lines and messages."""
    hosts: set[str] = set()
    names: set[str] = set()
    areas = set()
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    for entry in hass.config_entries.async_entries(DOMAIN):
        for key in ("host", "hub_host"):
            if isinstance(entry.data.get(key), str):
                hosts.add(entry.data[key])
        names |= {entry.title, entry.data.get("hub_name")}
        for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            names |= {device.name, device.name_by_user}
            areas.add(device.area_id)
        for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
            names.add(ent.name)
            areas.add(ent.area_id)
    area_reg = ar.async_get(hass)
    for area_id in areas - {None}:
        if (area := area_reg.async_get_area(area_id)) is not None:
            names.add(area.name)
    hosts = {h.strip() for h in hosts if h and h.strip()}
    names = {n.strip() for n in names if isinstance(n, str) and len(n.strip()) >= 3
             and n.strip().casefold() not in _GENERIC_NAMES}
    return hosts, names


def log_lines(hass: HomeAssistant) -> list[str]:
    """The kept warnings for a report: masked, the configured hosts and the user's own names too."""
    hosts, names = known_private(hass)
    return [scrub(line, free=True, hosts=hosts, names=names)
            for line in hass.data.get(DOMAIN, {}).get("report_log", _Log()).lines]


class _Log(logging.Handler):
    """The integration's own warnings and errors since start."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: deque = deque(maxlen=LOG_LINES)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            when = dt_util.utc_from_timestamp(record.created).strftime("%m-%d %H:%M:%S")
            self.lines.append(f"{when} {record.levelname} {record.name.rsplit('.', 1)[-1]}: {record.getMessage()[:300]}")
        except Exception:  # noqa: BLE001 - a log line must never break anything
            pass


def async_setup_report(hass: HomeAssistant) -> None:
    """Once per Home Assistant: keep the warnings, and serve the report file."""
    data = hass.data.setdefault(DOMAIN, {})
    if not PROBLEM_REPORT or "report_log" in data:
        return
    data["report_log"] = handler = _Log()
    logging.getLogger(__package__).addHandler(handler)
    data["reports"] = {}
    _serve(hass)


def _serve(hass: HomeAssistant) -> bool:
    """Register the file view once the web server is there (it may start after this integration)."""
    data = hass.data.setdefault(DOMAIN, {})
    if not data.get("report_view") and getattr(hass, "http", None) is not None:
        hass.http.register_view(ReportView())
        data["report_view"] = True
    return bool(data.get("report_view"))


class ReportView(HomeAssistantView):
    """The report as a file, behind a signed link that works for half an hour."""

    url = f"/api/{DOMAIN}/report/{{token}}"
    name = f"api:{DOMAIN}:report"
    requires_auth = True

    async def get(self, request: web.Request, token: str) -> web.Response:
        got = request.app["hass"].data.get(DOMAIN, {}).get("reports", {}).get(token)
        if got is None:
            return web.Response(status=404, text="This report is no longer kept. Make a new one.")
        filename, text = got
        return web.Response(text=text, content_type="text/plain", charset="utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# --- the report as text: the parts every kind writes the same way (docs/PROBLEM_REPORT_STANDARD.md) ---------

def mailto(subject: str, body: str) -> str:
    return f"mailto:{SUPPORT}?subject={quote(subject, safe='')}&body={quote(body, safe='')}"


def encode(report: dict) -> str:
    """The whole report as JSON between two marker lines: readable, and a tool can find it."""
    return "\n".join([BEGIN, json.dumps(report, ensure_ascii=False, indent=1, default=str), END])


def decode(text: str) -> dict:
    """The report in a saved file or mail, also when the mail app quoted it ("> ") or used CRLF.

    The data between the markers is plain JSON. Reports from early development builds had it packed (base64 of
    zlib); those are still read.
    """
    lines = [re.sub(r"^(?:>\s?)+", "", ln) for ln in text.replace("\r", "").split("\n")]
    marks = [ln.strip() for ln in lines]
    start, end = marks.index(BEGIN), marks.index(END)
    inner = lines[start + 1:end]
    if "".join(inner).lstrip().startswith("{"):
        return json.loads("\n".join(inner))
    packed = "".join(ln.strip() for ln in inner).replace("-", "+").replace("_", "/")
    return json.loads(zlib.decompress(base64.b64decode(packed)).decode("utf-8"))
