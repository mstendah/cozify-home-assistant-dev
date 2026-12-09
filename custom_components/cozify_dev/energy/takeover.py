"""Taking over the appliance learning of a Cozify HAN (the cozify_han integration before it became part
of this one).

Cozify HAN 1.1 ran the appliance learning itself, on the HAN. Here, too, a Cozify HAN entry learns by itself
(learning.py), so what the old entry learned comes to the HAN entry imported from it (../takeover.py):

1. the learning options come with the HAN's options (../takeover.py import_entry);
2. the learning database moves to the HAN entry's name, at its setup, before anything opens it;
3. every learning entity moves to this integration with the same entity id, so its history stays; the unique
   id becomes `{HAN entry id}_<same suffix>` (the scheme of Cozify HAN 1.1).

The old entry must be disabled first, so that none of its entities is loaded while they move: while one is,
the HAN entry waits (ConfigEntryNotReady). Each step can run again: a database already moved and entities
already moved are left alone, so an interrupted take-over finishes at the next start. A HAN entry imported
before this (a release candidate) takes the learning over the same way at its next start.
"""
from __future__ import annotations

import asyncio
import logging
import os

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import entity_sources

from ..const import MOVED_FROM
from ..takeover import LEARNING_OPTIONS_TAKEN, finish_device, new_device_of, move_entity
from .const import DOMAIN, HAN_DOMAIN

_LOGGER = logging.getLogger(__name__)

# Unique id suffixes of the learning entities ({han entry id}_<suffix>); everything else stays with the HAN
LEARNING_PREFIXES = ("nilm_", "appliance_")
SUFFIXES = ("-journal", "-wal", "-shm")


def han_db(hass: HomeAssistant, han_id: str) -> str:
    return hass.config.path(f".storage/{HAN_DOMAIN}_appliances_{han_id}.db")


def han_legacy_db(hass: HomeAssistant) -> str:
    """Before Cozify HAN 1.1.0: one database for every HAN."""
    return hass.config.path(f".storage/{HAN_DOMAIN}_appliances.db")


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
                try:
                    os.replace(source + suffix, target + suffix)
                except FileNotFoundError:   # moved away meanwhile (another move of the same database)
                    continue
        return source
    return None


async def async_take_over(hass: HomeAssistant, entry) -> None:
    """Finish taking over the learning of the Cozify HAN 1.1 entry a HAN entry was imported from: the database
    and the entities (idempotent). Raises ConfigEntryNotReady while the old entry still has them loaded."""
    old_id = entry.data.get(MOVED_FROM)
    if not old_id:
        return
    old = hass.config_entries.async_get_entry(old_id)
    if old is not None and old.domain != HAN_DOMAIN:
        return
    from .nilm_runtime import db_path

    if old is not None and still_learning(hass, old):
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="han_still_learning")
    if old is not None and not entry.data.get(LEARNING_OPTIONS_TAKEN):
        # a HAN imported by a release candidate left the learning's options behind (household answers, rooms,
        # masks, the history pace): they come now, once; what is set on the HAN already wins
        from ..takeover import import_entry
        _data, imported = import_entry(old)
        hass.config_entries.async_update_entry(entry, data={**entry.data, LEARNING_OPTIONS_TAKEN: True},
                                               options={**imported, **entry.options})
    # before Cozify HAN 1.1.0 one database served every HAN: it belongs to an entry that learned
    sources = [han_db(hass, old_id), *([han_legacy_db(hass)] if old is not None and old.options.get("appliance_learning") else [])]
    if await hass.async_add_executor_job(move_db, sources, db_path(hass, entry.entry_id)):
        _LOGGER.info("The appliance learning database of Cozify HAN %s moved here", old_id)
    if old is None:
        return
    reg = er.async_get(hass)
    moved = 0
    old_devices: set[str] = set()
    for e in learning_entities(hass, old_id):
        new_id = f"{entry.entry_id}_{e.unique_id[len(old_id) + 1:]}"
        if reg.async_get_entity_id(e.domain, DOMAIN, new_id) is not None:
            continue                # made here already (a take-over that was interrupted)
        move_entity(reg, e, entry, new_id, new_device_of(hass, e.device_id))
        if e.device_id:
            old_devices.add(e.device_id)
        moved += 1
    # the old HAN's device, empty now, lets go of the old entry (the HAN entry has the device of its own)
    dev_reg = dr.async_get(hass)
    for device_id in old_devices:
        if (dev := dev_reg.async_get(device_id)) is not None and (new := new_device_of(hass, device_id)):
            finish_device(hass, dev, new)
    if moved:
        _LOGGER.info("Took over %s appliance learning entities from Cozify HAN", moved)


# --- appliance learning entries of the 1.0.0 release candidates --------------------------------------
#
# A release candidate learned a Cozify HAN or a meter behind a hub in an appliance learning entry of its own
# (kind energy, source han or hub). That meter learns by itself now: the entry's database, entities (with
# their entity ids) and options go to the meter's own learning, `{key}_<same suffix>`, before that learning
# starts. It runs at the meter's setup and at the old entry's, whichever comes first; the old entry is then
# removed (energy/__init__.py).

