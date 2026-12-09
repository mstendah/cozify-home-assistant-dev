"""Taking over the entries of the integrations this one replaces: Cozify HAN (cozify_han) and Cozify HUB
(cozify_hub). Users keep their entity ids, so their history, dashboards and automations stay.

1. **Import** (config flow step "move"): an old entry is picked. It must be disabled first (or its
   integration removed), so that none of its entities is loaded while they move; a loaded one is refused
   with a form error. The new entry gets the old one's data and options (normalised to the latest version
   of the old integration), its title and its unique id, and remembers it: `moved_from` (kept) and
   `takeover_from` (until the move is done).
2. **Move** (`async_take_over`, at the new entry's setup, before anything creates entities): every device
   of the old entry is made again under the new entry, with the same name, area, labels and serial number,
   and every registry entity moves to this integration with `async_update_entity_platform`, keeping its
   entity id, with its unique id in this integration's scheme (below). While one of them is still loaded,
   setup raises ConfigEntryNotReady instead of creating a second one.
3. The old entry is left disabled and empty; the user removes it (the old integration's last release
   says so in a repair issue).

Every step can run again: what has moved is left alone, so an interrupted move finishes at the next start.

Appliance learning of a Cozify HAN 1.1 entry comes to the HAN entry too, as appliance learning is part of a
Cozify HAN here as well: its options with the HAN's (`import_entry`), its `nilm_*` and `appliance_*` entities
and its database at the HAN entry's setup (energy/takeover.py).

Unique ids in this integration (one entity registry namespace for every kind, so no two kinds can
produce the same id):

- Cozify HAN:          `{entry id}_{key}`          e.g. `01J..._pi_1` (entry ids are ULIDs, upper case)
- Appliance learning:  `{learning key}_{key}`       e.g. `01J..._nilm_status`, `hub_{device id}_appliance_sauna`
                       (the learning key is the HAN entry's id, `hub_{device id}` or an energy entry's id)
- Cozify HUB:          `hub_{hub device id}` (a device's main entity: light, switch, climate ...),
                       `hub_{hub device id}_{key}` (its sensors), `hub_scene_{scene id}` (lower-case prefix)

Device identifiers, (cozify, …): a HAN by its uuid (before its firmware reports one: its MAC, or the entry
id); a hub and the devices behind it by `hub_{id}`; appliance learning has no device of its own, except an entry
for another meter's sensors (`energy_{entry id}`).
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from homeassistant.config_entries import SOURCE_IGNORE, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import entity_sources

from .common import device_entry_ids, release_device
from .const import (
    DOMAIN, ENTITY_NAMES, KIND, KIND_HAN, KIND_HUB, MOVED_FROM, NAMES_ENGLISH, NAMES_LANGUAGE, OLD_HAN_DOMAIN,
    OLD_HUB_DOMAIN, TAKEOVER,
)

_LOGGER = logging.getLogger(__name__)

OLD_DOMAINS = {OLD_HAN_DOMAIN: KIND_HAN, OLD_HUB_DOMAIN: KIND_HUB}
RUNNING = (ConfigEntryState.LOADED, ConfigEntryState.SETUP_IN_PROGRESS, ConfigEntryState.SETUP_RETRY,
           ConfigEntryState.UNLOAD_IN_PROGRESS)

# --- Cozify HAN ---------------------------------------------------------------------------------------

# The options of a Cozify HAN 1.1 entry that are not copied: whether the learning was on (it is on by default
# here) and the guide that is gone
LEARNING_OPTIONS_TAKEN = "learning_options_taken"   # entry.data of a HAN: the old learning options are here
HAN_DROPPED_OPTIONS = ("appliance_learning", "guide_done")
HAN_LEARNING_PREFIXES = ("nilm_", "appliance_")

# --- Cozify HUB ---------------------------------------------------------------------------------------

# Entity keys of the hub's 0.0.x releases (config entry version 1) and the keys that replaced them
HUB_V1_KEYS = {
    "temperature": "temperature", "humidity": "humidity", "pressure": "pressure", "activePower": "active_power",
    "totalPower": "total_power", "selfMotion": "motion", "contact": "open",
}


def han_unique_id(old: ConfigEntry, new: ConfigEntry, uid: str) -> str | None:
    """`{old entry id}_{key}` -> `{new entry id}_{key}`; learning entities are moved with the learning's
    database (None here, energy/takeover.py)."""
    prefix = f"{old.entry_id}_"
    if not uid.startswith(prefix):
        return None
    key = uid[len(prefix):]
    if key.startswith(HAN_LEARNING_PREFIXES):
        return None
    return f"{new.entry_id}_{key}"


def hub_unique_id(old: ConfigEntry, new: ConfigEntry, uid: str) -> str | None:
    """`{device id}_{key}` (and the 0.0.x forms) -> `hub_{device id}_{key}`; scenes -> `hub_scene_{id}`."""
    prefix = f"{OLD_HUB_DOMAIN}_"
    if uid.startswith(f"{prefix}scene_"):
        return f"hub_scene_{uid[len(prefix) + len('scene_'):]}"
    if old.version == 1 and uid.startswith(prefix):
        rest = uid[len(prefix):]
        for v1, key in HUB_V1_KEYS.items():
            if rest.endswith(f"_{v1}"):
                return f"hub_{rest[: -len(v1) - 1]}_{key}"
        return f"hub_{rest}"
    return f"hub_{uid}"


def han_identifier(old: ConfigEntry, new: ConfigEntry, value: str) -> str:
    return new.entry_id if value == old.entry_id else value


def hub_identifier(old: ConfigEntry, new: ConfigEntry, value: str) -> str:
    return f"hub_{value}"


UNIQUE_IDS: dict[str, Callable[[ConfigEntry, ConfigEntry, str], str | None]] = {
    OLD_HAN_DOMAIN: han_unique_id, OLD_HUB_DOMAIN: hub_unique_id}
IDENTIFIERS: dict[str, Callable[[ConfigEntry, ConfigEntry, str], str]] = {
    OLD_HAN_DOMAIN: han_identifier, OLD_HUB_DOMAIN: hub_identifier}


# --- the flow's part ---------------------------------------------------------------------------------

def imported(hass: HomeAssistant) -> set[str]:
    """The old entries an entry of this integration has been imported from."""
    return {e.data[MOVED_FROM] for e in hass.config_entries.async_entries(DOMAIN)
            if e.data.get(MOVED_FROM) and e.data.get(KIND) in (KIND_HAN, KIND_HUB)}


def candidates(hass: HomeAssistant) -> list[ConfigEntry]:
    """Old Cozify HAN and Cozify HUB entries that can be imported (not ignored, not imported yet)."""
    done = imported(hass)
    return [e for domain in OLD_DOMAINS for e in hass.config_entries.async_entries(domain)
            if e.source != SOURCE_IGNORE and e.entry_id not in done]


def still_running(old: ConfigEntry) -> bool:
    """The old entry is loaded (or would load again at the next start): it must be disabled first."""
    return old.state in RUNNING or (old.disabled_by is None and old.state is not ConfigEntryState.NOT_LOADED)


def import_entry(old: ConfigEntry) -> tuple[dict, dict]:
    """The new entry's data and options from an old entry, as the old integration's latest release has them."""
    kind = OLD_DOMAINS[old.domain]
    data = {k: v for k, v in old.data.items() if k not in (KIND, MOVED_FROM, TAKEOVER)}
    options = dict(old.options)
    if kind == KIND_HAN:
        from .energy.const import HISTORY_STEP
        options = {k: v for k, v in options.items() if k not in HAN_DROPPED_OPTIONS}
        if isinstance(old.options.get("update_interval"), (int, float)) and old.options.get("appliance_learning"):
            options[HISTORY_STEP] = old.options["update_interval"]     # its history was recorded at this pace
        # An entry keeps the names it had: English before 1.1.1, the language of Home Assistant from 1.1.1 on,
        # unless the user chose. The new default (English) is only for entries made here.
        options.setdefault(ENTITY_NAMES, NAMES_ENGLISH if old.minor_version < 2 else NAMES_LANGUAGE)
        data[LEARNING_OPTIONS_TAKEN] = True     # the learning's options came with them (energy/takeover.py)
    else:
        if old.version == 1:     # 0.0.x: a local connection with a configurable port
            data.pop("hub_port", None)
            data.setdefault("connection_mode", "local")
            data.setdefault("api_environment", "production")
            data.setdefault("hub_name", old.title or "Cozify HUB")
        data.setdefault("hub_id", old.unique_id)
    return {**data, KIND: kind, MOVED_FROM: old.entry_id, TAKEOVER: old.entry_id}, options


# --- the move, at setup ------------------------------------------------------------------------------

def _move_entity(reg: er.EntityRegistry, entity: er.RegistryEntry, entry: ConfigEntry, unique_id: str,
                 device_id: str | None) -> None:
    """Move one registry entity here, keeping its entity id; one that was disabled only because its old
    entry was disabled is enabled again."""
    reg.async_update_entity_platform(entity.entity_id, DOMAIN, new_config_entry_id=entry.entry_id,
                                     new_unique_id=unique_id, new_device_id=device_id)
    if entity.disabled_by is er.RegistryEntryDisabler.CONFIG_ENTRY:
        reg.async_update_entity(entity.entity_id, disabled_by=None)


move_entity = _move_entity      # energy/takeover.py moves the learning entities the same way


@callback
def _move_device(hass: HomeAssistant, old: ConfigEntry, entry: ConfigEntry, device: dr.DeviceEntry) -> str | None:
    """Make the old device again under the new entry (the user's name, area and labels kept); its id."""
    dev_reg = dr.async_get(hass)
    mapper = IDENTIFIERS[old.domain]
    identifiers = {(DOMAIN, mapper(old, entry, str(value))) for domain, value in device.identifiers
                   if domain == old.domain}
    if not identifiers:
        return None
    new = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers=identifiers, name=device.name,
        manufacturer=device.manufacturer, model=device.model, sw_version=device.sw_version,
        hw_version=device.hw_version, serial_number=device.serial_number,
        configuration_url=device.configuration_url)
    changes: dict = {}
    if device.area_id and not new.area_id:
        changes["area_id"] = device.area_id
    if device.name_by_user and not new.name_by_user:
        changes["name_by_user"] = device.name_by_user
    if device.labels and not new.labels:
        changes["labels"] = set(device.labels)
    if device.disabled_by is dr.DeviceEntryDisabler.USER:
        changes["disabled_by"] = dr.DeviceEntryDisabler.USER
    if changes:
        dev_reg.async_update_device(new.id, **changes)
    return new.id


