"""Taking over the appliance learning of a Cozify HAN (the cozify_han integration before it became part
of this one).

Cozify HAN 1.1 ran the appliance learning itself. When its entry is imported as a Cozify HAN entry of this
integration (../takeover.py), the learning entities, options and database are left behind for this step:
they belong to an appliance learning entry that reads the same HAN, not to the HAN entry.

1. the learning options are copied (the config flow, when the entry is made);
2. the learning database moves to this entry's name (at the entry's first setup, before anything opens it);
3. every learning entity moves to this integration with the same entity id, so its history stays.

The old entry must be disabled first, so that none of its entities is loaded while they move. While one is
still loaded, the entry waits (ConfigEntryNotReady) instead of making a second one. Each step can run
again: a database already moved and entities already moved are left alone, so an interrupted take-over
finishes at the next start.
"""
from __future__ import annotations

import logging
import os

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import entity_sources

from ..common import device_kwargs, entries
from ..const import KIND_HAN, MOVED_FROM
from ..takeover import finish_device, new_device_of, move_entity
from .const import DOMAIN, ENTITY_NAMES, HAN_DOMAIN, HISTORY_STEP, KIND_ENERGY, NAMES_ENGLISH, NAMES_LANGUAGE, TAKEOVER
from .entity import device_info

_LOGGER = logging.getLogger(__name__)

# The options of a Cozify HAN entry that belong to the learning (copied; HAN keeps its own copy)
LEARNING_OPTIONS = (
    "appliance_mask_entities", "appliance_context_entities", "appliance_auto_hints", "appliance_exclude_entities",
    "appliance_areas", "appliance_exclude_areas", "household_heating", "household_appliances", "household_models",
    "described", "setup_done", "test_device",
)
# Unique id suffixes of the learning entities ({han entry id}_<suffix>); everything else stays with the HAN
LEARNING_PREFIXES = ("nilm_", "appliance_")
SUFFIXES = ("-journal", "-wal", "-shm")


def han_db(hass: HomeAssistant, han_id: str) -> str:
    return hass.config.path(f".storage/{HAN_DOMAIN}_appliances_{han_id}.db")


def han_legacy_db(hass: HomeAssistant) -> str:
    """Before Cozify HAN 1.1.0: one database for every HAN."""
    return hass.config.path(f".storage/{HAN_DOMAIN}_appliances.db")


def taken(hass: HomeAssistant) -> set[str]:
    """The old Cozify HAN entries whose learning an entry of this integration has taken over (or is taking)."""
    return {e.data[TAKEOVER] for e in entries(hass, KIND_ENERGY) if e.data.get(TAKEOVER)} | {
        e.data[MOVED_FROM] for e in entries(hass, KIND_ENERGY) if e.data.get(MOVED_FROM)}


def candidates(hass: HomeAssistant) -> list:
    """Old Cozify HAN entries that had appliance learning on and are not taken over yet."""
    done = taken(hass)
    return [e for e in hass.config_entries.async_entries(HAN_DOMAIN)
            if e.options.get("appliance_learning") and e.entry_id not in done]


def han_for(hass: HomeAssistant, old_id: str):
    """The Cozify HAN entry of this integration that was imported from an old Cozify HAN entry."""
    return next((e for e in entries(hass, KIND_HAN) if e.data.get(MOVED_FROM) == old_id), None)


def learning_entities(hass: HomeAssistant, han_id: str) -> list[er.RegistryEntry]:
    prefix = f"{han_id}_"
    return [e for e in er.async_entries_for_config_entry(er.async_get(hass), han_id)
            if e.platform == HAN_DOMAIN and (e.unique_id or "").startswith(prefix)
            and e.unique_id[len(prefix):].startswith(LEARNING_PREFIXES)]


def still_learning(hass: HomeAssistant, han_entry) -> bool:
    """The old Cozify HAN runs the learning itself while it is loaded: its database is open and its entities
    loaded."""
    if han_entry.state is ConfigEntryState.LOADED or getattr(getattr(han_entry, "runtime_data", None), "nilm", None):
        return True
    loaded = entity_sources(hass)
    return any(e.entity_id in loaded for e in learning_entities(hass, han_entry.entry_id))


def options_from(han_entry) -> dict:
    options = {k: han_entry.options[k] for k in LEARNING_OPTIONS if k in han_entry.options}
    if isinstance(han_entry.options.get("update_interval"), (int, float)):
        options[HISTORY_STEP] = han_entry.options["update_interval"]     # history was recorded at this pace
    # the entities keep the names they had: English before Cozify HAN 1.1.1, then the language of Home Assistant
    options[ENTITY_NAMES] = han_entry.options.get(
        ENTITY_NAMES, NAMES_ENGLISH if han_entry.minor_version < 2 else NAMES_LANGUAGE)
    return options


def move_db(sources: list[str], target: str) -> str | None:
    """Executor: the first database that exists becomes target. The database file moves last, so an
    interrupted move is simply done again. Never overwrites: an existing target wins."""
    if os.path.exists(target):
        return None
    for source in sources:
        if not os.path.exists(source):
            continue
        for suffix in (*SUFFIXES, ""):
            if os.path.exists(source + suffix) and not os.path.exists(target + suffix):
                os.replace(source + suffix, target + suffix)
        return source
    return None


async def async_take_over(hass: HomeAssistant, entry) -> int:
    """Finish taking over a Cozify HAN's learning: the database and the entities (idempotent).

    Returns how many entities Cozify HAN still has loaded. Until it lets them go the entry must not set
    up its own, which would be new entities beside them, with the history left behind."""
    han_id = entry.data.get(TAKEOVER)
    if not han_id:
        return 0
    from .nilm_runtime import db_path

    moved_db = await hass.async_add_executor_job(
        move_db, [han_db(hass, han_id), han_legacy_db(hass)], db_path(hass, entry.entry_id))
    if moved_db:
        _LOGGER.info("The appliance learning database of Cozify HAN %s moved here", han_id)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id,
                                                           **device_kwargs(device_info(entry)))
    reg = er.async_get(hass)
    loaded = entity_sources(hass)
    moved, left = 0, 0
    old_devices: set[str] = set()
    for e in learning_entities(hass, han_id):
        suffix = e.unique_id[len(han_id) + 1:]
        new_id = f"{entry.entry_id}_{suffix}"
        if reg.async_get_entity_id(e.domain, DOMAIN, new_id) is not None:
            continue                # made here already (a take-over that was interrupted)
        if e.entity_id in loaded:
            left += 1               # Cozify HAN still runs it: tried again at the next start
            continue
        move_entity(reg, e, entry, new_id, device.id)
        if e.device_id:
            old_devices.add(e.device_id)
        moved += 1
    # the old HAN's device, empty now, lets go of the old entry (its HAN entry has a device of its own)
    dev_reg = dr.async_get(hass)
    for device_id in old_devices:
        if (old := dev_reg.async_get(device_id)) is not None and (new := new_device_of(hass, device_id)):
            finish_device(hass, old, new)
    _LOGGER.info("Took over %s appliance learning entities from Cozify HAN (%s still in use there)", moved, left)
    if not left:
        # done: remembered, so the old entry is not offered again
        data = {**{k: v for k, v in entry.data.items() if k != TAKEOVER}, MOVED_FROM: han_id}
        hass.config_entries.async_update_entry(entry, data=data)
    return left
