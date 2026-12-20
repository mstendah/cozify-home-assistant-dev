"""Appliance learning on top of the integration's meters.

Appliance learning is not a device or an entry of its own: it is something the integration brings to the
meters it already has. One *learning* is the appliance learning of one meter, hosted by the entry the meter
belongs to, and its entities are on that meter's own device:

| Meter | Host entry | Key (unique id prefix, database name) | Options |
|---|---|---|---|
| a Cozify HAN | the HAN entry | the HAN entry id | the HAN entry's options |
| a 3-phase meter behind a Cozify HUB | the hub entry | `hub_{device id}` | `options["meters"][device id]` |
| another meter's sensors (explicit) | its appliance learning entry | that entry id | that entry's options |

A learning starts by itself when its meter is set up (on by default) and is turned off per meter (the switch
or the options, both `learning` in the options). Plugs, relays and thermostats are never learned: they are
hints and known loads of the learnings.

**Roles.** One Home Assistant is one home, with exactly one *main meter* (the whole connection). Every other
learning meter is a *group circuit* (a sub-circuit: its readings are subtracted from the main meter's, so a
load is learned once, by the meter closest to it) or a *whole-connection duplicate* (it measures the same
connection as the main meter: compared with it, not subtracted). By default the first Cozify HAN is the
main meter and every other meter a group circuit; without a HAN, the first meter is. A meter's options
change its role, and choosing a new main meter makes the old one a group circuit (`async_set_role`). Every
learning meter learns its own loads, whatever its role.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from ..common import entries
from .const import DOMAIN, KIND, KIND_ENERGY, KIND_HAN, KIND_HUB, METER_DEVICE, METER_ENTRY, NAME, SOURCE
from .const import PRICE, SOURCE_HAN, SOURCE_HUB
from .source import HUB_PHASE_KEYS, LiveSource, Meter, resolve

_LOGGER = logging.getLogger(__name__)

ENABLED = "learning"            # option: the learning of this meter runs (default on)
SHOWN = "show_in_dashboard"     # option: the meter has a tab in the Cozify Energy dashboard (default on)
ROLE = "learning_role"          # option: main, group or duplicate (default: see roles())
ROLE_MAIN, ROLE_GROUP, ROLE_DUPLICATE = "main", "group", "duplicate"
ROLES = (ROLE_MAIN, ROLE_GROUP, ROLE_DUPLICATE)
METERS = "meters"               # a hub entry's options: per meter device id, that meter's learning options
GROUP_STALE_S = 90.0            # a group circuit's reading older than this is not known (a hub polls every 10-30 s)

_REGISTRY = "learnings"         # hass.data[DOMAIN]: key -> Learning, every learning set up now
_ADDERS = "learning_adders"     # hass.data[DOMAIN]: (host entry id, platform) -> async_add_entities

# The platforms whose entities a learning has, and the module of each
PLATFORMS = ("sensor", "binary_sensor", "select", "text", "button", "switch")


@dataclass(eq=False)
class LearningData:
    """What runs for one learning (Learning.runtime_data)."""

    meter: Meter | None
    role: str
    nilm: Any = None                    # the learning runtime (nilm_runtime.NilmRuntime); None when off
    live: LiveSource | None = None      # the meter's live readings
    # the main meter: group circuits not subtracted now because they have been silent (key -> since, wall clock)
    silent_groups: dict[str, float] = field(default_factory=dict)
    twin_since: float | None = None     # a group circuit that reads the same as the main meter since (monotonic)
    twin_levels: set = field(default_factory=set)


class Learning:
    """One meter's appliance learning. It stands where the learning code expects a config entry: `entry_id` is
    the learning's key (unique ids `{key}_{name}`, the database `cozify_appliances_{key}.db`), `options` its own
    options, `data` where its readings come from; the host entry's lifetime is its lifetime."""

    def __init__(self, host: ConfigEntry, key: str, data: dict, device: DeviceInfo, name: str,
                 object_prefix: str, device_id: str | None = None) -> None:
        self.host = host
        self.key = key
        self.data = data
        self.device_info = device
        self.name = name
        self.object_prefix = object_prefix      # entity ids: <domain>.<prefix>_<English name>
        self.device_id = device_id              # the hub's own id of the meter (a hub meter only)
        self.runtime_data: LearningData | None = None
        self.auto_off = False                   # a duplicate reading: off unless the user switched it on (see _default_off)

    # --- where the learning code expects a config entry ---------------------------------------------
    @property
    def entry_id(self) -> str:
        return self.key

    @property
    def host_id(self) -> str:
        return self.host.entry_id

    @property
    def domain(self) -> str:
        return DOMAIN

    @property
    def options(self) -> dict:
        if self.host.data.get(KIND) == KIND_HUB:
            return dict((self.host.options.get(METERS) or {}).get(self.device_id) or {})
        return dict(self.host.options)

    @property
    def title(self) -> str:
        return self.host.title if self.host.data.get(KIND) == KIND_ENERGY else self.name

    @property
    def state(self):
        return self.host.state

    @property
    def disabled_by(self):
        return self.host.disabled_by

    def async_on_unload(self, func) -> None:
        self.host.async_on_unload(func)

    def async_create_background_task(self, hass: HomeAssistant, target, name: str, eager_start: bool = True):
        return self.host.async_create_background_task(hass, target, name, eager_start)

    # what runs, as the learning code reads it from an entry's runtime data (entry.runtime_data.nilm ...)
    @property
    def nilm(self):
        return getattr(self.runtime_data, "nilm", None)

    @property
    def live(self) -> LiveSource | None:
        return getattr(self.runtime_data, "live", None)

    @property
    def meter(self) -> Meter | None:
        return getattr(self.runtime_data, "meter", None)

    # --- options --------------------------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self.options.get(ENABLED, not self.auto_off))

    @property
    def shown(self) -> bool:
        return bool(self.options.get(SHOWN, True))

    def host_options(self, changes: dict, base: dict | None = None) -> dict:
        """The host entry's options (or `base`) with this learning's options changed; None removes one."""
        def merged(old: dict) -> dict:
            out = {**old, **changes}
            return {k: v for k, v in out.items() if v is not None}
        options = dict(self.host.options if base is None else base)
        if self.host.data.get(KIND) == KIND_HUB:
            meters = dict(options.get(METERS) or {})
            meters[self.device_id] = merged(meters.get(self.device_id) or {})
            options[METERS] = meters
            return options
        return merged(options)