@callback
def new_device_of(hass: HomeAssistant, device_id: str | None) -> str | None:
    """The device of this integration that an old integration's device became (a HAN imported earlier)."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get(device_id) if device_id else None
    if device is None:
        return None
    for domain, value in device.identifiers:
        if domain not in OLD_DOMAINS:
            continue
        for old_id in device_entry_ids(device):
            old = hass.config_entries.async_get_entry(old_id)
            new = next((e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get(MOVED_FROM) == old_id),
                       None)
            if old is None or new is None:
                continue
            wanted = (DOMAIN, IDENTIFIERS[domain](old, new, str(value)))
            found = next((d for d in dr.async_entries_for_config_entry(dev_reg, new.entry_id)
                          if wanted in d.identifiers), None)
            if found is not None:
                return found.id
    return None


@callback
def finish_device(hass: HomeAssistant, device: dr.DeviceEntry, new_id: str) -> None:
    """Once nothing is left on an old device, it lets go of the old entries and the new device takes its
    connections (a MAC address belongs to one device at a time)."""
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    # entities of this integration on the old device (a hub's status entities on a HAN's device) follow it
    for entity in er.async_entries_for_device(ent_reg, device.id, include_disabled_entities=True):
        if entity.platform == DOMAIN:
            ent_reg.async_update_entity(entity.entity_id, device_id=new_id)
    if er.async_entries_for_device(ent_reg, device.id, include_disabled_entities=True):
        return      # something else is still there (learning not taken over yet): done later
    device = dev_reg.async_get(device.id)
    if device is None:
        return
    connections = set(device.connections)
    for entry_id in device_entry_ids(device):
        old = hass.config_entries.async_get_entry(entry_id)
        if old is None or old.domain in OLD_DOMAINS:
            device = release_device(dev_reg, device, entry_id)
            if device is None:
                break
    new = dev_reg.async_get(new_id)
    if connections and new is not None and (device is None or not device.connections & connections):
        try:
            dev_reg.async_update_device(new_id, new_connections=set(new.connections) | connections)
        except dr.DeviceConnectionCollisionError:
            _LOGGER.debug("Another device has the connections of %s; they were not moved", new.name)


async def async_take_over(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Move the old entry's devices and entities here (idempotent). Raises ConfigEntryNotReady while the
    old entry still has something loaded."""
    old_id = entry.data.get(TAKEOVER)
    if not old_id:
        return
    old = hass.config_entries.async_get_entry(old_id)
    if old is not None and old.domain in OLD_DOMAINS:
        if still_running(old):
            raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="old_still_loaded",
                                      translation_placeholders={"title": old.title})
        left = _async_move(hass, old, entry)
        if left:
            raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="old_still_loaded",
                                      translation_placeholders={"title": old.title})
    hass.config_entries.async_update_entry(entry, data={k: v for k, v in entry.data.items() if k != TAKEOVER})


