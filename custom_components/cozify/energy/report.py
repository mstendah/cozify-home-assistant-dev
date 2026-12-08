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
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .ai import AI_ENTITY
from .const import DOMAIN, SOURCE
from .library_sync import current
from .naming import runtime_of as nilm_for
from .source import watts

from ..problem_report import (  # noqa: F401 - the kinds' reports share these
    BEGIN, END, EVENTS_FILE, EVENTS_MAIL, LINK_VALID, LOG_LINES, MAILTO_MAX, PROBLEM_REPORT, SCHEMA, SUBJECT_WORD, SUPPORT, WHEN_EN, WHENS, _PRIVATE, ReportView, _Log, _serve, async_setup_report, known_private, log_lines, scrub,
)

PRODUCT = "energy"
PRODUCT_NAME = "Cozify Energy"
AREAS = ("appliances", "values", "price", "meter", "dashboard", "other")
AREA_EN = {"appliances": "appliance recognition", "values": "wrong values", "price": "price and cost",
           "meter": "meter readings", "dashboard": "dashboard", "other": "other"}


# --- what goes into the report ---------------------------------------------------------------

def _sensors(hass: HomeAssistant, entry) -> dict:
    """The house meter by what its sensors are (never by their names or entity ids)."""
    data = getattr(entry, "runtime_data", None)
    meter = getattr(data, "meter", None)
    out: dict = {"source": entry.data.get(SOURCE)}
    if meter is None:
        return out
    now = [watts(hass.states.get(e)) for e in meter.power]
    out["power_w"] = [round(v) if v is not None else None for v in now]
    if meter.export:
        out["export_w"] = [round(v) if v is not None else None for v in (watts(hass.states.get(e)) for e in meter.export)]
    rt = nilm_for(entry)
    if rt is not None:
        out.update(rt.meter_status())
        out["today_kwh"] = rt.today().get("total_kwh")
    return out


def _library(hass: HomeAssistant) -> dict | None:
    """The shared library as counts and words: on or off, how many entries are in use, how the last read went."""
    lib = current(hass)
    return lib.status() if lib is not None else None


def _options(options) -> dict:
    out: dict = {}
    for key, value in dict(options).items():
        if key in ("described", "household_models", "household_heating", "household_appliances"):
            continue                    # the household part has its own section
        if key == AI_ENTITY:
            out["ai_task"] = bool(value)           # whether one is set, never which
        elif any(p in key for p in _PRIVATE):
            out[key] = len(value) if isinstance(value, (list, dict, str)) else bool(value)
        elif isinstance(value, (bool, int, float)) or value is None:
            out[key] = value
        elif isinstance(value, str):
            out[key] = value[:40]
        else:
            out[key] = len(value) if hasattr(value, "__len__") else str(type(value).__name__)
    return out


def _learning(hass: HomeAssistant, entry, since: float, limit: int, alias, names: bool = True) -> dict | None:
    """Executor: appliance learning as it stands, and the events since a time."""
    from . import describe, household

    rt = nilm_for(entry)
    if rt is None:
        return None
    total, rows = rt.store.export_cycles(since, 0, 100000)
    rows = rows[-limit:] if limit else []
    cols = list(rt.store.EXPORT_COLS)
    li, si = cols.index("label"), cols.index("label_src")
    own = set(rt.appliances())
    others: dict[str, str] = {}

    def device(name):
        """A device or room in Home Assistant that is not one of the appliances: never by its name."""
        if name is None or name in own:
            return alias(name)
        return others.setdefault(name, f"device {len(others) + 1}")

    gi = cols.index("sig_id")
    sigs: dict[str, str] = {}

    def signature(sig):
        """A personal signature's id is made from the appliance's name ("p_sauna", "desc:sauna")."""
        if names or not isinstance(sig, str) or not sig.startswith(("p_", "desc:")):
            return sig
        return sigs.setdefault(sig, f"signature {len(sigs) + 1}")

    events = [[(device(v) if r[si] == "context" else alias(v)) if i == li else signature(v) if i == gi else v
               for i, v in enumerate(r)] for r in rows]
    by = rt.store.counts_by_source()
    today = rt.today()
    house = household.summary(entry.options)
    out = {
        "appliances": [{"name": alias(n), "category": c, "source": rt.source(n), "kwh_today": rt.energy_kwh(n)}
                       for n, c in rt.appliances().items()],
        "today": {k: today.get(k) for k in ("total_kwh", "known_kwh", "base_kwh", "unknown_kwh", "base_w")},
        "cycles_by_source": by,
        "events_since": round(since), "events_total": total, "event_columns": cols, "events": events,
        "measured": [{"name": device(m.name), "role": m.role, "watts": round(m.watts), "scale": round(m.scale(), 2),
                      "observations": m.n, "pulsed": m.pulsed, "mirror": m.mirror,
                      "twins": sum(1 for o in rt.meters.meters if o != m.entity_id and rt.meters.is_twin(m.entity_id, o))}
                     for m in rt.meters.meters.values() if m.peak > 0 or m.wh > 0],
        "hints": [{**{k: v for k, v in h.items() if k != "entity"}, "name": device(h["name"])} for h in rt.hint_rows()],
        "household": {"heating": house.get("heating"), "appliances": house.get("appliances"),
                      "known_models": house.get("known_models")},
        "followed": len(rt._kind), "unreliable": len(rt.engine.unreliable),
        "notes": scrub(str(rt.thermal_note), free=True),
    }
    if alias("x") == "x":               # names are sent: the user's own words about the appliances too
        out["household"]["models"] = house.get("models")
        out["described"] = describe.summary(entry.options.get(describe.DESCRIBED))
    else:
        out["notes"] = None             # the notes name the appliances
    return out


