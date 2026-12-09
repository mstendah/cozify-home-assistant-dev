"""A ready-made dashboard for a Cozify HUB: a strategy served by the integration itself.

The JavaScript strategy (frontend/cozify-hub-strategy.js) is loaded on every page, so "Cozify HUB" is
offered in the new dashboard dialog under Community dashboards. It can also be used with
`strategy: {type: custom:cozify-dev-hub}`.

The strategy asks this websocket command which entities belong to which hub device and what they are, so
it works whatever the entities or devices have been renamed to, and it groups devices by their Home
Assistant area. An entity is sent under its role: the key of its unique id (``hub_{device id}_{key}``, the
hub's own ``hub_{hub id}_{key}``), or the platform's name for the one that has none (``hub_{device id}``).
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ..common import entries
from ..problem_report import PROBLEM_REPORT
from ..web import async_serve
from .api import token_expiry
from .const import (
    CONF_CLOUD_TOKEN,
    CONF_HUB_HOST,
    CONF_HUB_ID,
    CONF_HUB_TOKEN,
    CONF_HUB_VERSION,
    DOMAIN,
    KIND_HUB,
)
from .readonly import invert_covers, is_read_only

JS_FILE = "cozify-hub-strategy.js"
WS_TYPE = f"{DOMAIN}/hub_dashboard"
_DONE = f"{DOMAIN}_hub_dashboard_ready"
HUB_KEYS = {"connection", "access_mode", "version", "spec_revision", "read_only"}
# The names the strategy knows a measurement by, where they differ from the key of the unique id
ROLES = {"co2_ppm": "co2", "open": "contact", "siren_on": "siren", "power_today": "energy_today", "alert": "smoke"}


async def async_setup_dashboard(hass: HomeAssistant) -> None:
    """Serve the strategy and register the websocket command, once."""
    if hass.data.get(_DONE):
        return
    hass.data[_DONE] = True
    websocket_api.async_register_command(hass, ws_dashboard)
    await async_serve(hass, JS_FILE)


def _expires(token: str | None) -> int | None:
    exp = token_expiry(token)
    return int(exp.timestamp()) if exp else None


def _role(key: str, domain: str) -> str:
    """The role of an entity: the key of its unique id (the platform when it has none)."""
    if not key:
        return domain
    if key == "power" and domain == "sensor":
        return "active_power"  # an older state key of the meters that report watts as "power"
    return ROLES.get(key, key)


def hubs(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Each hub with its devices (by area) and its hub-level entities, keyed by role."""
    ereg = er.async_get(hass)
    dreg = dr.async_get(hass)
    areas = ar.async_get(hass)
    out = []
    for entry in entries(hass, KIND_HUB):
        hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id or ""
        hub_prefix = f"hub_{hub_id}_"
        hub: dict[str, str] = {}
        rules: list[str] = []
        scenes: list[str] = []
        devices: dict[str, dict[str, Any]] = {}
        for ent in er.async_entries_for_config_entry(ereg, entry.entry_id):
            uid = ent.unique_id or ""
            if ent.disabled_by is not None or not uid.startswith("hub_"):
                continue
            if uid.startswith("hub_scene_"):
                scenes.append(ent.entity_id)
                continue
            if uid.startswith(hub_prefix):
                rest = uid[len(hub_prefix):]
                if rest in HUB_KEYS:
                    hub[rest] = ent.entity_id
                elif rest.startswith("rule_"):  # rule_{id} and rule_state_{id}
                    rules.append(ent.entity_id)
                continue
            device = dreg.async_get(ent.device_id) if ent.device_id else None
            if device is None:
                continue
            key = dev_id = None
            for domain, ident in device.identifiers:
                if domain != DOMAIN or not ident.startswith("hub_"):
                    continue
                dev_id = ident[len("hub_"):]
                if uid == f"hub_{dev_id}":
                    key = ""
                elif uid.startswith(f"hub_{dev_id}_"):
                    key = uid[len(f"hub_{dev_id}_"):]
                else:
                    continue
                break
            if key is None or dev_id is None:
                continue  # a device of another kind (a Cozify HAN the hub reads shares its device)
            area_id = ent.area_id or device.area_id
            area = areas.async_get_area(area_id) if area_id else None
            item = devices.setdefault(device.id, {
                "device_id": device.id,
                "id": dev_id,
                "name": device.name_by_user or device.name or dev_id,
                "area": area.name if area else None,
                "area_icon": area.icon if area else None,
                "entities": {},
            })
            if ent.area_id and area and item["area"] is None:
                item["area"], item["area_icon"] = area.name, area.icon
            item["entities"].setdefault(_role(key, ent.domain), ent.entity_id)

        coordinator = entry.runtime_data if entry.state is ConfigEntryState.LOADED else None
        api = getattr(coordinator, "api", None)
        out.append({
            "entry_id": entry.entry_id,
            "title": entry.title,
            "hub_id": hub_id,
            "host": entry.data.get(CONF_HUB_HOST),
            "loaded": coordinator is not None,
            "read_only": is_read_only(entry),
            "invert_covers": invert_covers(entry),
            "version": getattr(api, "hub_version", None) or entry.data.get(CONF_HUB_VERSION),
            "hub_key_expires": _expires(entry.data.get(CONF_HUB_TOKEN)),
            "cloud_token_expires": _expires(entry.data.get(CONF_CLOUD_TOKEN)),
            "hub": hub,
            "rules": sorted(rules),
            "scenes": sorted(scenes),
            "devices": sorted(devices.values(), key=lambda d: ((d["area"] or "~").casefold(), d["name"].casefold())),
        })
    return out


@callback
@websocket_api.websocket_command({vol.Required("type"): WS_TYPE})
def ws_dashboard(hass, connection, msg) -> None:
    # problem_report: whether the Diagnostics view offers the button that opens the integration page
    connection.send_result(msg["id"], {"hubs": hubs(hass), "problem_report": bool(PROBLEM_REPORT)})
