"""Fan platform for Cozify HUB: ventilation units (VU, FAN_MODE; STATE_VENTILATION)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.percentage import ordered_list_item_to_percentage, percentage_to_ordered_list_item

from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform

PARALLEL_UPDATES = 1

# The hub's ventilation modes (STATE_VENTILATION.mode) and fan speeds (fanMode), from the hub firmware.
MODES = {"traveling": 1, "away": 2, "home": 3, "boost": 4}
MODE_HOME = 3
SPEEDS = ["min", "low", "normal", "high", "max"]  # fanMode 1–5
FAN_OFF, FAN_NORMAL, FAN_AUTO = 0, 3, 6
PRESET_FIREPLACE = "fireplace"
PRESET_AUTO = "auto"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    setup_device_platform(entry, async_add_entities, lambda c, device_id: (
        [CozifyHubFan(c, device_id)]
        if c.data["devices"][device_id].get("state_type") == "STATE_VENTILATION"
        and {"VU", "FAN_MODE"} & set(c.data["devices"][device_id].get("capabilities", [])) else []))


class CozifyHubFan(CozifyHubEntity, FanEntity):
    """A ventilation unit. With VU it has the hub's modes (traveling, away, home, boost) as presets and,
    with VU_FN_FIREPLACE, the fireplace function. With FAN_MODE it has five speeds and auto.

    A unit with VU cannot be stopped from here: the hub's drivers do not accept the stopped mode."""

    _attr_translation_key = "ventilation"  # translates the preset modes

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}"
        self._attr_name = None  # the device name
        caps = set(self._device.get("capabilities", []))
        self._vu = "VU" in caps
        self._speeds = "FAN_MODE" in caps
        presets: list[str] = []
        features = FanEntityFeature.TURN_ON
        if self._vu:
            presets += list(MODES)
            if "VU_FN_FIREPLACE" in caps:
                presets.append(PRESET_FIREPLACE)
        if self._speeds:
            features |= FanEntityFeature.SET_SPEED
            presets.append(PRESET_AUTO)
            self._attr_speed_count = len(SPEEDS)
            if not self._vu:
                features |= FanEntityFeature.TURN_OFF
        if presets:
            features |= FanEntityFeature.PRESET_MODE
        self._attr_preset_modes = presets
        self._attr_supported_features = features

    @property
    def is_on(self) -> bool | None:
        value = self._device.get("ventilation_mode" if self._vu else "fan_mode")
        return None if value is None else value > 0

    @property
    def percentage(self) -> int | None:
        fan_mode = self._device.get("fan_mode")
        if not self._speeds or fan_mode is None:
            return None
        if fan_mode == FAN_OFF:
            return 0
        if 1 <= fan_mode <= len(SPEEDS):
            return ordered_list_item_to_percentage(SPEEDS, SPEEDS[fan_mode - 1])
        return None  # auto

    @property
    def preset_mode(self) -> str | None:
        if self._device.get("fn_fireplace"):
            return PRESET_FIREPLACE
        if self._speeds and self._device.get("fan_mode") == FAN_AUTO:
            return PRESET_AUTO
        mode = self._device.get("ventilation_mode")
        return next((name for name, value in MODES.items() if value == mode), None) if self._vu else None

    async def _set(self, **state: Any) -> None:
        await self._send(self.coordinator.api.set_ventilation(self._device_id, **state))

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0 and not self._vu:
            await self._set(fan_mode=FAN_OFF)
            return
        speed = percentage_to_ordered_list_item(SPEEDS, max(percentage, 1))
        await self._set(fan_mode=SPEEDS.index(speed) + 1)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode == PRESET_FIREPLACE:
            await self._set(fireplace=True)
        elif preset_mode == PRESET_AUTO:
            await self._set(fan_mode=FAN_AUTO)
        else:
            await self._set(mode=MODES[preset_mode],
                            fireplace=False if self._device.get("fn_fireplace") else None)

    async def async_turn_on(self, percentage: int | None = None, preset_mode: str | None = None,
                            **kwargs: Any) -> None:
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
        elif percentage is not None:
            await self.async_set_percentage(percentage)
        elif self._vu:
            await self._set(mode=MODE_HOME)
        else:
            await self._set(fan_mode=FAN_NORMAL)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(fan_mode=FAN_OFF)
