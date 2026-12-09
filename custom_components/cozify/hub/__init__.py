"""A Cozify HUB entry (kind "hub"): an ION, ZEN or DIN hub on the local network and the devices behind it.

Every 3-phase meter behind the hub learns appliances (../energy/learning.py), on by default: the learning's
entities are on the meter's device, and its options are the entry's `options["meters"][device id]`.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er, translation
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval

from .api import CozifyHubApi, CozifyHubApiError, hub_mac
from .const import (
    API_ENVIRONMENT_PRODUCTION,
    CONF_API_ENVIRONMENT,
    CONF_CLOUD_TOKEN,
    CONF_CLOUD_URL,
    CONF_CONNECTION_MODE,
    CONF_HUB_HOST,
    CONF_HUB_ID,
    CONF_HUB_NAME,
    CONF_HUB_TOKEN,
    CONF_HUB_VERSION,
    CONNECTION_MODE_CLOUD,
    CONNECTION_MODE_LOCAL,
    DOMAIN,
    MANUFACTURER,
)
from homeassistant.exceptions import ConfigEntryNotReady

from .connection import (
    LOCAL_SEARCH_INTERVAL,
    RETRY_AFTER_HONOURED,
    SESSION_CHECK_INTERVAL,
    FAILED,
    SESSION_SETUP_CLOUD_TIMEOUT,
    SESSION_SETUP_TIMEOUT_S,
    async_keep_session,
    hub_key_expired,
    async_clear_refusal,
    async_find_local,
    async_refusal,
    async_use_local,
    remote_not_ready,
)
from .coordinator import CozifyHubCoordinator
from .dashboard import async_setup_dashboard
from ..common import release_device
from ..takeover import async_take_over
from .han_link import HAN_READER, find_han_device, han_serial, hub_device, hub_identifier
from .readonly import is_read_only, platforms_for

_LOGGER = logging.getLogger(__name__)

type CozifyHubConfigEntry = ConfigEntry[CozifyHubCoordinator]

async def async_setup_entry(hass: HomeAssistant, entry: CozifyHubConfigEntry) -> bool:
    """Set up a Cozify HUB."""
    # the registry entries of an imported Cozify HUB move here before anything creates entities
    await async_take_over(hass, entry)
    # ... and what release candidates' appliance learning entries learned for its meters
    from ..energy.takeover import async_adopt_all
    await async_adopt_all(hass, entry)
    await _renew_session_first(hass, entry)  # an expired key renewed before the hub is asked with it
    session = async_get_clientsession(hass)
    connection_mode = entry.data.get(CONF_CONNECTION_MODE, CONNECTION_MODE_LOCAL)
    if connection_mode == CONNECTION_MODE_CLOUD and (found := await async_find_local(hass, entry)):
        # local first: a remote entry whose hub is now on this network starts local (every setup retry looks too)
        async_use_local(hass, entry, *found)
        connection_mode = CONNECTION_MODE_LOCAL
    if connection_mode == CONNECTION_MODE_CLOUD and not RETRY_AFTER_HONOURED and (refusal := async_refusal(hass, entry)):
        # before Home Assistant 2026.12 setup retries come every 10 min at most: the relay that refused is not asked
        # again before its wait is over (from 2026.12 the retry itself waits, and a reload by the user asks at once)
        raise remote_not_ready(refusal)
    api = CozifyHubApi(
        session=session,
        hub_token=entry.data[CONF_HUB_TOKEN],
        connection_mode=connection_mode,
        hub_host=entry.data.get(CONF_HUB_HOST) if connection_mode == CONNECTION_MODE_LOCAL else None,
        cloud_token=entry.data.get(CONF_CLOUD_TOKEN) if connection_mode == CONNECTION_MODE_CLOUD else None,
        api_environment=entry.data.get(CONF_API_ENVIRONMENT, API_ENVIRONMENT_PRODUCTION),
        hub_version=entry.data.get(CONF_HUB_VERSION),
        cloud_url=entry.data.get(CONF_CLOUD_URL),
        read_only=is_read_only(entry),
    )
    coordinator = CozifyHubCoordinator(
        hass, api,
        hub_name=entry.data.get(CONF_HUB_NAME, "Cozify HUB"),
        connection_mode=connection_mode,
        entry=entry,
    )
    try:
        await api.refresh_version()  # the hub may have been updated since the last start
    except CozifyHubApiError as err:
        _LOGGER.debug("Reading the hub's version failed: %s", err)  # the first refresh reports an unreachable hub
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady as err:
        if coordinator.remote_refused and (refusal := async_refusal(hass, entry)):
            raise remote_not_ready(refusal) from err
        raise
    async_clear_refusal(hass, entry)  # the hub answers: a refusal raised by an earlier setup is over
    # another entry of the account may have renewed the sign-in while this one was setting up
    api.set_tokens(entry.data.get(CONF_CLOUD_TOKEN), entry.data.get(CONF_HUB_TOKEN))
    if api.hub_version and api.hub_version != entry.data.get(CONF_HUB_VERSION):
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_HUB_VERSION: api.hub_version})
    entry.runtime_data = coordinator
    await async_setup_dashboard(hass)    # the dashboard strategy, served once whatever the number of hubs
    from .report import async_setup_report
    async_setup_report(hass)    # report a problem: the mail and file are prepared here, sent by the user
    coordinator.loaded_platforms = platforms_for(entry)  # what was loaded is what is unloaded, whatever the mode is then
    coordinator.hub_device_id = _register_hub_device(hass, entry, api)  # before the platforms: their devices are connected via the hub
    _link_han_readers(hass, coordinator)
    _suggest_han_entries(hass, entry, coordinator)
    was_on = _entity_devices(hass, entry)
    # the English names of the device classes, so that names and entity ids can stay English in any language
    await translation.async_get_translations(hass, "en", "entity_component", set(coordinator.loaded_platforms))
    await hass.config_entries.async_forward_entry_setups(entry, coordinator.loaded_platforms)
    _remove_entities_no_longer_made(hass, entry, coordinator)
    _remove_linked_hub_devices(hass, entry, coordinator)
    _set_linked_visibility(hass, entry, coordinator, was_on)
    changed = _han_change_listener(hass, entry, coordinator)
    entry.async_on_unload(hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, changed))
    changed(None)  # a change while the platforms were set up, before the listener
    if connection_mode == CONNECTION_MODE_CLOUD:
        _search_local_periodically(hass, entry)
    _keep_session_periodically(hass, entry)
    # appliance learning of the meters behind the hub, after their own entities exist
    from ..energy.learning import async_start_all, hub_learnings
    coordinator.options = dict(entry.options)
    entry.async_on_unload(entry.add_update_listener(_options_changed))
    await async_start_all(hass, entry, hub_learnings(entry))
    return True


async def _options_changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """New options (the hub's settings, the learning of a meter): start again. Not for the entry's data, which the
    coordinator and the session upkeep keep up to date (credentials, firmware version, cloud address); a changed
    address or connection mode reloads the entry where it is changed (the options flow, discovery, connection.py)."""
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is not None and getattr(coordinator, "options", None) == dict(entry.options):
        return
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def _renew_session_first(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """At setup, renew the sign-in if due (connection.async_keep_session), waiting at most SESSION_SETUP_TIMEOUT_S
    with a short timeout per cloud: a cloud that does not answer must not hold a local hub up, and the periodic
    check tries again later. What was renewed before the deadline is kept.

    When the renewal did not finish (no answer, or the deadline) and the stored hub key has expired, setup is
    retried rather than asking the hub with a dead key, which would start a reauthentication. A cloud that refuses
    the token goes on: the hub decides, and reauthentication follows if it refuses the key too.
    """
    try:
        async with asyncio.timeout(SESSION_SETUP_TIMEOUT_S):
            result = await async_keep_session(hass, entry, timeout=SESSION_SETUP_CLOUD_TIMEOUT)
    except TimeoutError:
        _LOGGER.debug("Renewing the Cozify sign-in did not finish at setup; trying again later")
        result = FAILED
    except Exception:  # best effort: setup goes on with the stored sign-in
        _LOGGER.exception("Unexpected error renewing the Cozify sign-in at setup")
        result = FAILED
    if result == FAILED and hub_key_expired(entry):
        raise ConfigEntryNotReady("The hub key has expired and the Cozify cloud did not renew it yet")


@callback
def _keep_session_periodically(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Renew the cloud token and hub key before they expire, every SESSION_CHECK_INTERVAL (and at setup, above)."""
    async def check(now: datetime) -> None:
        await async_keep_session(hass, entry)

    entry.async_on_unload(async_track_time_interval(
        hass, check, SESSION_CHECK_INTERVAL, name="Cozify HUB sign-in renewal", cancel_on_shutdown=True))


@callback
def _search_local_periodically(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """While remote, look for the hub on the local network every LOCAL_SEARCH_INTERVAL; found, turn local."""
    switching = False

    async def search(now: datetime) -> None:
        nonlocal switching
        if switching:
            return
        if found := await async_find_local(hass, entry):
            switching = True
            async_use_local(hass, entry, *found)
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(async_track_time_interval(
        hass, search, LOCAL_SEARCH_INTERVAL, name="Cozify HUB local search", cancel_on_shutdown=True))


@callback
def _link_han_readers(hass: HomeAssistant, coordinator: CozifyHubCoordinator) -> None:
    """Find the HANs that are also Cozify HAN entries (see han_link)."""
    coordinator.han_links = _han_links(hass, coordinator)


HAN_DIRECT_ISSUE = "han_direct_"     # issue id prefix: + hub entry id + "_" + the reader's device id


@callback
def _suggest_han_entries(hass: HomeAssistant, entry: ConfigEntry, coordinator: CozifyHubCoordinator) -> None:
    """A Cozify HAN the hub reads, but that is not set up as a Cozify HAN: suggest adding it directly, which gives
    faster and more accurate readings (and its appliance learning). Once it is set up (linked, han_link), the
    suggestion goes; the hub reloads when that happens."""
    reg = ir.async_get(hass)
    prefix = f"{HAN_DIRECT_ISSUE}{entry.entry_id}_"
    wanted = {}
    for device_id, device in (coordinator.data or {}).get("devices", {}).items():
        if device.get("type") == HAN_READER and (serial := han_serial(device)) \
                and device_id not in coordinator.han_links:
            wanted[prefix + device_id] = serial
    for issue_id in [i for (domain, i) in list(reg.issues) if domain == DOMAIN and i.startswith(prefix)]:
        if issue_id not in wanted:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    for issue_id, serial in wanted.items():
        ir.async_create_issue(hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                              severity=ir.IssueSeverity.WARNING, translation_key="han_direct",
                              translation_placeholders={"serial": serial, "hub": entry.title})


@callback
def _clear_han_suggestions(hass: HomeAssistant, entry: ConfigEntry) -> None:
    prefix = f"{HAN_DIRECT_ISSUE}{entry.entry_id}_"
    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain == DOMAIN and issue_id.startswith(prefix):
            ir.async_delete_issue(hass, DOMAIN, issue_id)


def _han_links(hass: HomeAssistant, coordinator: CozifyHubCoordinator) -> dict[str, str]:
    return {
        device_id: han.id
        for device_id, device in coordinator.data["devices"].items()
        if (han := find_han_device(hass, device))
    }


@callback
def _entity_devices(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str | None]:
    return {e.entity_id: e.device_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


@callback
def _set_linked_visibility(hass: HomeAssistant, entry: ConfigEntry, coordinator: CozifyHubCoordinator,
                           was_on: dict[str, str | None]) -> None:
    """When a reader becomes linked, hide the hub's entities of it; when the link is gone, show the ones this
    integration hid. Only at those moments, so a user's own Show or Hide later is kept."""
    ent_reg, linked_to = er.async_get(hass), set(coordinator.han_links.values())
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity.entity_id not in was_on or entity.device_id == was_on[entity.entity_id]:
            continue  # new (created hidden or not) or on the same device as before
        if entity.device_id in linked_to and entity.hidden_by is None:
            ent_reg.async_update_entity(entity.entity_id, hidden_by=er.RegistryEntryHider.INTEGRATION)
        elif entity.device_id not in linked_to and entity.hidden_by is er.RegistryEntryHider.INTEGRATION:
            ent_reg.async_update_entity(entity.entity_id, hidden_by=None)


@callback
def _remove_linked_hub_devices(hass: HomeAssistant, entry: ConfigEntry, coordinator: CozifyHubCoordinator) -> None:
    """An earlier setup made a device of the hub's own for a HAN that is now a Cozify HAN entry: remove the hub's
    measurement entities of it and the device, now that its status entities are on the HAN's device."""
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    for device_id in coordinator.han_links:
        own = hub_device(hass, entry.entry_id, device_id)
        if own is None:
            continue
        learning = (f"hub_{device_id}_nilm_", f"hub_{device_id}_appliance_")
        for entity in _hub_entities(ent_reg, entry, own.id):
            if (entity.unique_id or "").startswith(learning):
                # the reader's learning goes to its Cozify HAN entry (energy/takeover.py): kept, off the device
                ent_reg.async_update_entity(entity.entity_id, device_id=None)
            else:
                ent_reg.async_remove(entity.entity_id)
        if not er.async_entries_for_device(ent_reg, own.id, include_disabled_entities=True):
            release_device(dev_reg, own, entry.entry_id)


def _hub_entities(ent_reg: er.EntityRegistry, entry: ConfigEntry, device_id: str) -> list[er.RegistryEntry]:
    return [e for e in er.async_entries_for_device(ent_reg, device_id, include_disabled_entities=True)
            if e.config_entry_id == entry.entry_id]


def _han_change_listener(hass: HomeAssistant, entry: ConfigEntry, coordinator: CozifyHubCoordinator):
    """Reload when a HAN starts or stops being a Cozify HAN entry, so the hub's entities move to the right
    device."""
    reloading = False

    @callback
    def changed(event) -> None:
        nonlocal reloading
        if reloading or not any(d.get("type") == HAN_READER for d in coordinator.data["devices"].values()):
            return
        if _han_links(hass, coordinator) != coordinator.han_links:
            reloading = True  # one reload for a burst of registry events; the next setup listens anew
            hass.config_entries.async_schedule_reload(entry.entry_id)
    return changed


@callback
def _register_hub_device(hass: HomeAssistant, entry: ConfigEntry, api: CozifyHubApi) -> str | None:
    """The hub itself as a device, identified by its hub id; the devices connected to it point to it.
    Returns the device's registry id (None without a hub id)."""
    hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id
    if not hub_id:
        return None
    mac = hub_mac(hub_id)  # a hub's id carries its MAC address: the device shows as that network device
    registry = dr.async_get(hass)
    connection = (dr.CONNECTION_NETWORK_MAC, dr.format_mac(mac)) if mac else None
    if connection is not None:
        holder = registry.async_get_device(connections={connection})
        if holder is not None and (DOMAIN, hub_identifier(hub_id)) not in holder.identifiers:
            connection = None  # another device (the old integration's, say) still holds this MAC: it keeps it
    return registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, hub_identifier(hub_id))},
        connections={connection} if connection else set(),
        name=api.hub_info.get("name") or entry.data.get(CONF_HUB_NAME) or entry.title,
        manufacturer=MANUFACTURER,
        model="Cozify HUB",
        sw_version=api.hub_version,
    ).id


