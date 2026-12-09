"""Moving from the owner's dev integrations, Cozify HAN (dev) (cozify_han_dev) and Cozify Hub (dev)
(cozify_hub_dev), into the dev flavour (cozify_dev). Written into the dev flavour by tools/make_dev.py; the
integration Cozify publishes moves from cozify_han and cozify_hub and never sees this module.

takeover.py does the move as for the production integrations (entity ids kept, devices made again with the
user's names, areas and labels); this module only says what the dev integrations' unique ids, device
identifiers and entry data become:

Cozify HAN (dev) -> a Cozify HAN entry
    unique id   `{old entry id}_{key}` -> `{new entry id}_{key}`, for the keys this integration makes
                (HAN_KEYS, HAN_KEY_PREFIXES); `nilm_*` and `appliance_*` move with the learning's database
                (energy/takeover.py); any other key is left on the old entry and reported
    device      the identifier it has (its MAC address or serial number; han/identity.py turns it into the
                HAN's uuid at setup), the old entry id -> the new one
    entry       data and options as they are (the scheme of Cozify HAN 1.1, which was made from the dev copy)

Cozify Hub (dev) -> a Cozify HUB entry
    unique id   `{hub id}_{device id}_{key}` -> `hub_{device id}[_{key}]` (HUB_DEVICE_KEYS: the entity
                keys of the hub (dev) and the keys of this integration), `{hub id}_{key}` -> `hub_{hub id}_{key}`
                (HUB_LEVEL), `{hub id}_scene_{id}` -> `hub_scene_{id}`; generic `x_{attribute}` entities ->
                the curated entity of that attribute when this integration has one, else `x_{attribute}`
    device      `{hub id}` -> `hub_{hub id}`, `{hub id}_{device id}` -> `hub_{device id}`
    entry       hub_key -> hub_token, host -> hub_host (connection_mode local; without an address
                cloud, which turns local as soon as the hub is found), read_only to the options;
                cloud_base, client_id and the options prefer_local, host and appliance_devices are dropped

An entity whose unique id has no mapping is never moved or deleted: it stays on the old (disabled) entry and
is listed in the log and in a notification. The old device lets go of its MAC address even when such an entity
stays on it, so that the new device can have it.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import KIND, KIND_HAN, KIND_HUB, MOVED_FROM, OLD_HAN_DOMAIN, OLD_HUB_DOMAIN, TAKEOVER

_LOGGER = logging.getLogger(__name__)

# --- Cozify HAN (dev) ---------------------------------------------------------------------------------

LEARNING_PREFIXES = ("nilm_", "appliance_")
# The keys of a Cozify HAN entry's own entities (tests/han/fixtures/entity_baseline.json, the learning's left out)
HAN_KEYS = frozenset({
    "cheap_now", "cheapest_period_start", "cost_24h", "cost_7d", "cost_month", "cost_period", "cost_today",
    "cost_year", "data_source", "ec", "i_0", "i_1", "i_2", "ic", "ip_address", "kwh_24h", "kwh_7d", "kwh_month",
    "kwh_today", "kwh_year", "mac_address", "max_i_0", "max_i_1", "max_i_2", "p_0", "p_1", "p_2", "p_3", "pe_0",
    "pe_1", "pe_2", "pe_3", "peak_p", "peak_pe", "peak_pi", "pi_0", "pi_1", "pi_2", "pi_3", "price_current",
    "price_total", "price_total_main", "r_0", "r_1", "r_2", "r_3", "serial_number", "setting_dashboard_advanced",
    "setting_electricity_tax", "setting_fee_energy_month", "setting_fee_transfer_month", "setting_prefer_sse",
    "setting_price_margin", "setting_update_interval", "tariff", "ts", "u_0", "u_1", "u_2",
})
# Families whose members depend on the HAN (its configuration values, its alarms)
HAN_KEY_PREFIXES = ("conf_", "alarm_", "setting_alarm_")


def han_unique_id(old: ConfigEntry, new: ConfigEntry, uid: str, entity: er.RegistryEntry | None = None,
                  hass: HomeAssistant | None = None) -> str | None:
    prefix = f"{old.entry_id}_"
    if not uid.startswith(prefix):
        return None
    key = uid[len(prefix):]
    if key.startswith(LEARNING_PREFIXES):
        return None         # moved with the learning (energy/takeover.py)
    if key in HAN_KEYS or key.startswith(HAN_KEY_PREFIXES):
        return f"{new.entry_id}_{key}"
    return None


def han_identifier(old: ConfigEntry, new: ConfigEntry, value: str) -> str:
    return new.entry_id if value == old.entry_id else value


# --- Cozify Hub (dev) ---------------------------------------------------------------------------------

# A device's main entity: its key in the hub (dev) is the platform's name; here it has no key (`hub_{device id}`)
HUB_MAIN = frozenset({"light", "climate", "cover", "fan", "valve", "switch"})
# (entity domain, key in the hub (dev)) -> key here; every key of the hub (dev) that is made here too
HUB_DEVICE_KEYS: dict[tuple[str, str], str] = {
    **{("sensor", k): k for k in (
        "temperature", "humidity", "pressure", "lux", "active_power", "active_current", "heating_demand",
        "analog_value", "last_seen",
        *(f"phase_{kind}_{i}" for kind in ("power", "current", "voltage") for i in (1, 2, 3)),
        # read-only mirrors (readonly.py, the same keys in both)
        "target_temperature", "cover_position", "valve_opening", "ventilation_mode", "fan_speed", "aircon_mode")},
    ("sensor", "co2"): "co2_ppm",
    ("sensor", "total_energy"): "total_power",
    ("sensor", "energy_today"): "power_today",
    ("sensor", "energy_yesterday"): "power_yesterday",
    ("sensor", "battery_voltage"): "battery_v",
    **{("binary_sensor", k): k for k in ("motion", "moisture", "twilight", "battery_low", "reachable", "power")},
    ("binary_sensor", "contact"): "open",
    ("binary_sensor", "smoke"): "alert",
    ("binary_sensor", "siren"): "siren_on",
    ("event", "alert_event"): "alert_event",
}
# Keys made from a control's attribute, the same in both (controls.py): entity domain -> prefixes
HUB_CONTROL_PREFIXES = {"sensor": ("value_",), "binary_sensor": ("state_",), "number": ("set_",),
                        "switch": ("set_",)}
# Entities of the hub itself, `{hub id}_{key}`: (entity domain, key) -> key here
HUB_LEVEL = {("sensor", "connection"): "connection", ("switch", "read_only"): "read_only"}
# Hub objects: (entity domain, prefix in the hub (dev)) -> unique id here
HUB_OBJECTS: dict[tuple[str, str], Callable[[str, str], str]] = {
    ("binary_sensor", "rule_state_"): lambda hub, rest: f"hub_{hub}_{rest}",
    ("switch", "rule_"): lambda hub, rest: f"hub_{hub}_{rest}",
    ("scene", "scene_"): lambda hub, rest: f"hub_{rest}",
}


def _hub_id(old: ConfigEntry) -> str | None:
    return old.data.get("hub_id") or old.unique_id


def _curated(domain: str) -> dict[str, str]:
    """Attribute -> key of this integration's curated sensors or binary sensors (one key per attribute)."""
    from .hub.entity_defs import BINARY_SENSORS, SENSORS

    defs = SENSORS if domain == "sensor" else BINARY_SENSORS if domain == "binary_sensor" else ()
    found: dict[str, list[str]] = {}
    for d in defs:
        if d.attr:
            found.setdefault(d.attr, []).append(d.key)
    return {attr: keys[0] for attr, keys in found.items() if len(keys) == 1}


