"""A ready-made dashboard: a strategy served by the integration itself.

The JavaScript strategy (frontend/cozify-energy-strategy.js) is loaded on every
page, so "Cozify Energy" is offered in the new dashboard dialog under Community
dashboards. It can also be used with `strategy: {type: custom:cozify-energy}`.

The strategy asks this websocket command which entities belong to which entry,
so it works whatever the entities have been renamed to.
"""
from __future__ import annotations

from pathlib import Path

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from ..web import async_serve
from .const import DOMAIN, SOURCE
from .household import HAVE, HEATING, HEATINGS, KINDS, MODELS
from .household import answered as household_answered
from .naming import runtime_of
from .report import PROBLEM_REPORT

JS_FILE = "cozify-energy-strategy.js"
WS_TYPE = f"{DOMAIN}/energy_dashboard"
WS_SAVE = f"{DOMAIN}/energy_settings_save"
_DONE = f"{DOMAIN}_energy_dashboard_ready"


async def async_setup_dashboard(hass: HomeAssistant) -> None:
    """Serve the strategy and register the websocket command, once."""
    if hass.data.get(_DONE):
        return
    hass.data[_DONE] = True
    websocket_api.async_register_command(hass, ws_dashboard)
    websocket_api.async_register_command(hass, ws_save)
    await hass.async_add_executor_job(_seed_names)      # read the file off the event loop
    await async_serve(hass, JS_FILE)


def _seed_names() -> list[dict]:
    """The starter library's appliance names in every language, so the dashboard can show its own."""
    global _SEED
    if _SEED is None:
        import json
        data = json.loads((Path(__file__).parent / "nilm" / "library" / "seed.json").read_text(encoding="utf-8"))
        _SEED = [s["names"] for s in data["signatures"] if s.get("names")]
    return _SEED


_SEED: list[dict] | None = None


def household_of(options) -> dict:
    """The answers of the household questions as the dashboard's settings card shows them."""
    return {"heating": options.get(HEATING), "have": list(options.get(HAVE) or []),
            "models": dict(options.get(MODELS) or {})}


_HOUSEHOLD = vol.Schema({
    vol.Optional("heating"): vol.Any(None, vol.In(HEATINGS)),
    vol.Optional("have", default=list): [vol.In(KINDS)],
    vol.Optional("models", default=dict): {vol.In(KINDS): vol.All(str, vol.Length(max=80))},
}, extra=vol.REMOVE_EXTRA)


def household_changes(values: dict) -> dict:
    """The household answers as options, checked the same way as the Configure steps: only the known heating
    kinds and appliances, a model only for what the home has, none of it longer than a model name."""
    clean = _HOUSEHOLD(values)
    have = list(dict.fromkeys(clean["have"]))
    models = {k: v.strip() for k, v in clean["models"].items() if k in have and v.strip()}
    return {HEATING: clean.get("heating"), HAVE: have, MODELS: models}


def meters(hass: HomeAssistant) -> list[dict]:
    """Each learning meter (learning.py; the main meter first) and its entities, keyed by what they are rather
    than their names."""
    from .learning import registered

    reg = er.async_get(hass)
    out = []
    for entry in registered(hass):
        prefix = f"{entry.entry_id}_"
        ents: dict[str, str] = {}
        appliances: list[str] = []
        for e in er.async_entries_for_config_entry(reg, entry.host_id):
            if e.disabled_by is not None or not (e.unique_id or "").startswith(prefix):
                continue
            key = e.unique_id[len(prefix):]
            if not key.startswith(("nilm_", "appliance_")):
                continue        # the meter's own entities (a Cozify HAN's are on the same entry)
            if key.startswith("appliance_"):
                state = hass.states.get(e.entity_id)
                if state is None or state.state != "unavailable":    # an appliance that is no longer found
                    appliances.append(e.entity_id)
            else:
                ents[key] = e.entity_id
        options = entry.options
        data = getattr(entry, "runtime_data", None)
        meter = getattr(data, "meter", None)
        if not entry.enabled or meter is None or not entry.shown:
            continue        # learning off: nothing to show (its switch turns it on); hidden by the user
        out.append({
            "entry_id": entry.entry_id,
            "title": entry.title,
            "source": entry.data.get(SOURCE),
            "loaded": entry.state is ConfigEntryState.LOADED,
            "learning": runtime_of(entry) is not None,
            "role": getattr(data, "role", None),
            "test": bool(options.get("test_device")),
            "report": PROBLEM_REPORT,
            "setup": bool(options.get("setup_done") or options.get("test_device") or household_answered(options)),
            "household": household_of(options),
            "choices": {"heating": HEATINGS, "kinds": KINDS},
            # the house meter's own sensors, for the charts: total power (or the phases) and the price
            "meter": {"power": list(meter.power) if meter else [], "total": meter.total if meter else None,
                      "price": meter.price if meter else None},
            "entities": ents,
            "appliances": sorted(appliances),
            "seed_names": _seed_names(),
        })
    return out


def hidden_meters(hass: HomeAssistant) -> list[dict]:
    """The meters the dashboard does not show (learning off, or hidden by the user) with their two switches, so the
    Settings tab can always bring them back."""
    from .learning import registered

    reg = er.async_get(hass)
    out = []
    for entry in registered(hass):
        data = getattr(entry, "runtime_data", None)
        if entry.enabled and getattr(data, "meter", None) is not None and entry.shown:
            continue
        prefix = f"{entry.entry_id}_"
        ents = {e.unique_id[len(prefix):]: e.entity_id
                for e in er.async_entries_for_config_entry(reg, entry.host_id)
                if e.disabled_by is None and (e.unique_id or "").startswith(prefix)
                and e.unique_id[len(prefix):] in ("nilm_learning", "nilm_show_in_dashboard")}
        if ents:
            out.append({"entry_id": entry.entry_id, "title": entry.title, "entities": ents})
    return out


@callback
@websocket_api.websocket_command({vol.Required("type"): WS_TYPE})
def ws_dashboard(hass, connection, msg) -> None:
    connection.send_result(msg["id"], {"meters": meters(hass), "hidden": hidden_meters(hass)})


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): WS_SAVE,
    vol.Required("entry_id"): str,
    vol.Required("section"): vol.In(["household"]),
    vol.Required("values"): dict,
})
@callback
def ws_save(hass, connection, msg) -> None:
    """Save one group of settings from the dashboard's Settings tab: what Configure saves, by the same rules.
    The entry reloads as it does after Configure."""
    from .learning import get

    learning = get(hass, msg["entry_id"])
    if learning is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No such meter")
        return
    try:
        changes = household_changes(msg["values"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return
    hass.config_entries.async_update_entry(learning.host, options=learning.host_options(changes))
    connection.send_result(msg["id"], {"saved": True})
