"""DataUpdateCoordinator for Cozify HUB."""
from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    CozifyHubApi,
    CozifyHubApiError,
    CozifyHubAuth,
    CozifyHubAuthError,
    CozifyHubConnectionError,
    CozifyHubRemoteRefused,
)
from .const import (
    AUTH_FAILURES_BEFORE_REAUTH,
    API_ENVIRONMENT_PRODUCTION,
    CONF_API_ENVIRONMENT,
    CONF_CLOUD_TOKEN,
    CONF_CLOUD_URL,
    CONF_HUB_ID,
    CONF_HUB_TOKEN,
    CONF_HUB_VERSION,
    CONNECTION_MODE_CLOUD,
    CONNECTION_MODE_LOCAL,
    DEFAULT_SCAN_INTERVAL_CLOUD,
    DEFAULT_SCAN_INTERVAL_LOCAL,
    DOMAIN,
    EVENT_HUB,
    HUB_KEY_RETRY_S,
    META_REFRESH_S,
    SIGNAL_ALERT,
)
from .connection import async_clear_refusal, async_record_refusal

try:
    from homeassistant.helpers.update_coordinator import UpdateFailedUnreachable
except ImportError:  # Home Assistant before 2026.12: the coordinator logs a plain UpdateFailed once, as an error
    UpdateFailedUnreachable = UpdateFailed

_LOGGER = logging.getLogger(__name__)

# the kinds of change in the hub's delta, and the attribute of the coordinator each one updates
# (the hub also reports its users: not kept)
DELTA_COLLECTIONS = {
    "DEVICE_DELTA": ("devices", "devices"),
    "ROOM_DELTA": ("rooms", "rooms"),
    "SCENE_DELTA": ("scenes", "scenes"),
    "GROUP_DELTA": ("groups", "groups"),
    "ALARM_DELTA": ("alarms", "alarms"),
    "RULE_DELTA": ("rules", "rules"),
}


def _phase(values, index: int) -> float | None:
    """One phase of a per-phase state array, or None when the hub does not report it."""
    if isinstance(values, (list, tuple)) and len(values) > index and isinstance(values[index], (int, float)) \
            and not isinstance(values[index], bool):
        return values[index]
    return None


def _is_thermometer(state_type: str, capabilities: list[str]) -> bool:
    """Whether the device's ``temperature`` is degrees Celsius rather than a light's colour temperature."""
    if state_type == "STATE_LIGHT":
        return False
    return "TEMPERATURE" in capabilities or "COLOR_TEMP" not in capabilities


def _capabilities(device: Mapping[str, Any]) -> list[str]:
    caps = device.get("capabilities") or []
    return list(caps.get("values", [])) if isinstance(caps, dict) else list(caps)


COLLECTION_KEYS = frozenset({"devices", "groups", "scenes", "rules", "rooms", "users", "alarms"})


def _is_delta(delta: Any) -> bool:
    """Whether the answer to a poll has the shape of the hub's delta (a list of changes, each a dict of objects)."""
    if not isinstance(delta, dict) or not isinstance(delta.get("polls"), list):
        return False
    # the objects of a kind are a dict, or None/absent when nothing of that kind changed; other fields are left alone
    return all(isinstance(item, dict) and all(value is None or isinstance(value, dict)
                                              for key, value in item.items() if key in COLLECTION_KEYS)
               for item in delta["polls"])


def _norm(name: str) -> str:
    return " ".join(str(name).casefold().split())


class CozifyHubCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Mirror of the hub: it asks what changed since the last poll and keeps the devices, rooms, scenes, rules
    and groups, and announces what happens in the hub on the event bus."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: CozifyHubApi,
        hub_name: str,
        connection_mode: str,
        entry: ConfigEntry,
    ) -> None:
        self.api = api
        self._entry = entry
        # hub device id -> the Cozify HAN integration's device id, for HAN readers set up there too
        self.han_links: dict[str, str] = {}
        # what the hub reported, as it reports it (``data`` has the devices normalised)
        self.devices: dict[str, Any] = {}
        self.rooms: dict[str, Any] = {}
        self.scenes: dict[str, Any] = {}
        self.groups: dict[str, Any] = {}
        self.alarms: dict[str, Any] = {}
        self.rules: dict[str, Any] = {}
        # the registry id of the hub's own device, the parent of the devices behind it (set at setup)
        self.hub_device_id: str | None = None
        # the platforms set up for this entry (they depend on the mode), unloaded the same way
        self.loaded_platforms: list[str] = []
        self.hub_id: str | None = entry.data.get(CONF_HUB_ID) or entry.unique_id
        self._timestamp = 0  # what the hub's last delta covered; the next poll asks for what is newer
        # counts the polls that changed something the hub reported: entities read the raw state (what the
        # normalised view leaves out), so the data has to change with it or no entity would be updated
        self._revision = 0
        self._meta_checked = time.monotonic()  # the hub's version was read at setup
        self._hub_key_fetched: float | None = None
        self._auth_failures = 0
        self._last_alert: dict[str, int] = {}
        # the on-states of scenes and rules last announced (None until the first poll: nothing is announced then)
        self._scene_seen: dict[str, bool] | None = None
        self._rule_seen: dict[str, bool] | None = None
        self.connection_mode = connection_mode
        self.remote_refused: str | None = None  # the relay's last refusal (an issue is open), else None
        self._interval = (DEFAULT_SCAN_INTERVAL_LOCAL
                          if connection_mode == CONNECTION_MODE_LOCAL
                          else DEFAULT_SCAN_INTERVAL_CLOUD)
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_{hub_name}",
                         update_interval=self._interval, always_update=False)

    def _refused(self, err: CozifyHubRemoteRefused) -> UpdateFailed:
        """The relay refused: a repair issue, and the next attempt later each time (connection.py)."""
        self.remote_refused = err.reason
        self.update_interval = async_record_refusal(self.hass, self._entry, err.reason)
        return UpdateFailed(f"Cozify HUB through the cloud: {err}")

    def _answered(self) -> None:
        if self.remote_refused is not None:
            async_clear_refusal(self.hass, self._entry)
            self.remote_refused = None
            self.update_interval = self._interval
        if (self.connection_mode == CONNECTION_MODE_CLOUD
                and self._entry.data.get(CONF_CLOUD_URL) != self.api.cloud_url):
            # the cloud that answers for the hub, for the next start (it may have moved with its firmware)
            self.hass.config_entries.async_update_entry(
                self._entry, data={**self._entry.data, CONF_CLOUD_URL: self.api.cloud_url})

    async def _async_update_data(self) -> dict[str, Any]:
        """Ask the hub what changed and keep it.

        Every failure is raised as UpdateFailed (UpdateFailedUnreachable when the hub does not answer),
        so the coordinator logs once when the hub is lost and once when it is back, not on every poll.
        """
        try:
            try:
                delta = await self._poll_once()
            except CozifyHubAuthError as err:
                # a single refusal is often a hub key the cloud has replaced: fetch the current one, try once more
                if not await self._refresh_hub_key(f"the hub refused the key: {err}"):
                    raise
                delta = await self._poll_once()
        except CozifyHubAuthError as err:
            self._auth_failures += 1
            if self.data is None or self._auth_failures >= AUTH_FAILURES_BEFORE_REAUTH:
                raise ConfigEntryAuthFailed(str(err)) from err
            raise UpdateFailed(
                f"The Cozify HUB refused the key ({self._auth_failures}/{AUTH_FAILURES_BEFORE_REAUTH}): {err}"
            ) from err
        except CozifyHubRemoteRefused as err:
            raise self._refused(err) from err
        except CozifyHubConnectionError as err:
            raise UpdateFailedUnreachable(f"Cozify HUB not answering: {err}") from err
        except CozifyHubApiError as err:
            raise UpdateFailed(f"Cozify HUB: {err}") from err
        if not _is_delta(delta):
            # a plain-text answer is shown in part (a relay or proxy page says why); nothing else is echoed
            hint = f": {' '.join(delta.split())[:120]}" if isinstance(delta, str) and delta.strip() else ""
            raise UpdateFailed(f"Cozify HUB: unexpected answer to the poll ({type(delta).__name__}{hint})")
        self._auth_failures = 0
        self._answered()
        self._apply_delta(delta)
        return self._view()

    async def _poll_once(self) -> dict[str, Any]:
        if time.monotonic() - self._meta_checked > META_REFRESH_S:
            await self._refresh_hub_description()
        return await self.api.poll(self._timestamp)

    async def _refresh_hub_description(self) -> None:
        """Read the hub's version and features again (it may have been updated); keep the version."""
        self._meta_checked = time.monotonic()
        try:
            version = await self.api.refresh_version()
        except CozifyHubAuthError:
            raise
        except CozifyHubApiError as err:
            _LOGGER.debug("Reading the hub's description failed: %s", err)
            return
        if version and version != self._entry.data.get(CONF_HUB_VERSION):
            self.hass.config_entries.async_update_entry(self._entry, data={**self._entry.data,
                                                                           CONF_HUB_VERSION: version})
            if self.hub_device_id:
                dr.async_get(self.hass).async_update_device(self.hub_device_id, sw_version=version)

    # ── What the hub reported ──

    def _apply_delta(self, delta: dict[str, Any]) -> None:
        """Merge the hub's delta into what is kept; a full delta replaces the kinds it holds."""
        full = bool(delta.get("full"))
        before = {attribute: dict(getattr(self, attribute)) for _, attribute in DELTA_COLLECTIONS.values()}
        timestamp = delta.get("timestamp")
        if isinstance(timestamp, int) and not isinstance(timestamp, bool):
            self._timestamp = timestamp
        for item in delta["polls"]:
            mapping = DELTA_COLLECTIONS.get(item.get("type")) if isinstance(item, dict) else None
            if mapping is None:
                _LOGGER.debug("Ignoring a kind of change this release does not use: %s", item)
                continue
            key, attribute = mapping
            store: dict[str, Any] = getattr(self, attribute)
            if full:
                store.clear()
            for object_id, value in (item.get(key) or {}).items():
                if value is None:
                    store.pop(object_id, None)
                elif attribute == "devices" and object_id in store:
                    merged = {**store[object_id], **value}
                    if isinstance(value.get("state"), dict):  # a changed state holds only what changed
                        merged["state"] = {**(store[object_id].get("state") or {}), **value["state"]}
                    store[object_id] = merged
                else:
                    store[object_id] = value
        if any(getattr(self, attribute) != was for attribute, was in before.items()):
            self._revision += 1
        self._detect_alerts()
        self._detect_hub_activity()

    def _view(self) -> dict[str, Any]:
        """The data the platforms read: the devices normalised, the rest as the hub reports it."""
        room_names = {rid: rdata.get("name", rid) for rid, rdata in self.rooms.items()}
        return {
            "devices": {device_id: self._normalize(device_id, device, room_names)
                        for device_id, device in self.devices.items()},
            "rooms": dict(self.rooms), "scenes": dict(self.scenes), "groups": dict(self.groups),
            "alarms": dict(self.alarms), "rules": dict(self.rules), "revision": self._revision,
        }

    def capabilities(self, device_id: str) -> list[str]:
        """The capabilities the hub lists for a device (empty for an unknown device)."""
        return _capabilities(self.devices.get(device_id) or {})

    # ── Events: what happens in the hub ──

    def _detect_alerts(self) -> None:
        """Announce an alert of a device that raises alerts (a doorbell): on the bus and to its entity."""
        for device_id, device in self.devices.items():
            if "GENERATE_ALERT" not in _capabilities(device):
                continue
            state = device.get("state") or {}
            marker = max(int(state.get("alertAt") or 0), int(state.get("alertStartAt") or 0),
                         int(state.get("lastSeen") or 0) if state.get("alert") else 0)
            last = self._last_alert.get(device_id)
            self._last_alert[device_id] = marker
            if last is None or not state.get("alert") or marker <= last:
                continue  # the first sight of a device never announces an old alert
            self.hass.bus.async_fire(EVENT_HUB, {"hub_id": self.hub_id, "device_id": device_id,
                                                 "name": device.get("name"), "type": "alert", "timestamp": marker})
            async_dispatcher_send(self.hass, SIGNAL_ALERT.format(self.hub_id, device_id), marker)

    def _detect_hub_activity(self) -> None:
        """Announce scenes switching on or off and rules being enabled or disabled in the hub.

        Compared with what was last announced (not with the previous poll), so a change made from Home
        Assistant itself is announced too once the hub confirms it. Nothing is announced on the first poll.
        """
        scenes = {scene_id: bool(scene.get("isOn")) for scene_id, scene in self.scenes.items()}
        rules = {rule_id: bool(rule.get("is_on")) for rule_id, rule in self.rules.items()}
        if self._scene_seen is not None:
            for scene_id, on in scenes.items():
                if scene_id in self._scene_seen and self._scene_seen[scene_id] != on:
                    self._fire_hub_event("scene_activated" if on else "scene_deactivated", scene_id,
                                         self.scenes[scene_id].get("name"), scene_id=scene_id)
        if self._rule_seen is not None:
            for rule_id, on in rules.items():
                if rule_id in self._rule_seen and self._rule_seen[rule_id] != on:
                    config = self.rules[rule_id].get("config") or {}
                    self._fire_hub_event("rule_enabled" if on else "rule_disabled", rule_id, config.get("name"),
                                         rule_id=rule_id, rule_type=config.get("configType"))
        self._scene_seen, self._rule_seen = scenes, rules

    def _fire_hub_event(self, kind: str, object_id: str, name: str | None, **extra: Any) -> None:
        self.hass.bus.async_fire(EVENT_HUB, {"hub_id": self.hub_id, "type": kind, "object_id": object_id,
                                             "name": name or object_id, **extra})

    # ── Credentials: a refused hub key is fetched again (connection.py renews them before they expire) ──

    def _cloud(self) -> CozifyHubAuth:
        return CozifyHubAuth(async_get_clientsession(self.hass),
                             self._entry.data.get(CONF_API_ENVIRONMENT, API_ENVIRONMENT_PRODUCTION),
                             self.api.hub_version)

    async def _refresh_hub_key(self, reason: str, *, force: bool = False) -> bool:
        """Fetch the hub's current key with the cloud token. True when the cloud gave one (also an unchanged one)."""
        token = self._entry.data.get(CONF_CLOUD_TOKEN)
        if not token:
            return False
        if (not force and self._hub_key_fetched is not None
                and time.monotonic() - self._hub_key_fetched < HUB_KEY_RETRY_S):
            return False
        self._hub_key_fetched = time.monotonic()
        try:
            keys = await self._cloud().get_hub_keys(token)
        except CozifyHubApiError as err:
            _LOGGER.debug("Could not fetch the hub keys (%s): %s", reason, err)
            return False
        key = keys.get(self.hub_id) if isinstance(keys, dict) else None
        if not key:
            return False
        if key != self._entry.data.get(CONF_HUB_TOKEN):
            _LOGGER.info("Using a renewed key for the Cozify HUB (%s)", reason)
            self.api.set_tokens(None, key)
            self.hass.config_entries.async_update_entry(self._entry, data={**self._entry.data, CONF_HUB_TOKEN: key})
        return True

    # ── Areas ──

    def suggested_area(self, device: Mapping[str, Any]) -> str | None:
        """The Home Assistant area a new device goes to.

        The hub's room name is matched with the existing areas by name and by alias, so a hub room "Sauna" lands
        in an area "Steam room" that has the alias "Sauna" instead of Home Assistant making a second area. When
        several areas match (two homes that both have a "Living room"), the one that already holds devices of
        this hub wins. A room no area matches keeps its name.
        """
        room = device.get("room_name")
        if not room:
            return None
        wanted = _norm(room)
        matches = [area for area in ar.async_get(self.hass).async_list_areas()
                   if wanted == _norm(area.name) or any(wanted == _norm(alias) for alias in area.aliases or ())]
        if not matches:
            return room
        if len(matches) > 1:
            used = {d.area_id for d in dr.async_entries_for_config_entry(dr.async_get(self.hass), self._entry.entry_id)
                    if d.area_id}
            own = [area for area in matches if area.id in used]
            if own:
                return own[0].name
        return matches[0].name

    def _normalize(self, device_id: str, d: dict[str, Any],
                   room_names: dict[str, str]) -> dict[str, Any]:
        """One device from GET /cc/1.14/devices, with its state read according to the state's type.

        Field names and units follow the hub firmware: the same key can mean different things in
        different state types (``temperature`` is Kelvin in STATE_LIGHT, °C elsewhere; ``mode`` is a
        ventilation mode in STATE_VENTILATION), so each value is taken only from the type it belongs to.
        """
        state = d.get("state") or {}
        stype = state.get("type", "")
        caps = d.get("capabilities") or []
        if isinstance(caps, dict):
            caps = caps.get("values", [])

        room_raw = d.get("room")
        room_id = (room_raw[0] if room_raw else None) if isinstance(room_raw, list) else room_raw

        def only(*types: str):
            return (lambda key: state.get(key)) if stype in types else (lambda key: None)

        light = only("STATE_LIGHT")
        thermostat = only("STATE_THERMOSTAT")
        ventilation = only("STATE_VENTILATION")
        shutter = only("STATE_SHUTTER")
        valve = only("STATE_VALVE")
        return {
            "id": device_id,
            "name": d.get("name", device_id),
            "type": d.get("type"),
            "state_type": stype,
            "manufacturer": d.get("manufacturer"),
            "model": d.get("model"),
            "uuid": d.get("uuid"),  # the device's own id (a HAN reader's uuid), when the hub reports one
            "room_id": room_id,
            "room_name": room_names.get(room_id) if room_id else None,
            "capabilities": caps,
            "reachable": state.get("reachable", True),
            "is_on": state.get("isOn"),
            # light: brightness 0–1, hue in radians, saturation 0–1, temperature in Kelvin
            "brightness": light("brightness"),
            "hue": light("hue"),
            "saturation": light("saturation"),
            "color_mode": light("colorMode"),
            "color_temperature": light("temperature"),
            "min_color_temperature": light("minTemperature"),
            "max_color_temperature": light("maxTemperature"),
            # sensors (°C, %, Pa, lx, ppm, dBm). TEMPERATURE (°C) and COLOR_TEMP (K) share the state key
            # "temperature" (capability-definitions), so a light's value is never a temperature reading.
            "temperature": state.get("temperature") if _is_thermometer(stype, caps) else None,
            "humidity": state.get("humidity"),
            "pressure": state.get("pressure"),
            "lux": state.get("lux"),
            "co2_ppm": state.get("co2Ppm"),
            "voc_ppm": state.get("vocPpm"),
            "rssi": state.get("rssi"),
            "last_seen": state.get("lastSeen"),  # milliseconds since the epoch
            # binary sensors
            "motion": state.get("motion"),
            "open": state.get("open"),
            "alert": state.get("alert"),
            "moisture": state.get("moisture"),
            "twilight": state.get("twilight"),
            "low_temp": state.get("lowTemp"),
            "co_detected": state.get("coDetected"),
            "siren_on": state.get("sirenOn"),
            # power (W) and energy (kWh)
            "power": state.get("power"),
            "active_power": state.get("activePower"),
            "active_current": state.get("activeCurrent"),
            "total_power": state.get("totalPower"),
            "power_today": state.get("powerToday"),
            "power_yesterday": state.get("powerYesterday"),
            # a generic analog value (ANALOG_VALUE), for example a valve position
            "analog_value": state.get("value") if "ANALOG_VALUE" in caps else None,
            # per phase (PHASE_P W, PHASE_I A, PHASE_U V): index 0 is L1, e.g. a HAN reader or a 3-phase meter
            **{f"phase_{kind}_{i + 1}": _phase(state.get(key), i)
               for kind, key in (("power", "phaseP"), ("current", "phaseI"), ("voltage", "phaseU")) for i in range(3)},
            # battery
            "battery": state.get("battery"),
            "battery_v": state.get("batteryV"),
            "battery_low": state.get("batteryLow"),
            # thermostat: targetTemp in °C, heatingDemand 0–1; the limits are on the device itself
            "target_temperature": thermostat("targetTemp"),
            "heating_demand": thermostat("heatingDemand"),
            "min_heat_limit": d.get("minHeatLimit"),
            "max_heat_limit": d.get("maxHeatLimit"),
            # shutter: liftPct and tiltPct 0–100, lift 0 = open, 100 = closed
            "lift_pct": shutter("liftPct"),
            "tilt_pct": shutter("tiltPct"),
            # ventilation: mode STOPPED 0, TRAVELING 1, AWAY 2, HOME 3, BOOST 4;
            # fanMode OFF 0, MIN 1, LOW 2, NORMAL 3, HIGH 4, MAX 5, AUTO 6
            "ventilation_mode": ventilation("mode"),
            "fan_mode": ventilation("fanMode"),
            "fn_fireplace": ventilation("fn_fireplace"),
            "fresh_temperature": ventilation("freshTemperature"),
            "supply_temperature": ventilation("supplyTemperature"),
            "extract_temperature": ventilation("extractTemperature"),
            # valve: openPct is a fraction 0–1
            "open_fraction": valve("openPct") if stype == "STATE_VALVE" else None,
            # water
            "flow": state.get("flow"),
            "flow_volume": state.get("volume"),
            "flow_temperature": state.get("flowTemp"),
        }