def hub_device_key(domain: str, key: str) -> str | None:
    """The key here of a device's entity of the hub (dev); "" for the device's main entity; None: no mapping."""
    if key == domain and key in HUB_MAIN:
        return ""
    if (domain, key) in HUB_DEVICE_KEYS:
        return HUB_DEVICE_KEYS[(domain, key)]
    if key.startswith(HUB_CONTROL_PREFIXES.get(domain, ())):
        return key
    if key.startswith("x_") and domain in ("sensor", "binary_sensor"):
        return _curated(domain).get(key[2:], key)
    return None


def _device_of(hass: HomeAssistant | None, entity: er.RegistryEntry | None, old: ConfigEntry,
               hub: str) -> str | None:
    """The hub's id of the device an entity is on, from its device's identifier `{hub id}_{device id}`."""
    if hass is None or entity is None or not entity.device_id:
        return None
    device = dr.async_get(hass).async_get(entity.device_id)
    for domain, value in device.identifiers if device else ():
        if domain == old.domain and value.startswith(f"{hub}_"):
            return value[len(hub) + 1:]
    return None


def hub_unique_id(old: ConfigEntry, new: ConfigEntry, uid: str, entity: er.RegistryEntry | None = None,
                  hass: HomeAssistant | None = None) -> str | None:
    hub = _hub_id(old)
    if not hub or not uid.startswith(f"{hub}_"):
        return None
    rest = uid[len(hub) + 1:]
    domain = entity.domain if entity is not None else None
    device_id = _device_of(hass, entity, old, hub)
    if device_id is not None and rest.startswith(f"{device_id}_"):
        key = hub_device_key(domain or "", rest[len(device_id) + 1:])
        return None if key is None else f"hub_{device_id}_{key}" if key else f"hub_{device_id}"
    if (domain, rest) in HUB_LEVEL:
        return f"hub_{hub}_{HUB_LEVEL[(domain, rest)]}"
    for (object_domain, prefix), make in HUB_OBJECTS.items():
        if domain == object_domain and rest.startswith(prefix):
            return make(hub, rest)
    # no device found in the registry: a device id is a uuid, so the first underscore ends it
    for i, char in enumerate(rest):
        if char == "_" and (key := hub_device_key(domain or "", rest[i + 1:])) is not None:
            return f"hub_{rest[:i]}_{key}" if key else f"hub_{rest[:i]}"
    return None


