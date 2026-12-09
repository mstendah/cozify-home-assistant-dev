"""Climate platform for Cozify HUB: thermostats (CONTROL_TEMPERATURE, STATE_THERMOSTAT) and air conditioners
(AIRCON, STATE_AIRCON)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    PRESET_NONE, SWING_HORIZONTAL, SWING_OFF, ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .controls import AIRCON_FANS, AIRCON_MODES
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform

PARALLEL_UPDATES = 1

AIRCON_TO_HVAC = {
    "auto": HVACMode.AUTO, "cool": HVACMode.COOL, "dry": HVACMode.DRY,
    "heat": HVACMode.HEAT, "lowheat": HVACMode.HEAT,
}
LOW_HEAT = "low_heat"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    def build(coordinator: CozifyHubCoordinator, device_id: str) -> list[Any]:
        if "AIRCON" in coordinator.capabilities(device_id):
            return [CozifyHubAircon(coordinator, device_id)]
        if coordinator.data["devices"][device_id].get("state_type") == "STATE_THERMOSTAT":
            return [CozifyHubClimate(coordinator, device_id)]
        return []

    setup_device_platform(entry, async_add_entities, build)


class CozifyHubClimate(CozifyHubEntity, ClimateEntity):
    """A thermostat. The hub has no modes or presets for thermostats: only the setpoint, and on/off
    when the thermostat has ON_OFF."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}"
        self._attr_name = None  # the device name
        self._switchable = "ON_OFF" in self._device.get("capabilities", [])
        features = ClimateEntityFeature.TARGET_TEMPERATURE
        if self._switchable:
            features |= ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
            self._attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
        else:
            self._attr_hvac_modes = [HVACMode.HEAT]
        self._attr_supported_features = features

    @property
    def min_temp(self) -> float:
        return self._device.get("min_heat_limit") or 5.0

    @property
    def max_temp(self) -> float:
        return self._device.get("max_heat_limit") or 30.0

    @property
    def native_current_temperature(self) -> float | None:
        return self._device.get("temperature")

    @property
    def native_target_temperature(self) -> float | None:
        return self._device.get("target_temperature")

    @property
    def hvac_mode(self) -> HVACMode:
        if self._switchable and self._device.get("is_on") is False:
            return HVACMode.OFF
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        demand = self._device.get("heating_demand")
        if demand is None:
            return None
        return HVACAction.HEATING if demand > 0 else HVACAction.IDLE

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self._send(self.coordinator.api.set_target_temperature(self._device_id, temp))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if not self._switchable:
            return
        api = self.coordinator.api
        await self._send(api.turn_off(self._device_id) if hvac_mode == HVACMode.OFF else api.turn_on(self._device_id))