@callback
def async_save_quietly(hass: HomeAssistant, learning, changes: dict) -> None:
    """Change a learning's options without starting its meter's entry again (what the dashboard's fields keep,
    such as an appliance's make, model and type): the host's update listener compares the options with the ones
    it was loaded with, so those are changed too."""
    host = getattr(learning, "host", learning)
    options = learning.host_options(changes) if hasattr(learning, "host_options") else {**learning.options, **changes}
    loaded = getattr(host, "runtime_data", None)
    if loaded is not None:
        # a Cozify HAN's HanData and a Cozify HUB's coordinator keep `options`, another meter's Learning
        # `loaded_options`
        setattr(loaded, "loaded_options" if isinstance(loaded, Learning) else "options", dict(options))
    hass.config_entries.async_update_entry(host, options=options)


# --- the learnings of an entry ---------------------------------------------------------------------

def han_learning(entry: ConfigEntry) -> Learning:
    """A Cozify HAN entry's learning, on the HAN's device (identified as the HAN's entities identify it)."""
    from ..han.coordinator import HanData

    han = getattr(entry, "runtime_data", None)
    identifiers = set(han.device_identifiers) if isinstance(han, HanData) and han.device_identifiers else set()
    if not identifiers:
        info = getattr(han, "device_info", None) or {}
        identifiers = {(DOMAIN, info.get("mac", entry.entry_id))}
    data = {SOURCE: SOURCE_HAN, METER_ENTRY: entry.entry_id}
    if entry.options.get(PRICE):
        data[PRICE] = entry.options[PRICE]      # a price sensor picked for the learning goes before the HAN's
    return Learning(entry, entry.entry_id, data, DeviceInfo(identifiers=identifiers), entry.title, "Cozify HAN")