async def async_build(hass: HomeAssistant, entry, area: str, when: str, text: str, names: bool) -> dict:
    """The mail and the file for one report: {subject, body, mailto, file_url, fits}. entry: the learning."""
    from .learning import registered

    from homeassistant.components.http.auth import async_sign_path
    from homeassistant.const import __version__ as ha_version
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, DOMAIN)
    version = str(integration.version)
    now = dt_util.utcnow().timestamp()
    span = WHENS.get(when, 86400)
    since = dt_util.start_of_local_day().timestamp() if span is None else now - span
    seen: dict[str, str] = {}

    def alias(name):
        if names or name is None:
            return name
        return seen.setdefault(name, f"appliance {len(seen) + 1}")

    base = {
        "schema": SCHEMA, "product": PRODUCT, "kind": "problem",
        "integration": {"domain": DOMAIN, "name": integration.name, "version": version},
        "ha": {"version": ha_version, "language": hass.config.language,
               "time_zone": hass.config.time_zone, "currency": hass.config.currency},
        "report": {"area": area, "when": when, "made": dt_util.utcnow().isoformat(timespec="seconds"),
                   "names": names, "text": text},
    }
    log = log_lines(hass)              # the house's, the devices' and the areas' names and the hosts masked too
    issues = sorted({i.translation_key or i.issue_id.split("_")[0]
                     for (domain, _), i in ir.async_get(hass).issues.items() if domain == DOMAIN and i.active})
    common = {"meter": _sensors(hass, entry), "options": _options(entry.options), "issues": issues, "log": log,
              "meters_configured": len(registered(hass)), "shared_library": _library(hass)}

    async def data(limit: int) -> dict:
        learning = await hass.async_add_executor_job(_learning, hass, entry, since, limit, alias, names)
        return json.loads(scrub(json.dumps({**base, "data": {**common, "learning": learning}}, ensure_ascii=False,
                                           default=str)))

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
    reports[token] = (f"cozify-energy-report-{stamp}.txt", f"Subject: {subject}\nTo: {SUPPORT}\n\n{file_text}")
    path = ReportView.url.format(token=token)
    file_url = async_sign_path(hass, path, LINK_VALID) if _serve(hass) else ""
    return {"subject": subject, "body": body, "mailto": mailto(subject, body), "fits": fits,
            "file_url": file_url, "report": full}


