"""Diagnostics for every kind of entry, with nothing that says who or where the user is.

A Cozify HAN's come from han/diagnostics.py. A Cozify HUB's (hub/diagnostics.py) leave out the account, the keys,
the address and the hub's id and give every name a stable placeholder; appliance learning tells how its meter is read.
"""
from __future__ import annotations

import json
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN, KIND, KIND_ENERGY, KIND_HAN, KIND_HUB
from .problem_report import known_private, scrub_data


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    kind = entry.data.get(KIND)
    if kind == KIND_HAN:
        from .han.diagnostics import async_get_config_entry_diagnostics as han
        return await han(hass, entry)
    integration = await async_get_integration(hass, DOMAIN)
    out: dict[str, Any] = {
        "integration": {"version": str(integration.version)},
        "entry": {"kind": kind, "version": entry.version, "minor_version": entry.minor_version,
                  "state": str(entry.state), "moved_from_old_integration": bool(entry.data.get("moved_from"))},
    }
    data = getattr(entry, "runtime_data", None)
    if kind == KIND_HUB:
        from .hub.diagnostics import hub_diagnostics
        diag = hub_diagnostics(entry)
        out["entry"]["data"] = diag.pop("data")
        out |= diag
    elif kind == KIND_ENERGY:
        from .energy.report import _options
        out["entry"]["source"] = entry.data.get("source")
        out["options"] = _options(entry.options)
    if kind in (KIND_HUB, KIND_ENERGY):
        out["learning"] = learning_diagnostics(hass, entry)
    # what is left in values (an address or a host inside a message) is masked; firmware versions are kept
    return scrub_data(json.loads(json.dumps(out, ensure_ascii=False, default=str)), known_private(hass)[0])


def learning_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> list[dict]:
    """The appliance learning of the entry's meters: on or off, the role, how the meter is read."""
    from .energy.learning import registered

    out = []
    for learning in registered(hass):
        if learning.host_id != entry.entry_id:
            continue
        data = learning.runtime_data
        rt = getattr(data, "nilm", None)
        out.append({"enabled": learning.enabled, "role": getattr(data, "role", None),
                    "silent_groups": sorted(getattr(data, "silent_groups", None) or {}),
                    "meter": rt.meter_status() if rt is not None else None})
    return out