def is_hub_meter(device: dict) -> bool:
    """A device behind a hub whose loads are learned: a meter of three phases (a Cozify HAN the hub reads, a
    3-phase energy meter). Plugs, relays and thermostats that measure their own power are not: they are hints
    and known loads of the learnings."""
    return all(device.get(k) is not None for k in HUB_PHASE_KEYS)


def hub_learnings(entry: ConfigEntry) -> list[Learning]:
    """A Cozify HUB entry's learnings: one per 3-phase meter behind it, on the meter's device. A reader that a
    Cozify HAN entry shows is that HAN's (its HAN entry learns)."""
    from ..hub.han_link import has_han_entry, hub_identifier

    coordinator = getattr(entry, "runtime_data", None)
    devices = ((getattr(coordinator, "data", None) or {}).get("devices") or {})
    links = getattr(coordinator, "han_links", {}) or {}
    hass = getattr(coordinator, "hass", None)
    out = []
    for device_id, device in sorted(devices.items(), key=lambda kv: (str(kv[1].get("name") or kv[0]).lower(), kv[0])):
        if device_id in links or not is_hub_meter(device) or (hass is not None and has_han_entry(hass, device)):
            continue
        name = str(device.get("name") or device_id)
        data = {SOURCE: SOURCE_HUB, METER_ENTRY: entry.entry_id, METER_DEVICE: device_id}
        if price := ((entry.options.get(METERS) or {}).get(device_id) or {}).get(PRICE):
            data[PRICE] = price
        out.append(Learning(entry, f"hub_{device_id}", data,
                            DeviceInfo(identifiers={(DOMAIN, hub_identifier(device_id))}), name, name, device_id))
    return out


def energy_learning(entry: ConfigEntry) -> Learning:
    """An appliance learning entry of another meter's sensors: that meter's device belongs to another
    integration, so the learning has a device of its own."""
    return Learning(entry, entry.entry_id, dict(entry.data),
                    DeviceInfo(identifiers={(DOMAIN, f"energy_{entry.entry_id}")}, name=NAME, manufacturer="Cozify",
                               model="Appliance learning", entry_type=DeviceEntryType.SERVICE),
                    entry.title, NAME)


# --- every learning, and their roles --------------------------------------------------------------

def registered(hass: HomeAssistant) -> list[Learning]:
    """The learnings set up now (on or off), main meter first, then in the order of roles()."""
    found = hass.data.get(DOMAIN, {}).get(_REGISTRY, {})
    order = {key: i for i, key in enumerate(roles(hass))}
    return sorted(found.values(), key=lambda l: order.get(l.key, len(order)))


def get(hass: HomeAssistant, key: str | None) -> Learning | None:
    return hass.data.get(DOMAIN, {}).get(_REGISTRY, {}).get(key or "")


def _candidates(hass: HomeAssistant) -> list[tuple[str, dict]]:
    """Every learning meter of the installation and its options, in the order the main meter is chosen by
    default: the Cozify HANs (oldest first), other meters' appliance learning entries, the meters behind hubs.
    From the entries, not from what happens to be loaded: a hub may start before the HAN."""
    out: list[tuple[str, dict]] = []
    for entry in entries(hass, KIND_HAN):
        if entry.disabled_by is None:
            out.append((entry.entry_id, dict(entry.options)))
    for entry in entries(hass, KIND_ENERGY):
        if entry.disabled_by is None and entry.data.get(SOURCE) not in (SOURCE_HAN, SOURCE_HUB):
            out.append((entry.entry_id, dict(entry.options)))
    hubs = [l for l in hass.data.get(DOMAIN, {}).get(_REGISTRY, {}).values() if l.host.data.get(KIND) == KIND_HUB]
    order = {e.entry_id: i for i, e in enumerate(entries(hass, KIND_HUB))}
    for learning in sorted(hubs, key=lambda l: (order.get(l.host_id, 0), l.name.lower(), l.key)):
        out.append((learning.key, learning.options))
    return out