def summary(report: dict) -> str:
    """The main things in the report as text anyone can read: the user before sending, support in the ticket."""
    d = report.get("data") or {}
    meter, learning = d.get("meter") or {}, d.get("learning") or {}
    lines = ["Summary of the data:"]

    def add(label: str, *parts) -> None:
        got = [str(p) for p in parts if p not in (None, "", [], {})]
        if got:
            lines.append(f"{label}: {', '.join(got)}")

    add("Meter", meter.get("source"), meter.get("phases") and f"{meter['phases']} phase(s)",
        meter.get("energy_counter") and "energy counter", meter.get("price") and "price")
    add("Readings", meter.get("samples") is not None and f"{meter.get('samples')} samples",
        meter.get("skipped") and f"{meter['skipped']} skipped (a value missing)")
    add("Now", meter.get("power_w") and f"{meter['power_w']} W")
    lib = d.get("shared_library") or {}
    if lib:
        add("Shared library", "read on" if lib.get("pull_on") else "read off", f"{lib.get('entries')} entries in use",
            lib.get("state"), None if lib.get("configured") else "no repository set")
    add("Meters set up", d.get("meters_configured"))
    if learning:
        today = learning.get("today") or {}
        add("Today", today.get("total_kwh") is not None and f"{today.get('total_kwh')} kWh",
            today.get("known_kwh") is not None and f"{today.get('known_kwh')} kWh identified",
            today.get("base_w") is not None and f"always on {today.get('base_w')} W")
        apps = learning.get("appliances") or []
        add(f"Appliances ({len(apps)})", *(f"{a.get('name')} [{a.get('source')}]" for a in apps[:12]),
            len(apps) > 12 and f"and {len(apps) - 12} more")
        house = learning.get("household") or {}
        add("Household", house.get("heating") and f"heating {house['heating']}", *(house.get("appliances") or []))
        add("Models", *(f"{k}: {v}" for k, v in (house.get("models") or {}).items()))
        by = learning.get("cycles_by_source") or {}
        count = lambda word: sum(v for k, v in by.items() if k.endswith("|" + word))  # noqa: E731
        add("Events", f"{len(learning.get('events') or [])} of {learning.get('events_total')} in the block",
            f"{count('labelled')} named by the user", f"{count('auto')} recognised", f"{count('new')} unknown")
    else:
        add("Appliance learning", "off")
    add("Open issues", *(d.get("issues") or []))
    log = d.get("log") or []
    if log:
        lines.append(f"Warnings and errors since start ({len(log)}), the latest:")
        lines.extend("  " + line[:120] for line in log[-2:])
    return "\n".join(lines) + "\n"


def details(report: dict, events: int, extra: bool) -> str:
    """More of the report as plain text: the lists behind the summary and the latest events, one per line."""
    d = report.get("data") or {}
    learning = d.get("learning") or {}
    out: list[str] = []
    if extra:
        opts = d.get("options") or {}
        if opts:
            out.append("Settings: " + ", ".join(f"{k}={v}" for k, v in sorted(opts.items())))
        measured = learning.get("measured") or []
        if measured:
            out.append("Measured devices: " + "; ".join(
                f"{m.get('name')} {m.get('role') or 'plug'} {m.get('watts')} W"
                + (f" x{m.get('scale')}" if m.get("scale") not in (None, 1, 1.0) else "")
                + (" same load as another" if m.get("twins") else "") for m in measured[:20]))
        hints = learning.get("hints") or []
        if hints:
            out.append("Hints: " + "; ".join(
                f"{h.get('name')} with {h.get('phases')}-phase {h.get('power_w')} W {h.get('count')} times" for h in hints[:10]))
        described = learning.get("described")
        if described:
            out.append("Described by the user: " + json.dumps(described, ensure_ascii=False)[:400])
    rows, cols = learning.get("events") or [], learning.get("event_columns") or []
    if events and rows and cols:
        try:
            from zoneinfo import ZoneInfo
            zone = ZoneInfo((report.get("ha") or {}).get("time_zone") or "UTC")
        except Exception:  # noqa: BLE001
            zone = None
        at = {name: cols.index(name) for name in cols}
        shown = rows[-events:]
        out.append(f"Latest events ({len(shown)} of {learning.get('events_total')}; start, length, phases, power, name, how it got the name):")
        for r in shown:
            try:
                from datetime import datetime, timezone
                start = datetime.fromtimestamp(float(r[at["start"]]), zone or timezone.utc)
                end = r[at["end"]]
                mins = f"{(float(end) - float(r[at['start']])) / 60:.1f} min" if end else "still on"
                p = [float(r[at[k]] or 0) for k in ("dp1", "dp2", "dp3")]
                top = max(abs(x) for x in p) or 1.0
                phases = "+".join(f"L{i + 1}" for i, x in enumerate(p) if abs(x) >= 0.25 * top)
                out.append(f"  {start:%m-%d %H:%M} {mins} {phases} {round(sum(p))} W "
                           f"{r[at['label']] or 'unknown'} ({r[at['label_src']] or '-'}, {r[at['status']]})")
            except (KeyError, TypeError, ValueError, IndexError):
                continue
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
