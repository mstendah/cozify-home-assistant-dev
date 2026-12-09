"""Switches of a Cozify HAN for the Settings tab of the dashboard: the advanced tabs and the live stream."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory

from .const import DEFAULT_PREFER_SSE
from .entity import CozifyBaseEntity, stable_ids

# The settings change an option: one at a time
PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    han = entry.runtime_data
    async_add_entities(stable_ids("switch", [
        OptionSwitch(han.coordinator, entry, han.device_info, "dashboard_advanced", "Advanced Dashboard",
                     "mdi:tune-variant"),
        OptionSwitch(han.coordinator, entry, han.device_info, "prefer_sse", "Live Stream", "mdi:broadcast",
                     default=DEFAULT_PREFER_SSE),
    ]))


class OptionSwitch(CozifyBaseEntity, SwitchEntity):
    """An on/off setting of the integration. Changing it reloads the integration once, like in Configure."""

    _attr_entity_registry_visible_default = False     # edited on the dashboard's Settings tab, not in the device view
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, entry, device_info_data, option: str, name: str, icon: str,
                 default: bool = False) -> None:
        super().__init__(coordinator, entry, device_info_data)
        self._option = option
        self._default = default
        self._attr_name = f"Cozify HAN {name}"
        self._attr_unique_id = f"{entry.entry_id}_setting_{option}"
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return bool(self._entry.options.get(self._option, self._default))

    def _set(self, value: bool) -> None:
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, self._option: value})

    async def async_turn_on(self, **kwargs) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        self._set(False)

    def _handle_coordinator_update(self) -> None:
        """Nothing here changes with the meter readings."""
