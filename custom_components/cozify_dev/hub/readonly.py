"""Read-only mode: nothing is ever written to the hub.

An entry in read-only mode loads only the platforms that report (``READ_ONLY_PLATFORMS``), and the API client
refuses every write besides (``api.py``). What would have controlled something is shown as a plain sensor or
binary sensor instead, so the state stays visible to dashboards and automations: the on/off of a socket or a
light, a thermostat's target temperature, a curtain's position, a valve's opening, a ventilation unit's mode, an
air conditioner's mode, the writable values and the hub's rules.

The mirrors have unique ids of their own (``hub_{device id}_power``, ``_target_temperature``, ``_cover_position``
...), never the ``hub_{device id}`` of the controlling entity: the controlling entities stay in the registry while
the mode lasts (the cleanup after setup leaves them alone), and come back with their entity ids and history when
full control is turned on again. The mirrors of the mode that ends are removed.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature

from .const import CONF_INVERT_COVERS, CONF_READ_ONLY, PLATFORMS
from .controls import AIRCON_MODES, FAN_SPEEDS, VU_MODES, ControlDef, control_defs
from .cover import cover_position
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, CozifyHubLevelEntity, RuleNameMixin
from .valve import valve_position

# Read-only mode loads only these platforms; the switch platform holds just the read-only switch itself (and the
# appliance learning switches of the meters). Select, text and button are only the appliance learning's, which
# writes nothing to the hub.
READ_ONLY_PLATFORMS = ["binary_sensor", "event", "sensor", "switch", "select", "text", "button"]


def is_read_only(entry: ConfigEntry) -> bool:
    return bool(entry.options.get(CONF_READ_ONLY, False))


def platforms_for(entry: ConfigEntry) -> list[str]:
    return READ_ONLY_PLATFORMS if is_read_only(entry) else PLATFORMS


def invert_covers(entry: ConfigEntry) -> bool:
    return bool(entry.options.get(CONF_INVERT_COVERS, False))


class PowerBinarySensor(CozifyHubEntity, BinarySensorEntity):
    """The on/off state of a socket, relay, light or thermostat."""

    _attr_device_class = BinarySensorDeviceClass.POWER  # named by its device class

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}_power"

    @property
    def is_on(self) -> bool | None:
        value = self._state.get("isOn")
        return None if value is None else bool(value)


class ControlStateBinarySensor(CozifyHubEntity, BinarySensorEntity):
    """A writable on/off value (mute, a signal output, ...) shown read-only."""

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, definition: ControlDef) -> None:
        super().__init__(coordinator, device_id)
        self._def = definition
        self._attr_unique_id = f"hub_{device_id}_state_{definition.key}"
        self._attr_translation_key = definition.translation_key

    @property
    def is_on(self) -> bool | None:
        value = self._state.get(self._def.key)
        return None if value is None else bool(value)


class RuleBinarySensor(RuleNameMixin, CozifyHubLevelEntity, BinarySensorEntity):
    """Whether a hub rule is enabled."""

    _attr_translation_key = "rule"
    _attr_icon = "mdi:script-text-outline"

    def __init__(self, coordinator: CozifyHubCoordinator, rule_id: str) -> None:
        super().__init__(coordinator, f"rule_state_{rule_id}")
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
        return {"rule_id": self.rule_id, "rule_type": (self.rule.get("config") or {}).get("configType")}


class _Mirror(CozifyHubEntity, SensorEntity):
    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, key: str, translation_key: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}_{key}"
        self._attr_translation_key = f"hub_{translation_key}"


class SetpointSensor(_Mirror):
    """A thermostat's or air conditioner's target temperature."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "target_temperature", "target_temperature")

    @property
    def native_value(self) -> float | None:
        return self._state.get("targetTemp")


class CoverPositionSensor(_Mirror):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:blinds"

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, invert: bool) -> None:
        super().__init__(coordinator, device_id, "cover_position", "cover_position")
        self._invert = invert

    @property
    def native_value(self) -> int | None:
        return cover_position(self._state.get("liftPct"), self._invert)


class ValveOpeningSensor(_Mirror):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:valve"

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "valve_opening", "valve_opening")
        self._percent_scale = False

    @property
    def native_value(self) -> int | None:
        raw = self._state.get("openPct")
        if isinstance(raw, (int, float)) and raw > 1:
            self._percent_scale = True
        return valve_position(raw, self._percent_scale)


class VentilationModeSensor(_Mirror):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(VU_MODES.values())
    _attr_icon = "mdi:hvac"

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "ventilation_mode", "ventilation_mode")

    @property
    def native_value(self) -> str | None:
        try:
            return VU_MODES.get(int(self._state.get("mode")))
        except (TypeError, ValueError):
            return None


class FanSpeedSensor(_Mirror):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["off", *FAN_SPEEDS, "auto"]
    _attr_icon = "mdi:fan"

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "fan_speed", "fan_speed")

    @property
    def native_value(self) -> str | None:
        try:
            code = int(self._state.get("fanMode"))
        except (TypeError, ValueError):
            return None
        return self._attr_options[code] if 0 <= code < len(self._attr_options) else None


class AirconModeSensor(_Mirror):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["off", *AIRCON_MODES]
    _attr_icon = "mdi:air-conditioner"

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "aircon_mode", "aircon_mode")

    @property
    def native_value(self) -> str | None:
        if self._state.get("isOn") is False:
            return "off"
        mode = self._state.get("mode")
        return mode if mode in AIRCON_MODES else None


class ControlValueSensor(_Mirror):
    """A writable value (a setpoint, a volume, ...) shown read-only."""

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, definition: ControlDef) -> None:
        super().__init__(coordinator, device_id, f"value_{definition.key}", definition.translation_key)
        self._def = definition
        self._attr_native_unit_of_measurement = definition.unit
        if definition.temperature:
            self._attr_device_class = SensorDeviceClass.TEMPERATURE

    @property
    def native_value(self) -> Any:
        return self._state.get(self._def.key)


def mirror_sensors(coordinator: CozifyHubCoordinator, device_id: str, invert: bool) -> list[Any]:
    """The read-only sensors of one device."""
    caps = set(coordinator.capabilities(device_id))
    out: list[Any] = []
    if "LIFT" in caps:
        out.append(CoverPositionSensor(coordinator, device_id, invert))
    if "VALVE" in caps:
        out.append(ValveOpeningSensor(coordinator, device_id))
    if "VU" in caps:
        out.append(VentilationModeSensor(coordinator, device_id))
    if "FAN_MODE" in caps:
        out.append(FanSpeedSensor(coordinator, device_id))
    if "AIRCON" in caps:
        out.append(AirconModeSensor(coordinator, device_id))
    if "AIRCON" in caps or "CONTROL_TEMPERATURE" in caps:
        out.append(SetpointSensor(coordinator, device_id))
    out += [ControlValueSensor(coordinator, device_id, d) for d in control_defs(caps, "number")]
    return out


def mirror_binary_sensors(coordinator: CozifyHubCoordinator, device_id: str) -> list[Any]:
    """The read-only binary sensors of one device."""
    caps = set(coordinator.capabilities(device_id))
    out: list[Any] = [PowerBinarySensor(coordinator, device_id)] if "ON_OFF" in caps else []
    return out + [ControlStateBinarySensor(coordinator, device_id, d) for d in control_defs(caps, "switch")]