def rc_target(hass: HomeAssistant, old) -> tuple | None:
    """The host entry and learning key an old entry's learning goes to; None when the meter learns no more
    (its entry gone, or a hub meter that is not a 3-phase meter)."""
    from .const import KIND, KIND_HAN, KIND_HUB, METER_DEVICE, METER_ENTRY, SOURCE, SOURCE_HAN, SOURCE_HUB

    host = hass.config_entries.async_get_entry(old.data.get(METER_ENTRY) or "")
    if host is None or host.domain != DOMAIN:
        return None
    source, kind = old.data.get(SOURCE), host.data.get(KIND)
    if source == SOURCE_HAN and kind == KIND_HAN:
        return host, host.entry_id
    device_id = old.data.get(METER_DEVICE)
    reg = er.async_get(hass)
    if source == SOURCE_HUB and kind == KIND_HUB and device_id and all(
            reg.async_get_entity_id("sensor", DOMAIN, f"hub_{device_id}_phase_power_{i}") for i in (1, 2, 3)):
        return host, f"hub_{device_id}"
    return None


def rc_entries(hass: HomeAssistant, host) -> list:
    """The release candidates' learning entries of a host entry's meters."""
    from .const import KIND, KIND_ENERGY, METER_ENTRY, SOURCE, SOURCE_HAN, SOURCE_HUB

    return [e for e in hass.config_entries.async_entries(DOMAIN)
            if e.data.get(KIND) == KIND_ENERGY and e.data.get(SOURCE) in (SOURCE_HAN, SOURCE_HUB)
            and e.data.get(METER_ENTRY) == host.entry_id]


def _meter_device_id(hass: HomeAssistant, host, key: str) -> str | None:
    """The meter's device, which the learning's entities are on: the HAN's (a HAN entry has one device), or
    the hub meter's."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), host.entry_id)
    if key == host.entry_id:
        return devices[0].id if len(devices) == 1 else None
    from ..hub.han_link import hub_identifier
    wanted = (DOMAIN, hub_identifier(key[len("hub_"):]))
    return next((d.id for d in devices if wanted in d.identifiers), None)


async def async_adopt(hass: HomeAssistant, old) -> bool:
    """Bring an old learning entry's database, entities and options to its meter's learning (idempotent).
    True when there was a meter to bring them to."""
    target = rc_target(hass, old)
    if target is None:
        return False
    host, key = target
    # the meter's setup and the old entry's may run at the same time: one move per meter at a time, and the
    # second finds the first one's move done
    locks = hass.data.setdefault(DOMAIN, {}).setdefault("adopt_locks", {})
    async with locks.setdefault(key, asyncio.Lock()):
        await _async_adopt(hass, old, host, key)
    return True


async def _async_adopt(hass: HomeAssistant, old, host, key: str) -> None:
    from .const import PRICE
    from .learning import ENABLED, METERS
    from .nilm_runtime import db_path

    moved = await hass.async_add_executor_job(move_db, [db_path(hass, old.entry_id)], db_path(hass, key)) is not None
    reg = er.async_get(hass)
    prefix = f"{old.entry_id}_"
    for e in er.async_entries_for_config_entry(reg, old.entry_id):
        suffix = (e.unique_id or "")[len(prefix):] if (e.unique_id or "").startswith(prefix) else ""
        if not suffix.startswith(LEARNING_PREFIXES):
            continue
        new_id = f"{key}_{suffix}"
        if reg.async_get_entity_id(e.domain, DOMAIN, new_id) is not None:
            continue                # made by the meter's learning already
        reg.async_update_entity(e.entity_id, config_entry_id=host.entry_id, new_unique_id=new_id,
                                device_id=_meter_device_id(hass, host, key))
        moved = True
    # the learning's options come along (also when nothing else had to move: a learning that was off stays
    # off); the meter's own, and anything set there already, win
    learned = {k: v for k, v in old.options.items() if k not in ("appliance_learning", "guide_done")}
    if old.options.get("appliance_learning") is False:
        learned[ENABLED] = False
    if old.data.get(PRICE):
        learned[PRICE] = old.data[PRICE]         # the price sensor picked for the old entry
    if learned:
        options = dict(host.options)
        if key == host.entry_id:
            options = {**learned, **options}
        else:
            meters = dict(options.get(METERS) or {})
            device_id = key[len("hub_"):]
            meters[device_id] = {**learned, **(meters.get(device_id) or {})}
            options[METERS] = meters
        if hass.config_entries.async_update_entry(host, options=options) or moved:
            _LOGGER.info("The appliance learning of %s moved to the meter's own learning", old.title)


async def async_adopt_all(hass: HomeAssistant, host) -> None:
    """At a meter's setup, before its learning starts: what release candidates' entries learned for it."""
    for old in rc_entries(hass, host):
        await async_adopt(hass, old)


# --- a HAN that learned behind a hub, added directly ------------------------------------------------------
#
# A Cozify HAN the hub reads learns as a meter behind the hub (`hub_<reader id>`) until it is added as a
# Cozify HAN (the hub's repair notice suggests it). Then the HAN entry learns it: the database, the learning's
# settings and its entities (same entity ids) move from the hub's learning to the HAN's, at the HAN's setup,
# before its learning starts. The hub's own clean-up of the reader's device leaves the learning entities alone
# (hub/__init__.py), so whichever runs first, nothing is lost.

def _reader_keys(hass: HomeAssistant, han_entry) -> list[tuple]:
    """(hub entry, reader device id) of every hub's reader that is this HAN."""
    from ..common import entries
    from ..hub.han_link import HAN_READER, han_serial
    from .const import KIND_HUB

    han = getattr(han_entry, "runtime_data", None)
    info = getattr(han, "device_info", None) or {}
    uuid = str(han_entry.unique_id or info.get("uuid") or "").lower()
    serial = str(info.get("serial") or "").upper()
    dev_reg = dr.async_get(hass)
    found: dict[tuple, None] = {}
    for hub in entries(hass, KIND_HUB):
        devices = ((getattr(getattr(hub, "runtime_data", None), "data", None) or {}).get("devices") or {})
        for device_id, device in devices.items():
            if device.get("type") != HAN_READER:
                continue
            uuids = {str(device["uuid"]).lower()} if device.get("uuid") else (
                {str(device["id"]).lower()} if device.get("id") else set())
            if (uuid and uuid in uuids) or (not device.get("uuid") and serial and han_serial(device) == serial):
                found[(hub, device_id)] = None
        # a hub not set up now: its devices in the registry, by the serial number in their model or name
        for device in dr.async_entries_for_config_entry(dev_reg, hub.entry_id):
            for domain, ident in device.identifiers:
                if domain == DOMAIN and str(ident).startswith("hub_") and serial and \
                        han_serial({"model": device.model, "name": device.name}) == serial:
                    found[(hub, str(ident)[len("hub_"):])] = None
    return list(found)


