"""Number platform for Cozify HUB: writable values of devices (setpoints, read/write values, volumes)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .controls import ControlDef, control_defs, device_command
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    def build(coordinator: CozifyHubCoordinator, device_id: str) -> list[CozifyHubNumber]:
        return [CozifyHubNumber(coordinator, device_id, d)
                for d in control_defs(set(coordinator.capabilities(device_id)), "number")]

    setup_device_platform(entry, async_add_entities, build)


class CozifyHubNumber(CozifyHubEntity, NumberEntity):
    """A writable value of a device, from ``controls.CONTROL_DEFS``."""

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, definition: ControlDef) -> None:
        super().__init__(coordinator, device_id)
        self._def = definition
        self._attr_unique_id = f"hub_{device_id}_set_{definition.key}"
        self._attr_translation_key = definition.translation_key
        self._attr_native_unit_of_measurement = definition.unit
        self._attr_native_min_value = definition.minimum
        self._attr_native_max_value = definition.maximum
        self._attr_native_step = definition.step
        self._attr_mode = NumberMode.BOX if definition.box else NumberMode.AUTO
        if definition.temperature:
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    @property
    def native_value(self) -> float | None:
        value = self._state.get(self._def.key)
        try:
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        out: float | int = int(value) if self._def.step >= 1 else float(value)
        await self._send(self.coordinator.api.device_command(
            [device_command(self._device_id, self._state, self._def.cap, **{self._def.key: out})]))