def hub_identifier(old: ConfigEntry, new: ConfigEntry, value: str) -> str:
    hub = _hub_id(old)
    if hub and value.startswith(f"{hub}_"):
        return f"hub_{value[len(hub) + 1:]}"
    return f"hub_{value}"


def import_hub(old: ConfigEntry) -> tuple[dict, dict]:
    """A Cozify Hub (dev) entry's data and options in this integration's form."""
    data, options = dict(old.data), dict(old.options)
    host = options.get("host") or data.get("host")
    hub_id = data.get("hub_id") or old.unique_id
    new = {
        "hub_id": hub_id, "hub_token": data.get("hub_key"), "cloud_token": data.get("cloud_token"),
        "email": data.get("email"), "hub_name": data.get("hub_name") or old.title or "Cozify HUB",
        "api_environment": "production", "connection_mode": "local" if host else "cloud",
    }
    if host:
        new["hub_host"] = host
    new = {k: v for k, v in new.items() if v is not None}
    new_options = {k: options[k] for k in ("invert_covers", "entity_names") if k in options}
    new_options["read_only"] = bool(options.get("read_only", data.get("read_only", False)))
    return new, new_options


def import_entry(old: ConfigEntry, base: Callable[[ConfigEntry], tuple[dict, dict]]) -> tuple[dict, dict]:
    if old.domain == OLD_HUB_DOMAIN:
        data, options = import_hub(old)
        return {**data, KIND: KIND_HUB, MOVED_FROM: old.entry_id, TAKEOVER: old.entry_id}, options
    data, options = base(old)
    assert data[KIND] == KIND_HAN
    return data, options


UNIQUE_IDS = {OLD_HAN_DOMAIN: han_unique_id, OLD_HUB_DOMAIN: hub_unique_id}
IDENTIFIERS = {OLD_HAN_DOMAIN: han_identifier, OLD_HUB_DOMAIN: hub_identifier}


# --- what is not moved --------------------------------------------------------------------------------

def unmapped(old: ConfigEntry, entities: list[er.RegistryEntry]) -> list[er.RegistryEntry]:
    """The old entry's entities that have no mapping (a HAN's learning entities move with the learning)."""
    prefix = f"{old.entry_id}_"
    return [e for e in entities
            if not (old.domain == OLD_HAN_DOMAIN and (e.unique_id or "")[len(prefix):].startswith(LEARNING_PREFIXES))]


def report_unmapped(hass: HomeAssistant, old: ConfigEntry, entities: list[er.RegistryEntry]) -> None:
    """Log and tell what stays on the old entry; nothing is removed."""
    left = unmapped(old, entities)
    if not left:
        return
    lines = "\n".join(f"- {e.entity_id} ({e.unique_id})" for e in sorted(left, key=lambda e: e.entity_id))
    _LOGGER.warning("Not moved from %s (%s), no counterpart here; left on the old entry:\n%s",
                    old.title, old.domain, lines)
    from homeassistant.components import persistent_notification

    persistent_notification.async_create(
        hass,
        f"These entities of {old.title} ({old.domain}) have no counterpart in Cozify (dev) and were not moved. "
        f"They stay with the old entry, which is disabled; deleting that entry deletes them.\n\n{lines}",
        title="Cozify (dev): entities not moved", notification_id=f"cozify_dev_not_moved_{old.entry_id}")


def release_connections(hass: HomeAssistant, new_devices: dict[str, str]) -> None:
    """An old device that keeps an entity without mapping lets go of its MAC address all the same, so that the
    device made here (a hub, a HAN) can have it."""
    dev_reg = dr.async_get(hass)
    for old_id, new_id in new_devices.items():
        device, new = dev_reg.async_get(old_id), dev_reg.async_get(new_id)
        if device is None or new is None or not device.connections:
            continue
        connections = set(device.connections)
        dev_reg.async_update_device(old_id, new_connections=set())
        try:
            dev_reg.async_update_device(new_id, new_connections=set(new.connections) | connections)
        except dr.DeviceConnectionCollisionError:
            _LOGGER.debug("Another device has the connections of %s; they were not moved", new.name)