async def async_adopt_hub_reader(hass: HomeAssistant, han_entry) -> None:
    """At a Cozify HAN's setup, before its learning starts: what a hub learned of this HAN comes here."""
    for hub, device_id in _reader_keys(hass, han_entry):
        locks = hass.data.setdefault(DOMAIN, {}).setdefault("adopt_locks", {})
        async with locks.setdefault(han_entry.entry_id, asyncio.Lock()):
            await _async_adopt_reader(hass, han_entry, hub, device_id)


async def _async_adopt_reader(hass: HomeAssistant, han_entry, hub, device_id: str) -> None:
    from homeassistant.helpers.entity_platform import async_get_platforms

    from .learning import METERS, async_stop, get
    from .nilm_runtime import db_path

    key = f"hub_{device_id}"
    reg = er.async_get(hass)
    prefix = f"{key}_"
    moving = [e for e in er.async_entries_for_config_entry(reg, hub.entry_id)
              if (e.unique_id or "").startswith(prefix) and e.unique_id[len(prefix):].startswith(LEARNING_PREFIXES)]
    # the hub still runs that learning: its entities go first, then it stops (its database closes)
    running = {e.entity_id for e in moving}
    for platform in async_get_platforms(hass, DOMAIN):
        if platform.config_entry is not None and platform.config_entry.entry_id == hub.entry_id:
            for entity_id in [eid for eid in platform.entities if eid in running]:
                await platform.async_remove_entity(entity_id)
    if (learning := get(hass, key)) is not None:
        await async_stop(hass, learning)
    moved = await hass.async_add_executor_job(move_db, [db_path(hass, key)], db_path(hass, han_entry.entry_id))
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), han_entry.entry_id)
    han_device = devices[0].id if len(devices) == 1 else None
    for e in moving:
        new_id = f"{han_entry.entry_id}_{e.unique_id[len(prefix):]}"
        if reg.async_get_entity_id(e.domain, DOMAIN, new_id) is not None:
            continue                # the HAN learns this already
        reg.async_update_entity(e.entity_id, config_entry_id=han_entry.entry_id, new_unique_id=new_id,
                                device_id=han_device)
    meters = dict(hub.options.get(METERS) or {})
    settings = meters.pop(device_id, None)
    if settings:
        # the learning's settings come along (the HAN's own win; a role was the hub meter's, not the HAN's)
        learned = {k: v for k, v in settings.items() if k != "learning_role"}
        hass.config_entries.async_update_entry(han_entry, options={**learned, **han_entry.options})
        hass.config_entries.async_update_entry(hub, options={**hub.options, METERS: meters})
    if moved or moving or settings:
        _LOGGER.info("The appliance learning of the HAN behind %s moved to its Cozify HAN entry", hub.title)