def roles(hass: HomeAssistant) -> dict[str, str]:
    """Each learning meter's role. Exactly one main meter: the one chosen in its options, else the first
    meter (the first Cozify HAN). The others are what their options say, a group circuit by default."""
    candidates = _candidates(hass)
    main = next((key for key, options in candidates if options.get(ROLE) == ROLE_MAIN), None)
    if main is None and candidates:
        main = candidates[0][0]
    return {key: ROLE_MAIN if key == main else
            (options.get(ROLE) if options.get(ROLE) in (ROLE_GROUP, ROLE_DUPLICATE) else ROLE_GROUP)
            for key, options in candidates}


def role_of(hass: HomeAssistant, key: str) -> str:
    return roles(hass).get(key, ROLE_MAIN)


@callback
def async_set_role(hass: HomeAssistant, learning: Learning, role: str) -> dict:
    """The host options with a new role for this learning. A new main meter makes the meter that was chosen as
    the main meter before a group circuit (other entries are changed here); there is only one."""
    base = None
    if role == ROLE_MAIN:
        for entry in [*entries(hass, KIND_HAN), *entries(hass, KIND_ENERGY), *entries(hass, KIND_HUB)]:
            demoted = _demoted(entry, learning.key)
            if entry.entry_id == learning.host_id:
                base = demoted
            elif demoted is not None:
                hass.config_entries.async_update_entry(entry, options=demoted)
    return learning.host_options({ROLE: role}, base)


def _demoted(entry: ConfigEntry, but: str) -> dict | None:
    """The entry's options with every meter chosen as the main meter, except `but`, made a group circuit;
    None when there is none."""
    options, changed = dict(entry.options), False
    if entry.data.get(KIND) == KIND_HUB:
        meters = {d: dict(o or {}) for d, o in (options.get(METERS) or {}).items()}
        for device_id, meter in meters.items():
            if f"hub_{device_id}" != but and meter.get(ROLE) == ROLE_MAIN:
                meter[ROLE], changed = ROLE_GROUP, True
        options[METERS] = meters
    elif entry.entry_id != but and options.get(ROLE) == ROLE_MAIN:
        options[ROLE], changed = ROLE_GROUP, True
    return options if changed else None


# --- the platforms ---------------------------------------------------------------------------------

