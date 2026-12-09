"""Switch platform for Cozify HUB: sockets and relays, writable on/off values of devices (mute, signal output)
and the hub's rules."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_READ_ONLY
from .controls import ControlDef, control_defs, device_command
from .coordinator import CozifyHubCoordinator
from .entity import (
    CozifyHubEntity, CozifyHubLevelEntity, RuleNameMixin, send_command, setup_device_platform, sync_hub_objects,
)
from .readonly import is_read_only

PARALLEL_UPDATES = 1
OWN_PLATFORM = {"STATE_LIGHT", "STATE_SHUTTER", "STATE_THERMOSTAT", "STATE_VENTILATION", "STATE_VALVE", "STATE_HEATING",
                "STATE_AIRCON"}
# a ventilation unit's fireplace function is a preset of its fan, not a switch of its own
NOT_A_SWITCH = {"VU_FN_FIREPLACE"}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                             async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([CozifyHubReadOnlySwitch(entry.runtime_data, entry)])
    if is_read_only(entry):
        return  # nothing else that could write to the hub

    def build(coordinator: CozifyHubCoordinator, device_id: str) -> list[Any]:
        device = coordinator.data["devices"][device_id]
        entities: list[Any] = []
        # sockets and relays; lights, shutters, thermostats and ventilation units have their own platforms
        if (device.get("state_type") not in OWN_PLATFORM and device_id not in coordinator.han_links
                and (device.get("state_type") == "STATE_SOCKET" or "ON_OFF" in device.get("capabilities", []))):
            entities.append(CozifyHubSwitch(coordinator, device_id))
        entities += [CozifyHubControlSwitch(coordinator, device_id, d)
                     for d in control_defs(set(coordinator.capabilities(device_id)), "switch")
                     if d.cap not in NOT_A_SWITCH]
        return entities

    setup_device_platform(entry, async_add_entities, build)
    sync_hub_objects(entry, async_add_entities, hass, lambda c: c.rules, CozifyHubRuleSwitch, "switch",
                     lambda rule_id: f"hub_{entry.runtime_data.hub_id}_rule_{rule_id}")


class CozifyHubSwitch(CozifyHubEntity, SwitchEntity):
    """Cozify HUB switch."""

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}"
        self._attr_name = None  # the device name

    @property
    def is_on(self) -> bool | None:
        return self._device.get("is_on")

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._send(self.coordinator.api.turn_on(self._device_id))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(self.coordinator.api.turn_off(self._device_id))


class CozifyHubControlSwitch(CozifyHubEntity, SwitchEntity):
    """A writable on/off value of a device: mute, microphone mute, a signal output (see ``controls``)."""

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, definition: ControlDef) -> None:
        super().__init__(coordinator, device_id)
        self._def = definition
        self._attr_unique_id = f"hub_{device_id}_set_{definition.key}"
        self._attr_translation_key = definition.translation_key

    @property
    def is_on(self) -> bool | None:
        value = self._state.get(self._def.key)
        return None if value is None else bool(value)

    async def _set(self, on: bool) -> None:
        await self._send(self.coordinator.api.device_command(
            [device_command(self._device_id, self._state, self._def.cap, **{self._def.key: on})]))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class CozifyHubRuleSwitch(RuleNameMixin, CozifyHubLevelEntity, SwitchEntity):
    """A hub rule as a switch: enables and disables it, for automations of Home Assistant."""

    _attr_translation_key = "rule"
    _attr_icon = "mdi:script-text-outline"

    def __init__(self, coordinator: CozifyHubCoordinator, rule_id: str) -> None:
        super().__init__(coordinator, f"rule_{rule_id}")
        self.rule_id = rule_id
        self._sync_rule_name()

    @property
    def available(self) -> bool:
        return super().available and self.rule_id in self.coordinator.rules

    @property
    def is_on(self) -> bool | None:
        value = self.rule.get("is_on")
        return None if value is None else bool(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        config = self.rule.get("config") or {}
        return {"rule_id": self.rule_id, "rule_type": config.get("configType"),
                "inputs": config.get("inputs"), "outputs": config.get("outputs")}

    async def _set(self, on: bool) -> None:
        await send_command(self.coordinator, self.coordinator.api.rule_command(self.rule_id, on))
        self.rule["is_on"] = on
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class CozifyHubReadOnlySwitch(CozifyHubLevelEntity, SwitchEntity):
    """Turns the integration's read-only mode on and off.

    It changes only the entry's option and never talks to the hub; the entry reloads, so the controlling
    entities or their read-only mirrors take over.
    """

    _attr_translation_key = "read_only_mode"
    _attr_icon = "mdi:lock"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CozifyHubCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, "read_only")
        self._entry = entry

    @property
    def available(self) -> bool:
        return True  # a setting of the integration, usable also while the hub does not answer

    @property
    def is_on(self) -> bool:
        return is_read_only(self._entry)

    async def _set(self, value: bool) -> None:
        if self.is_on != value:
            self.hass.config_entries.async_update_entry(
                self._entry, options={**self._entry.options, CONF_READ_ONLY: value})  # the entry reloads

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