def _is_scene_rule_or_alarm(unique_id: str, hub_id: str | None) -> bool:
    """A scene, a rule or an alarm of the hub (what the current release makes of them; the older mirrors of a
    rule's state are not these)."""
    return (unique_id.startswith("hub_scene_")
            or (f"hub_{hub_id}_rule_" in unique_id and "_rule_state_" not in unique_id)
            or f"hub_{hub_id}_alarm" in unique_id)


@callback
def _remove_entities_no_longer_made(hass: HomeAssistant, entry: ConfigEntry, coordinator: CozifyHubCoordinator) -> None:
    """Remove the entities an older release made that this one does not (a light's colour temperature read as a
    temperature sensor, a thermostat's separate switch), for devices the hub still has. A device the hub does not
    list right now keeps its entities, and scenes, rules and alarms are never removed here. Generic entities (``hub_{device id}_x_{attribute}``) are never removed here."""
    if is_read_only(entry):
        return  # the controlling entities are not made in this mode; they stay for when it ends
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    present = set(coordinator.data["devices"])
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity.disabled_by:
            continue  # a disabled entity has no state either way; leave it to the user
        if "_nilm_" in (entity.unique_id or "") or "_appliance_" in (entity.unique_id or ""):
            continue  # appliance learning's: added after this, and not at all while the learning is off
        state = hass.states.get(entity.entity_id)
        if state is not None and not state.attributes.get("restored"):
            continue  # made in this setup
        device = dev_reg.async_get(entity.device_id) if entity.device_id else None
        hub_ids = {ident for domain, ident in (device.identifiers if device else ()) if domain == DOMAIN}
        if any(entity.unique_id.startswith(f"{ident}_x_") for ident in hub_ids):
            continue  # a generic entity of an attribute the hub documents: it exists only while the hub reports it
        if _is_scene_rule_or_alarm(entity.unique_id, coordinator.hub_id):
            continue  # a first poll that lacks a side list must not delete what the user named and placed
        if hub_ids & ({hub_identifier(d) for d in present} | {hub_identifier(coordinator.hub_id)}):
            _LOGGER.info("Removing %s: this release no longer provides it", entity.entity_id)
            ent_reg.async_remove(entity.entity_id)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A removed hub leaves no relay issue behind (an entry waiting to set up is removed without unloading), and
    the main meter may now be another one."""
    from ..energy.learning import async_check_roles
    async_clear_refusal(hass, entry)
    _clear_han_suggestions(hass, entry)
    async_check_roles(hass)


async def async_unload_entry(hass: HomeAssistant, entry: CozifyHubConfigEntry) -> bool:
    """Unload a Cozify HUB. Its relay refusals are forgotten: the next setup (a reload) asks the relay at once."""
    async_clear_refusal(hass, entry)
    return await hass.config_entries.async_unload_platforms(entry, entry.runtime_data.loaded_platforms)
