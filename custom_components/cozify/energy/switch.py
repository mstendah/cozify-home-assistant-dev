"""Appliance learning on or off, per meter: a switch on the meter's device. Turning it changes the meter's
`learning` option, and the meter's entry starts again with or without the learning."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory

from .entity import EnergyEntity

# Turning it starts the meter's entry again: one at a time
PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    """Every learning has its switch, also one that is off."""
    if hasattr(entry, "host_options"):
        async_add_entities([LearningSwitch(entry)])


class LearningSwitch(EnergyEntity, SwitchEntity):
    """On while this meter learns appliances."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:brain"

    def __init__(self, learning) -> None:
        super().__init__(learning, None, "nilm_learning")

    @property
    def is_on(self) -> bool:
        return self._entry.enabled

    async def async_turn_on(self, **kwargs) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        self._set(False)

    def _set(self, on: bool) -> None:
        from .learning import ENABLED
        if on != self._entry.enabled:
            self.hass.config_entries.async_update_entry(self._entry.host, options=self._entry.host_options({ENABLED: on}))
