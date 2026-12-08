"""DataUpdateCoordinator for Cozify HUB."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    CozifyHubApi,
    CozifyHubApiError,
    CozifyHubAuthError,
    CozifyHubConnectionError,
)
from .const import (
    CONNECTION_MODE_LOCAL,
    DEFAULT_SCAN_INTERVAL_CLOUD,
    DEFAULT_SCAN_INTERVAL_LOCAL,
    DOMAIN,
)

try:
    from homeassistant.helpers.update_coordinator import UpdateFailedUnreachable
except ImportError:  # Home Assistant before 2026.12: the coordinator logs a plain UpdateFailed once, as an error
    UpdateFailedUnreachable = UpdateFailed

_LOGGER = logging.getLogger(__name__)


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


class CozifyHubCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator to manage Cozify HUB data."""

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
        # what the hub reported last, as it reports it (``data`` has the devices normalised)
        self.devices: dict[str, Any] = {}
        self.rooms: dict[str, Any] = {}
        self.scenes: dict[str, Any] = {}
        self.groups: dict[str, Any] = {}
        self.alarms: dict[str, Any] = {}
        # the registry id of the hub's own device, the parent of the devices behind it (set at setup)
        self.hub_device_id: str | None = None
        interval = (DEFAULT_SCAN_INTERVAL_LOCAL
                    if connection_mode == CONNECTION_MODE_LOCAL
                    else DEFAULT_SCAN_INTERVAL_CLOUD)
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_{hub_name}",
                         update_interval=interval)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the devices, and rooms, scenes, groups and alarms alongside them.

        Every failure is raised as UpdateFailed (UpdateFailedUnreachable when the hub does not answer),
        so the coordinator logs once when the hub is lost and once when it is back, not on every poll.
        """
        try:
            devices = await self.api.get_devices()
        except CozifyHubAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CozifyHubConnectionError as err:
            raise UpdateFailedUnreachable(f"Cozify HUB not answering: {err}") from err
        except CozifyHubApiError as err:
            raise UpdateFailed(f"Cozify HUB: {err}") from err
        if not isinstance(devices, dict):
            raise UpdateFailed(f"Cozify HUB: unexpected answer to the device list ({type(devices).__name__})")

        # The rest only adds names and scenes: one that fails keeps its previous value.
        previous = self.data or {}
        results = await asyncio.gather(
            self.api.get_rooms(), self.api.get_scenes(), self.api.get_groups(), self.api.get_alarms(),
            return_exceptions=True,
        )
        extra = {}
        for key, result in zip(("rooms", "scenes", "groups", "alarms"), results, strict=True):
            if isinstance(result, CozifyHubAuthError):
                raise ConfigEntryAuthFailed(str(result)) from result
            if isinstance(result, BaseException) or not isinstance(result, dict):
                _LOGGER.debug("Cozify HUB %s not updated: %r", key, result)
                extra[key] = previous.get(key, {})
            else:
                extra[key] = result

        room_names = {rid: rdata.get("name", rid) for rid, rdata in extra["rooms"].items()}
        normalized = {
            device_id: self._normalize(device_id, device_data, room_names)
            for device_id, device_data in devices.items()
        }
        self.devices = devices
        self.rooms, self.scenes, self.groups, self.alarms = (extra[k] for k in ("rooms", "scenes", "groups", "alarms"))
        return {"devices": normalized, **extra}

    def capabilities(self, device_id: str) -> list[str]:
        """The capabilities the hub lists for a device (empty for an unknown device)."""
        return list((self.data or {}).get("devices", {}).get(device_id, {}).get("capabilities", []))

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