@callback
def _async_move(hass: HomeAssistant, old: ConfigEntry, entry: ConfigEntry) -> int:
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    loaded = entity_sources(hass)
    devices = {d.id: d for d in dr.async_entries_for_config_entry(dev_reg, old.entry_id)}
    new_devices = {old_id: new_id for old_id, d in devices.items()
                   if (new_id := _move_device(hass, old, entry, d)) is not None}
    mapper = UNIQUE_IDS[old.domain]
    foreign: dict[str, str] = {}
    moved = left = 0
    not_moved: list[er.RegistryEntry] = []
    for entity in er.async_entries_for_config_entry(ent_reg, old.entry_id):
        if entity.platform != old.domain or not entity.unique_id:
            continue
        unique_id = mapper(old, entry, entity.unique_id, entity=entity, hass=hass)
        if unique_id is None:
            not_moved.append(entity)     # dev flavour: no mapping, left alone and reported
            continue                # appliance learning: moved with its database (energy/takeover.py)
        if ent_reg.async_get_entity_id(entity.domain, DOMAIN, unique_id) is not None:
            continue                # moved already (an interrupted take-over)
        if entity.entity_id in loaded:
            left += 1
            continue
        device_id = new_devices.get(entity.device_id)
        if device_id is None and entity.device_id:
            # on another integration's device: a HAN's, when a hub's status entities joined it
            if (device_id := new_device_of(hass, entity.device_id)) is not None:
                foreign[entity.device_id] = device_id
            else:
                device_id = entity.device_id      # left as it is: moved with that device when it is imported
        _move_entity(ent_reg, entity, entry, unique_id, device_id)
        moved += 1
    for old_device_id, new_id in (*new_devices.items(), *foreign.items()):
        if (device := dev_reg.async_get(old_device_id)) is not None:
            finish_device(hass, device, new_id)
    _dev.release_connections(hass, new_devices)
    _dev.report_unmapped(hass, old, not_moved)
    _LOGGER.info("Took over %s entities of %s (%s); %s still loaded there", moved, old.title, old.domain, left)
    return left


# --- the dev flavour (tools/make_dev.py): moving from cozify_han_dev and cozify_hub_dev ---------------------
from . import dev_takeover as _dev  # noqa: E402

UNIQUE_IDS.update(_dev.UNIQUE_IDS)
IDENTIFIERS.update(_dev.IDENTIFIERS)
_base_import_entry = import_entry


def import_entry(old: ConfigEntry) -> tuple[dict, dict]:  # noqa: F811
    """The new entry's data and options from an entry of Cozify HAN (dev) or Cozify Hub (dev)."""
    return _dev.import_entry(old, _base_import_entry)
