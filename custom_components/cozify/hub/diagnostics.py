"""Anonymised diagnostics of a Cozify HUB entry (the hub branch of ../diagnostics.py).

Nothing that says who or where the user is leaves here: the account, the keys, the address, the hub's id and
every name (devices, rooms, scenes, rules, the hub) are replaced by stable placeholders, which are the same in
every download of the same installation (numbered by the sorted ids of the hub). The problem report
(report.py) uses the same Anonymizer.
"""
from __future__ import annotations

import re
from typing import Any

from homeassistant.components.diagnostics import async_redact_data

from . import controls, spec
from .api import token_expiry
from .const import CONF_CLOUD_TOKEN, CONF_EMAIL, CONF_HUB_HOST, CONF_HUB_ID, CONF_HUB_NAME, CONF_HUB_TOKEN

TO_REDACT = {CONF_CLOUD_TOKEN, CONF_HUB_TOKEN, CONF_EMAIL, CONF_HUB_HOST, CONF_HUB_NAME, CONF_HUB_ID,
             "email", "hub_port", "client_id"}

# Capabilities of the device families built from the API documentation and not yet verified on real devices
# (curtains, valves, ventilation, air conditioners, setpoints, values): their raw state is wanted when a new
# type is reported.
NEW_FAMILY_CAPS = frozenset(controls.DEDICATED_CAPS | {d.cap for d in controls.CONTROL_DEFS})


class Anonymizer:
    """Stable placeholders for ids and user-written names (devices, rooms, scenes, rules and the hub).

    The numbering follows the sorted original ids. The originals never reach the output: ``scrub`` replaces every
    name found in a text (a log line, a state value) by ``[name]``.
    """

    def __init__(self, c) -> None:
        self._ids: dict[str, str] = {}
        names: set[Any] = set()
        for prefix, label, store in (("dev", "device", c.devices), ("room", "room", c.rooms),
                                     ("scene", "scene", c.scenes), ("rule", "rule", c.rules)):
            for n, key in enumerate(sorted(store), 1):
                self._ids[key] = f"{prefix}-{n}"
                self._ids[f"label:{key}"] = f"{label} {n}"
        for store in (c.devices, c.rooms, c.scenes):
            names |= {item.get("name") for item in store.values()}
        names |= {(rule.get("config") or {}).get("name") for rule in c.rules.values()}
        info = getattr(getattr(c, "api", None), "hub_info", None) or {}
        names |= {info.get("name"), getattr(getattr(c, "_entry", None), "title", None)}
        names = {n.strip() for n in names if isinstance(n, str)}
        # Long names are replaced wherever they occur; short ones (3 or 4 characters, such as a room called "Hall")
        # only as whole words, so that they cannot damage values such as "heat". Shorter ones are left.
        self._long = sorted((n for n in names if len(n) >= 5), key=len, reverse=True)
        short = sorted((n for n in names if 3 <= len(n) < 5), key=len, reverse=True)
        self._short = (re.compile(r"(?<!\w)(?:" + "|".join(re.escape(n) for n in short) + r")(?!\w)", re.IGNORECASE)
                       if short else None)

    def id(self, key: str | None) -> str:
        return self._ids.get(key or "", "unknown")

    def label(self, key: str | None) -> str:
        """``device 3``, ``room 1``: what the thing is called in a report."""
        return self._ids.get(f"label:{key}", "unknown")

    def scrub(self, value: Any) -> Any:
        """A copy of a raw value with every user-written name found in a string replaced."""
        if isinstance(value, dict):
            return {k: self.scrub(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.scrub(v) for v in value]
        if isinstance(value, str):
            for name in self._long:
                value = value.replace(name, "[name]")
            if self._short is not None:
                value = self._short.sub("[name]", value)
        return value


def expiry(token: str | None) -> str | None:
    """ISO time a token expires ("no expiry claim" when it has none, None without a token), never the token."""
    if not token:
        return None
    exp = token_expiry(token)
    return exp.isoformat() if exp else "no expiry claim"


def new_family_devices(c, anon: Anonymizer) -> list[dict[str, Any]]:
    """The devices of the families built from the API documentation with their raw state, anonymised."""
    out = []
    for dev_id, dev in sorted(c.devices.items(), key=lambda kv: anon.id(kv[0])):
        caps = c.capabilities(dev_id)
        if not set(caps) & NEW_FAMILY_CAPS:
            continue
        room_id = next(iter(dev.get("room") or []), None) if isinstance(dev.get("room"), list) else dev.get("room")
        item = {"label": anon.label(dev_id), "id": anon.id(dev_id),
                "room": anon.label(room_id) if room_id in c.rooms else None,
                "manufacturer": dev.get("manufacturer"), "model": dev.get("model"), "type": dev.get("type"),
                "capabilities": sorted(caps), "state": anon.scrub(dev.get("state") or {})}
        if dev.get("mode_capabilities") is not None:
            item["mode_capabilities"] = anon.scrub(dev["mode_capabilities"])
        out.append(item)
    return out


def hub_diagnostics(entry) -> dict[str, Any]:
    """The hub part of the diagnostics of an entry (the caller adds the integration and masks what is left)."""
    from ..energy.report import _options as learning_options

    c = getattr(entry, "runtime_data", None)
    options = dict(entry.options)
    # the appliance learning of each meter (energy/learning.py): as a learning's problem report has it, without the
    # appliances described, the rooms or the meter's id
    meters = options.pop("meters", None) or {}
    out: dict[str, Any] = {"data": async_redact_data(dict(entry.data), TO_REDACT),
                           "options": async_redact_data(options, TO_REDACT)}
    if meters:
        out["options"]["meters"] = [learning_options(m or {}) for m in meters.values()]
    if c is None:
        return out
    anon = Anonymizer(c)
    unknown: dict[str, int] = {}
    unsupported: dict[str, list[str]] = {}
    for dev_id, dev in c.devices.items():
        caps = set(c.capabilities(dev_id))
        for cap in caps:
            if not spec.is_known_capability(cap):
                unknown[cap] = unknown.get(cap, 0) + 1
        if caps & {"RECORD_VIDEO", "PLAY", "PAUSE"}:
            unsupported.setdefault(str(dev.get("type")), []).append(anon.label(dev_id))
    out |= {
        "hub": {"version": c.api.hub_version, "features": c.api.features, "local": c.api.is_local,
                "read_only": c.api.read_only},
        "spec_revision": spec.docs_revision(),
        # when the credentials expire, never the credentials
        "auth": {"cloud_token_expires": expiry(entry.data.get(CONF_CLOUD_TOKEN)),
                 "hub_key_expires": expiry(entry.data.get(CONF_HUB_TOKEN))},
        "counts": {"devices": len(c.devices), "rules": len(c.rules), "scenes": len(c.scenes),
                   "rooms": len(c.rooms), "han_links": len(c.han_links)},
        "last_update_success": c.last_update_success,
        "capabilities_not_in_spec": unknown,
        "device_types_without_dedicated_platform": unsupported,
        "devices": {anon.id(k): {"type": v.get("type"), "model": v.get("model"), "capabilities": c.capabilities(k),
                                 "state_keys": sorted((v.get("state") or {}).keys())}
                    for k, v in sorted(c.devices.items(), key=lambda kv: anon.id(kv[0]))},
        "new_family_devices": new_family_devices(c, anon),
    }
    return out