async def async_setup_platform(platform: str, hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    """Every platform of every entry passes here (kinds.platform): the learnings' entities are added through
    it when the learnings start, after the meter's own entities exist."""
    adders = hass.data.setdefault(DOMAIN, {}).setdefault(_ADDERS, {})
    adders[(entry.entry_id, platform)] = async_add_entities

    @callback
    def _forget() -> None:
        if adders.get((entry.entry_id, platform)) is async_add_entities:
            adders.pop((entry.entry_id, platform), None)

    entry.async_on_unload(_forget)


def _with_ids(add, learning: Learning, platform: str):
    """Entity ids from the meter and the English name, `sensor.cozify_han_appliance_learning_status` on a Cozify
    HAN as in Cozify HAN 1.1, whatever the device has been named."""
    from homeassistant.util import slugify

    def _add(new_entities, *args, **kwargs):
        new = list(new_entities)
        for entity in new:
            if entity.entity_id is None and (object_id := entity.suggested_object_id):
                entity.entity_id = f"{platform}.{slugify(f'{learning.object_prefix} {object_id}')}"
        return add(new, *args, **kwargs)

    return _add


def _module(platform: str):
    from . import binary_sensor, button, select, sensor, switch, text
    return {"sensor": sensor, "binary_sensor": binary_sensor, "select": select, "text": text, "button": button,
            "switch": switch}[platform]


def _default_off(hass: HomeAssistant, learning: Learning) -> bool:
    """Whether a learning that the user has not switched on or off yet stays off, because the same consumption is
    learned elsewhere: a HAN that a hub reads (the HAN is read directly by its own entry; the user can still
    switch the hub's reading on). (A second Cozify HAN
    is a group circuit by default; one that shows the same consumption is given the role Duplicate.)"""
    if learning.host.data.get(KIND) == KIND_HUB:
        from ..hub.han_link import HAN_READER, han_serial
        devices = ((getattr(learning.host.runtime_data, "data", None) or {}).get("devices") or {})
        device = devices.get(learning.device_id) or {}
        return device.get("type") == HAN_READER or han_serial(device) is not None
    return False


TWIN_MIN_W = 300.0              # readings below this say nothing: both meters idle
TWIN_TOL = 0.05                 # the totals agree within this share
TWIN_S = 1200.0                 # ... for this long, over at least TWIN_LEVELS different loads
TWIN_LEVELS = 3


def _twin_issue(learning: Learning) -> str:
    return f"same_connection_{learning.key}"


def _twin_sample(hass: HomeAssistant, learning: Learning, p: list[float]) -> None:
    """A group circuit whose total keeps equal to the main meter's, through different loads, measures the same
    connection: ask the user to give it the role "the whole connection again" (a reference, not a second learner)."""
    from homeassistant.helpers import issue_registry as ir

    data = learning.runtime_data
    main = get(hass, next((k for k, r in roles(hass).items() if r == ROLE_MAIN), None))
    if data is None:
        return
    if data.role != ROLE_GROUP or main is None or main is learning or main.live is None or main.live.latest is None:
        ir.async_delete_issue(hass, DOMAIN, _twin_issue(learning))
        return
    now, (stamp, other, _q) = time.monotonic(), main.live.latest
    mine, theirs = sum(p), sum(other)
    if now - stamp > 30 or max(mine, theirs) < TWIN_MIN_W:
        return
    if abs(mine - theirs) > TWIN_TOL * max(mine, theirs):
        data.twin_since, data.twin_levels = None, set()
        ir.async_delete_issue(hass, DOMAIN, _twin_issue(learning))
        return
    data.twin_since = data.twin_since if data.twin_since is not None else now
    data.twin_levels.add(round(mine / 200.0))
    if now - data.twin_since >= TWIN_S and len(data.twin_levels) >= TWIN_LEVELS:
        ir.async_create_issue(hass, DOMAIN, _twin_issue(learning), is_fixable=False,
                              severity=ir.IssueSeverity.WARNING, translation_key="same_connection",
                              translation_placeholders={"meter": learning.title, "main": main.title})


# --- starting and stopping ------------------------------------------------------------------------

async def async_start(hass: HomeAssistant, learning: Learning, meter: Meter | None = None) -> None:
    """Start one learning (the host's platforms are set up). Off: only its switch. A meter whose sensors are
    not there yet (disabled by the user) gets no learning until the host is set up again."""
    hass.data.setdefault(DOMAIN, {}).setdefault(_REGISTRY, {})[learning.key] = learning
    learning.auto_off = _default_off(hass, learning)
    role = role_of(hass, learning.key)
    learning.runtime_data = data = LearningData(meter=None, role=role)
    if learning.enabled:
        data.meter = meter or resolve(hass, learning.data)
        if data.meter is None:
            _LOGGER.warning("Appliance learning of %s waits for the meter's power sensors", learning.title)
        else:
            from .nilm_runtime import async_setup_nilm
            from . import describe
            from .nilm.signatures import load_models
            from .report import async_setup_report
            await hass.async_add_executor_job(load_models)      # the catalogues are read once, outside the loop
            await hass.async_add_executor_job(describe._words)
            async_setup_report(hass)
            from .library_sync import async_setup_library
            await async_setup_library(hass)     # the shared appliance library, read into the learning below
            rt = await async_setup_nilm(hass, learning, data.meter)
            if rt is not None:
                adjust = _subtract_groups(hass, learning.key) if role == ROLE_MAIN else None
                if role == ROLE_MAIN:
                    rt.history_groups = lambda: _group_sensors(hass, learning.key)
                async def feed(p, q=None, _rt=rt, _learning=learning):
                    await _rt.async_feed(p, q)
                    _twin_sample(hass, _learning, p)

                try:        # what was taught in the other learnings of this home (production, dev copies)
                    await rt.async_share_teaching(announce=False)
                except Exception as err:  # noqa: BLE001 - sharing is a help; the learning starts without it
                    _LOGGER.debug("Could not share the teaching: %r", err)
                try:        # the loads already on (a heater that came on before a restart) are not lost
                    async with asyncio.timeout(60):
                        await rt.async_restore_open()
                except Exception as err:  # noqa: BLE001 - the recorder may be busy; live detection still works
                    _LOGGER.debug("Could not look for loads already on: %r", err)
                live = LiveSource(hass, data.meter, feed, adjust=adjust)
                rt.live = data.live = live
                live.start()
    adders = hass.data[DOMAIN].get(_ADDERS, {})
    for platform in PLATFORMS:
        if (add := adders.get((learning.host_id, platform))) is not None:
            await _module(platform).async_setup_entry(hass, learning, _with_ids(add, learning, platform))
    from .houses import update_issue
    update_issue(hass)
    from .dashboard import async_setup_dashboard
    await async_setup_dashboard(hass)
    async_check_roles(hass)


async def async_stop(hass: HomeAssistant, learning: Learning) -> None:
    """Stop one learning (after the host's platforms have unloaded)."""
    from .library_sync import release_library

    found = hass.data.get(DOMAIN, {}).get(_REGISTRY, {})
    if found.get(learning.key) is learning:
        found.pop(learning.key)
    data = learning.runtime_data
    if data is None:
        return
    if data.live is not None:
        data.live.stop()
        data.live = None
    if data.nilm is not None:
        await data.nilm.async_stop()
        data.nilm = None
    release_library(hass, learning.key)     # the shared library's pull stops with the last learning


async def async_start_all(hass: HomeAssistant, entry: ConfigEntry, learnings: list[Learning],
                          meter: Meter | None = None) -> None:
    """Start the learnings of a host entry (its platforms are set up), and stop them when it unloads."""
    entry_learnings = list(learnings)

    async def _stop_all() -> None:
        for learning in entry_learnings:
            await async_stop(hass, learning)
        # a meter disabled (no removal hook runs) can make another the main meter; not while stopping
        if not hass.is_stopping:
            async_check_roles(hass)

    entry.async_on_unload(_stop_all)
    # all of them known first: the roles are decided with every meter of the entry (a hub's second meter
    # chosen as the main meter), not one at a time, which would start them again and again
    registry = hass.data.setdefault(DOMAIN, {}).setdefault(_REGISTRY, {})
    for learning in entry_learnings:
        registry[learning.key] = learning
    for learning in entry_learnings:
        await async_start(hass, learning, meter)


@callback
def async_check_roles(hass: HomeAssistant) -> None:
    """A meter added, removed or given a new role can change the others' roles (a new first HAN, the main meter
    chosen elsewhere): a learning that runs in a role it no longer has starts again in the right one."""
    now = roles(hass)
    reload: set[str] = set()
    for learning in hass.data.get(DOMAIN, {}).get(_REGISTRY, {}).values():
        data = learning.runtime_data
        if data is not None and learning.key in now and now[learning.key] != data.role:
            reload.add(learning.host_id)
    for entry_id in reload:
        _LOGGER.debug("The meters' roles changed; %s starts again", entry_id)
        hass.config_entries.async_schedule_reload(entry_id)


# --- group circuits are subtracted from the main meter ---------------------------------------------

def _subtract_groups(hass: HomeAssistant, main_key: str):
    """The main meter's reading less the group circuits' (per phase), so a load behind a group circuit is
    learned once, by its own meter. A group circuit whose reading is not known now makes the main meter's
    reading unknown too: skipped, never guessed. A duplicate is never subtracted."""

    from .nilm_runtime import subtract

    def adjust(p: list[float], q: list[float] | None):
        now = time.monotonic()
        main = get(hass, main_key)
        silent = getattr(getattr(main, "runtime_data", None), "silent_groups", None)
        readings = []
        for key, data in _groups(hass, main_key):
            latest = data.live.latest if data.live is not None else None
            if latest is None or now - latest[0] > GROUP_STALE_S:
                # silent (a hub offline): the main meter learns on without subtracting it, until it is back
                if silent is not None and key not in silent:
                    silent[key] = time.time()
                    _LOGGER.info("Group circuit %s is silent; it is not subtracted until it reports again", key)
                continue
            if silent is not None and silent.pop(key, None) is not None:
                _LOGGER.info("Group circuit %s reports again; it is subtracted again", key)
            readings.append(latest[1])
        if not readings:
            return p, q
        meter = getattr(getattr(main, "runtime_data", None), "meter", None)
        if meter is not None and meter.phases != 3:     # one total power, read as [total, 0, 0]
            return [*subtract(p[:1], readings), *p[1:]], q
        return subtract(p, readings), q

    return adjust


def _groups(hass: HomeAssistant, main_key: str) -> list[tuple[str, LearningData]]:
    """The running group circuits of 3 phases (one of one total power: which phase it is on is not known)."""
    out = []
    for learning in hass.data.get(DOMAIN, {}).get(_REGISTRY, {}).values():
        data = learning.runtime_data
        if learning.key == main_key or data is None or data.role != ROLE_GROUP or data.live is None:
            continue
        if data.meter is not None and data.meter.phases == 3:
            out.append((learning.key, data))
    return out


def _group_sensors(hass: HomeAssistant, main_key: str) -> list[dict]:
    """The group circuits' phase power and export sensors, for learning from history."""
    return [{"power": list(data.meter.power), "export": list(data.meter.export)}
            for _key, data in _groups(hass, main_key)]


def compare(hass: HomeAssistant, learning: Learning) -> float | None:
    """A whole-connection duplicate's total power less the main meter's (W), None when either is not known."""
    data = learning.runtime_data
    main = next((l for l in hass.data.get(DOMAIN, {}).get(_REGISTRY, {}).values()
                 if l.runtime_data is not None and l.runtime_data.role == ROLE_MAIN), None)
    mine = data.live.latest if data is not None and data.live is not None else None
    theirs = main.runtime_data.live.latest if main is not None and main.runtime_data.live is not None else None
    now = time.monotonic()
    if mine is None or theirs is None or now - mine[0] > GROUP_STALE_S or now - theirs[0] > GROUP_STALE_S:
        return None
    return round(sum(mine[1]) - sum(theirs[1]), 1)


def identifiers_of(info) -> tuple:
    """A DeviceInfo's identifiers: a dict up to Home Assistant 2026.11, a dataclass from 2026.12 on (whose
    dict-style reading is deprecated)."""
    ids = info.get("identifiers") if isinstance(info, dict) else getattr(info, "identifiers", None)
    return tuple(ids) if isinstance(ids, (set, frozenset, list, tuple)) else ()


def meter_device(hass: HomeAssistant, learning: Learning) -> dr.DeviceEntry | None:
    """The device the learning's entities are on."""
    reg = dr.async_get(hass)
    for identifier in identifiers_of(learning.device_info):
        if hasattr(reg, "async_get_device_by_identifier"):
            if (device := reg.async_get_device_by_identifier(identifier, learning.host_id)) is not None:
                return device
        elif (device := reg.async_get_device(identifiers={identifier})) is not None:
            return device
    return None