class CozifyHubAircon(CozifyHubEntity, ClimateEntity):
    """An air conditioner or heat pump (AIRCON, STATE_AIRCON). Not tried on a real device yet: it follows the
    hub's API documentation.

    The device's ``mode_capabilities`` (one profile per kind of operation) say which modes, fan settings,
    temperature range and swing the model supports; only those are offered. A command carries the whole
    desired state, as an infrared unit needs it.
    """

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 1.0
    _attr_translation_key = "aircon"  # translates the low heat preset and the fan modes

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}"
        self._attr_name = None  # the device name

    # ── What this model supports ──

    def _profiles(self) -> list[dict[str, Any]]:
        profiles = (self.coordinator.devices.get(self._device_id) or {}).get("mode_capabilities") or []
        return [p for p in profiles if isinstance(p, dict)]

    def _modes(self) -> list[str]:
        found: list[str] = []
        for profile in self._profiles():
            for mode in profile.get("modes") or []:
                if mode in AIRCON_MODES and mode not in found:
                    found.append(mode)
        return found or ["auto", "cool", "dry", "heat"]

    def _profile(self) -> dict[str, Any]:
        profiles = self._profiles()
        mode = self._state.get("mode")
        for profile in profiles:
            if mode in (profile.get("modes") or []):
                return profile
        return profiles[0] if profiles else {}

    @property
    def hvac_modes(self) -> list[HVACMode]:
        modes = [HVACMode.OFF]
        for mode in self._modes():
            if AIRCON_TO_HVAC[mode] not in modes:
                modes.append(AIRCON_TO_HVAC[mode])
        return modes

    @property
    def hvac_mode(self) -> HVACMode | None:
        if self._state.get("isOn") is False:
            return HVACMode.OFF
        return AIRCON_TO_HVAC.get(self._state.get("mode"))

    @property
    def preset_modes(self) -> list[str] | None:
        modes = self._modes()
        return [PRESET_NONE, LOW_HEAT] if "lowheat" in modes and "heat" in modes else None

    @property
    def preset_mode(self) -> str | None:
        if not self.preset_modes:
            return None
        return LOW_HEAT if self._state.get("mode") == "lowheat" else PRESET_NONE

    @property
    def fan_modes(self) -> list[str] | None:
        fans = [f for f in (self._profile().get("fan") or AIRCON_FANS) if isinstance(f, str)]
        return fans or None

    @property
    def fan_mode(self) -> str | None:
        return self._state.get("fan")

    @property
    def swing_modes(self) -> list[str] | None:
        return [SWING_OFF, SWING_HORIZONTAL] if self._profile().get("hswing") else None

    @property
    def swing_mode(self) -> str | None:
        if not self.swing_modes:
            return None
        return SWING_HORIZONTAL if self._state.get("hswing") else SWING_OFF

    @property
    def supported_features(self) -> ClimateEntityFeature:
        features = (ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TURN_ON
                    | ClimateEntityFeature.TURN_OFF)
        if self.fan_modes:
            features |= ClimateEntityFeature.FAN_MODE
        if self.swing_modes:
            features |= ClimateEntityFeature.SWING_MODE
        if self.preset_modes:
            features |= ClimateEntityFeature.PRESET_MODE
        return features

    @property
    def min_temp(self) -> float:
        return float(self._profile().get("tempMin") or 16)

    @property
    def max_temp(self) -> float:
        return float(self._profile().get("tempMax") or 30)

    @property
    def native_current_temperature(self) -> float | None:
        return self._state.get("temperature")

    @property
    def native_target_temperature(self) -> float | None:
        return self._state.get("targetTemp")

    # ── Commands ──

    async def _set(self, **changes: Any) -> None:
        state = self._state
        desired = {"isOn": state.get("isOn", True), "mode": state.get("mode"), "fan": state.get("fan"),
                   "targetTemp": state.get("targetTemp"), "hswing": state.get("hswing")}
        desired.update(changes)
        await self._send(self.coordinator.api.device_command([{
            "type": "CMD_DEVICE", "id": self._device_id,
            "state": {"type": "STATE_AIRCON", **{k: v for k, v in desired.items() if v is not None}}}]))

    def _mode_change(self, hvac_mode: HVACMode) -> dict[str, Any]:
        """What switching to an HVAC mode changes (nothing when the model has no such mode)."""
        if hvac_mode == HVACMode.OFF:
            return {"isOn": False}
        modes = self._modes()
        wanted = (next((m for m in modes if AIRCON_TO_HVAC[m] == hvac_mode and m != "lowheat"), None)
                  or next((m for m in modes if AIRCON_TO_HVAC[m] == hvac_mode), None))
        return {"isOn": True, "mode": wanted} if wanted else {}

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if changes := self._mode_change(hvac_mode):
            await self._set(**changes)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self._set(isOn=True, mode="lowheat" if preset_mode == LOW_HEAT else "heat")

    async def async_turn_on(self) -> None:
        await self._set(isOn=True)

    async def async_turn_off(self) -> None:
        await self._set(isOn=False)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        await self._set(fan=fan_mode)

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        await self._set(hswing=swing_mode == SWING_HORIZONTAL)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        changes = self._mode_change(kwargs["hvac_mode"]) if kwargs.get("hvac_mode") is not None else {}
        if (target := kwargs.get(ATTR_TEMPERATURE)) is not None:
            changes["targetTemp"] = float(target)
        if changes:  # one command: a second one would be built from the state before the first
            await self._set(**changes)


# Home Assistant 2026.12 renamed the temperature members to native_*; the old names stop working in 2027.11.
# The older releases this integration supports know only the old names.
if not hasattr(ClimateEntity, "native_target_temperature"):
    for _cls in (CozifyHubClimate, CozifyHubAircon):
        _cls._attr_temperature_unit = UnitOfTemperature.CELSIUS
        _cls.current_temperature = _cls.native_current_temperature
        _cls.target_temperature = _cls.native_target_temperature
