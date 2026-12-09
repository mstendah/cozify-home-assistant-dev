"""A ready-made dashboard for the Cozify HAN: a strategy served by the integration itself.

The JavaScript strategy (frontend/cozify-han-strategy.js) is loaded on every page, so "Cozify HAN" is
offered in the new dashboard dialog under Community dashboards. It can also be used with
`strategy: {type: custom:cozify-dev-han}`: the same type as before the HAN became part of this integration, so
a dashboard made then keeps working. The appliances are in the appliance learning dashboard
(custom:cozify-dev-energy).

The strategy asks this websocket command which entities belong to which meter,
so it works whatever the entities have been renamed to.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from ..common import entries
from ..problem_report import PROBLEM_REPORT
from ..web import async_serve
from .const import DEFAULT_PREFER_SSE, DOMAIN, KIND_HAN
from .pricing import FLAT, Pricing

JS_FILE = "cozify-han-strategy.js"
WS_TYPE = f"{DOMAIN}/han_dashboard"
_DONE = f"{DOMAIN}_han_dashboard_ready"


async def async_setup_dashboard(hass: HomeAssistant) -> None:
    """Serve the strategy and register the websocket command, once."""
    if hass.data.get(_DONE):
        return
    hass.data[_DONE] = True
    websocket_api.async_register_command(hass, ws_dashboard)
    await async_serve(hass, JS_FILE)


def meters(hass: HomeAssistant) -> list[dict]:
    """Each Cozify HAN and its entities, keyed by what they are rather than their names."""
    reg = er.async_get(hass)
    out = []
    for entry in entries(hass, KIND_HAN):
        prefix = f"{entry.entry_id}_"
        ents: dict[str, str] = {}
        for e in er.async_entries_for_config_entry(reg, entry.entry_id):
            if e.disabled_by is not None or not (e.unique_id or "").startswith(prefix):
                continue
            key = e.unique_id[len(prefix):]
            if not key.startswith(("nilm_", "appliance_")):     # the learning's are on its own dashboard
                ents[key] = e.entity_id
        options = entry.options
        pricing = Pricing.from_options(options)
        out.append({
            "entry_id": entry.entry_id,
            "title": entry.title,
            "host": entry.data.get("host"),
            "loaded": entry.state is ConfigEntryState.LOADED,
            "test": bool(options.get("test_device")),
            "report": PROBLEM_REPORT,
            "sse": bool(options.get("prefer_sse", DEFAULT_PREFER_SSE)),
            "advanced": bool(options.get("dashboard_advanced")),        # the switch on the Settings tab
            "pricing": {"configured": pricing.configured, "tariffs": pricing.transfer_type != FLAT,
                        "low": pricing.price_low, "high": pricing.price_high, "cheap_hours": pricing.cheap_hours},
            "entities": ents,
        })
    return out


@callback
@websocket_api.websocket_command({vol.Required("type"): WS_TYPE})
def ws_dashboard(hass, connection, msg) -> None:
    connection.send_result(msg["id"], {"meters": meters(hass)})
