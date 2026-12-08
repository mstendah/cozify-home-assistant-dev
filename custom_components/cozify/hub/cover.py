"""Cover platform for Cozify HUB: curtains, blinds and shutters (LIFT, TILT, SHUTTER; STATE_SHUTTER)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION, ATTR_TILT_POSITION, CoverDeviceClass, CoverEntity, CoverEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_INVERT_COVERS
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform

PARALLEL_UPDATES = 1

MOTOR_UP, MOTOR_DOWN = 1, -1  # SHUTTER motorStatus


def cover_position(lift: float | None, invert: bool) -> int | None:
    """Home Assistant's position (100 = open) from the hub's liftPct. By default the hub's 0 is open, so the
    position is 100 - lift; for curtains that count the other way (the option ``invert_covers``) it is the lift.
    The same function turns a position into the lift to send."""
    if lift is None:
        return None
    try:
        percent = max(0, min(100, round(float(lift))))
    except (TypeError, ValueError):
        return None
    return percent if invert else 100 - percent


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    invert = bool(entry.options.get(CONF_INVERT_COVERS, False))
    setup_device_platform(entry, async_add_entities, lambda c, device_id: (
        [CozifyHubCover(c, device_id, invert)] if c.data["devices"][device_id].get("state_type") == "STATE_SHUTTER"
        else []))


class CozifyHubCover(CozifyHubEntity, CoverEntity):
    """A curtain, blind or shutter. The hub's liftPct is 0 when open and 100 when closed, and Home Assistant's
    position the other way round, unless the option ``invert_covers`` says the curtain counts like Home
    Assistant (then the position is the lift)."""

    _attr_device_class = CoverDeviceClass.SHUTTER

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, invert: bool = False) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}"
        self._attr_name = None  # the device name
        self._invert = invert
        caps = self._device.get("capabilities", [])
        self._has_lift = "LIFT" in caps
        features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
        if self._has_lift:
            features |= CoverEntityFeature.SET_POSITION
        if "TILT" in caps:
            features |= (CoverEntityFeature.SET_TILT_POSITION | CoverEntityFeature.OPEN_TILT
                         | CoverEntityFeature.CLOSE_TILT)
        self._attr_supported_features = features
        # a shutter without a position only knows what it was told
        self._attr_assumed_state = not self._has_lift

    @property
    def current_cover_position(self) -> int | None:
        return cover_position(self._device.get("lift_pct"), self._invert)

    @property
    def current_cover_tilt_position(self) -> int | None:
        tilt = self._device.get("tilt_pct")
        return None if tilt is None else int(tilt)

    @property
    def is_opening(self) -> bool | None:
        status = self._state.get("motorStatus")
        return None if status is None else status == MOTOR_UP

    @property
    def is_closing(self) -> bool | None:
        status = self._state.get("motorStatus")
        return None if status is None else status == MOTOR_DOWN

    @property
    def is_closed(self) -> bool | None:
        if (pos := self.current_cover_position) is not None:
            return pos == 0
        is_on = self._device.get("is_on")
        return None if is_on is None else not is_on

    async def _open(self, is_open: bool) -> None:
        api = self.coordinator.api
        if self._has_lift:
            await self._send(api.set_shutter_lift(self._device_id, cover_position(100 if is_open else 0, self._invert)))
        else:
            await self._send(api.set_shutter_open(self._device_id, is_open))

    async def async_open_cover(self, **kwargs: Any) -> None:
        await self._open(True)

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self._open(False)

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        lift = cover_position(int(kwargs[ATTR_POSITION]), self._invert)
        await self._send(self.coordinator.api.set_shutter_lift(self._device_id, lift))

    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        tilt = int(kwargs[ATTR_TILT_POSITION])
        await self._send(self.coordinator.api.set_shutter_tilt(self._device_id, tilt))

    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        await self.async_set_cover_tilt_position(**{ATTR_TILT_POSITION: 100})

    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        await self.async_set_cover_tilt_position(**{ATTR_TILT_POSITION: 0})
