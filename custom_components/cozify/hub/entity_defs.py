"""What the Cozify HUB's sensors and binary sensors look like: one definition per measurement.

A definition reads its value from the normalised device (``coordinator.data["devices"][id]``, the flat
dict with the keys of ``CozifyHubCoordinator._normalize``) and carries the presentation. ``key`` is the
unique id suffix, ``hub_{device id}_{key}``: **the keys here are the ones existing entries already have
and never change**, because the registry keys entities on them (``tests/hub/test_identity.py`` guards them).
A definition applies to a device when its value is not None, the rule the table platforms always had.

``capability`` and ``attr`` say which capability and state attribute of the hub API (``spec.py``) the
value comes from. Everything the API documents that no definition covers (``CURATED_ATTRS``) can be shown
as a generic, diagnostic entity that is disabled by default, so the integration keeps up when the
documentation grows.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import homeassistant.const as _const
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfVolume,
)

# Newer Home Assistant moved ppm to UnitOfRatio; keep working on older cores too.
CONCENTRATION_PARTS_PER_MILLION = (
    _const.UnitOfRatio.PARTS_PER_MILLION
    if hasattr(_const, "UnitOfRatio")
    else _const.CONCENTRATION_PARTS_PER_MILLION
)

LIGHT_LUX = "lx"

# Capabilities that dedicated platforms cover; their writable attributes are controls, not sensors.
CONTROL_CAPABILITIES = {
    "ON_OFF", "CONTROL_LIGHT", "BRIGHTNESS", "COLOR_HS", "COLOR_TEMP", "TRANSITION",
    "COLOR_RGB", "COLOR_XY", "COLOR_LOOP", "CONTROL_TEMPERATURE", "LIFT", "TILT", "SHUTTER",
}


@dataclass(frozen=True)
class SensorDef:
    """A sensor. ``name`` is the English name shown after the device name (None: the device class names it)."""

    key: str
    name: str | None
    value: Callable[[Mapping[str, Any]], Any]
    device_class: SensorDeviceClass | None = None
    unit: str | None = None
    state_class: SensorStateClass | None = None
    category: EntityCategory | None = None
    enabled: bool = True
    capability: str | None = None
    attr: str | None = None


@dataclass(frozen=True)
class BinaryDef:
    """A binary sensor; the fields are those of ``SensorDef``."""

    key: str
    name: str | None
    value: Callable[[Mapping[str, Any]], Any]
    device_class: BinarySensorDeviceClass | None = None
    category: EntityCategory | None = None
    enabled: bool = True
    capability: str | None = None
    attr: str | None = None


def _get(key: str) -> Callable[[Mapping[str, Any]], Any]:
    return lambda device: device.get(key)


def _percent(key: str) -> Callable[[Mapping[str, Any]], Any]:
    """A fraction 0 to 1 shown as a percentage (the hub reports ``heatingDemand`` as 0.4 for 40 %)."""

    def getter(device: Mapping[str, Any]) -> Any:
        value = device.get(key)
        return None if value is None else round(value * 100, 1)

    return getter


M = SensorStateClass.MEASUREMENT
TI = SensorStateClass.TOTAL_INCREASING
D = EntityCategory.DIAGNOSTIC
C = SensorDeviceClass
TEMP = UnitOfTemperature.CELSIUS
W = UnitOfPower.WATT


def _temperature(key: str, name: str, cap: str, attr: str) -> SensorDef:
    return SensorDef(key, name, _get(key), C.TEMPERATURE, TEMP, M, capability=cap, attr=attr)


def _phase_defs(kind: str, label: str, device_class: SensorDeviceClass, unit: str, cap: str, attr: str):
    return [SensorDef(f"phase_{kind}_{i}", f"{label} L{i}", _get(f"phase_{kind}_{i}"), device_class, unit, M,
                      capability=cap, attr=attr) for i in (1, 2, 3)]


SENSORS: tuple[SensorDef, ...] = (
    _temperature("temperature", "Temperature", "TEMPERATURE", "temperature"),
    SensorDef("humidity", "Humidity", _get("humidity"), C.HUMIDITY, PERCENTAGE, M, capability="HUMIDITY",
              attr="humidity"),
    SensorDef("pressure", "Pressure", _get("pressure"), C.ATMOSPHERIC_PRESSURE, UnitOfPressure.PA, M,
              capability="PRESSURE", attr="pressure"),
    SensorDef("lux", "Illuminance", _get("lux"), C.ILLUMINANCE, LIGHT_LUX, M, capability="LUX", attr="lux"),
    SensorDef("co2_ppm", "CO₂", _get("co2_ppm"), C.CO2, CONCENTRATION_PARTS_PER_MILLION, M, capability="CO2",
              attr="co2Ppm"),
    SensorDef("voc_ppm", "VOC", _get("voc_ppm"), C.VOLATILE_ORGANIC_COMPOUNDS_PARTS,
              CONCENTRATION_PARTS_PER_MILLION, M, capability="VOC", attr="vocPpm"),
    SensorDef("active_power", "Power", _get("active_power"), C.POWER, W, M, capability="ACTIVE_POWER",
              attr="activePower"),
    SensorDef("power", "Power", _get("power"), C.POWER, W, M, attr="power"),  # an older state key
    SensorDef("active_current", "Current", _get("active_current"), C.CURRENT, UnitOfElectricCurrent.AMPERE, M,
              capability="ACTIVE_CURRENT", attr="activeCurrent"),
    *_phase_defs("power", "Power", C.POWER, W, "PHASE_P", "phaseP"),
    *_phase_defs("current", "Current", C.CURRENT, UnitOfElectricCurrent.AMPERE, "PHASE_I", "phaseI"),
    *_phase_defs("voltage", "Voltage", C.VOLTAGE, UnitOfElectricPotential.VOLT, "PHASE_U", "phaseU"),
    SensorDef("total_power", "Energy", _get("total_power"), C.ENERGY, UnitOfEnergy.KILO_WATT_HOUR, TI,
              capability="MEASURE_POWER", attr="totalPower"),
    SensorDef("power_today", "Energy Today", _get("power_today"), C.ENERGY, UnitOfEnergy.KILO_WATT_HOUR, TI,
              capability="MEASURE_POWER", attr="powerToday"),
    SensorDef("power_yesterday", "Energy Yesterday", _get("power_yesterday"), C.ENERGY,
              UnitOfEnergy.KILO_WATT_HOUR, None, enabled=False, capability="MEASURE_POWER",
              attr="powerYesterday"),
    SensorDef("battery", "Battery", _get("battery"), C.BATTERY, PERCENTAGE, M, D, attr="battery"),
    SensorDef("battery_v", "Battery Voltage", _get("battery_v"), C.VOLTAGE, UnitOfElectricPotential.VOLT, M, D,
              capability="BATTERY_U", attr="batteryV"),
    SensorDef("rssi", "Signal Strength", _get("rssi"), C.SIGNAL_STRENGTH, SIGNAL_STRENGTH_DECIBELS_MILLIWATT, M, D,
              capability="RSSI", attr="rssi"),
    SensorDef("flow", "Water Flow", _get("flow"), None, "l/h", M, capability="FLOW", attr="flow"),
    SensorDef("flow_volume", "Water Volume", _get("flow_volume"), C.WATER, UnitOfVolume.LITERS, TI,
              capability="FLOW_VOLUME", attr="volume"),
    _temperature("flow_temperature", "Water Temperature", "FLOW_TEMPERATURE", "flowTemp"),
    _temperature("fresh_temperature", "Fresh Air Temp", "VU", "freshTemperature"),
    _temperature("supply_temperature", "Supply Air Temp", "VU", "supplyTemperature"),
    _temperature("extract_temperature", "Extract Air Temp", "VU", "extractTemperature"),
    SensorDef("heating_demand", "Heating Demand", _percent("heating_demand"), None, PERCENTAGE, M,
              capability="CONTROL_TEMPERATURE", attr="heatingDemand"),
    # A generic analog value (for example a BACnet valve position). The hub gives no unit, so the entity
    # shows % when the device's name says "(%)".
    SensorDef("analog_value", "Value", _get("analog_value"), None, None, M, capability="ANALOG_VALUE",
              attr="value"),
    SensorDef("last_seen", "Last Seen", _get("last_seen"), C.TIMESTAMP, None, None, D, False, "DEVICE",
              "lastSeen"),
)

B = BinarySensorDeviceClass
BINARY_SENSORS: tuple[BinaryDef, ...] = (
    BinaryDef("motion", "Motion", _get("motion"), B.MOTION, capability="MOTION", attr="motion"),
    BinaryDef("open", "Contact", _get("open"), B.DOOR, capability="CONTACT", attr="open"),
    BinaryDef("alert", "Smoke", _get("alert"), B.SMOKE, capability="SMOKE", attr="alert"),
    BinaryDef("moisture", "Moisture", _get("moisture"), B.MOISTURE, capability="MOISTURE", attr="moisture"),
    BinaryDef("twilight", "Twilight", _get("twilight"), B.LIGHT, capability="TWILIGHT", attr="twilight"),
    BinaryDef("low_temp", "Low Temperature", _get("low_temp"), B.COLD, capability="LOW_TEMP", attr="lowTemp"),
    BinaryDef("co_detected", "Carbon Monoxide", _get("co_detected"), B.CO, capability="CO", attr="coDetected"),
    BinaryDef("battery_low", "Battery Low", _get("battery_low"), B.BATTERY, capability="BATTERY_U",
              attr="batteryLow"),
    BinaryDef("siren_on", "Siren", _get("siren_on"), B.SOUND, capability="SIREN", attr="sirenOn"),
    BinaryDef("reachable", None, _get("reachable"), B.CONNECTIVITY, D, capability="DEVICE", attr="reachable"),
)

CURATED_SENSORS: dict[str, list[SensorDef]] = {}
for _sensor in SENSORS:
    if _sensor.capability:
        CURATED_SENSORS.setdefault(_sensor.capability, []).append(_sensor)
CURATED_BINARY: dict[str, list[BinaryDef]] = {}
for _binary in BINARY_SENSORS:
    if _binary.capability:
        CURATED_BINARY.setdefault(_binary.capability, []).append(_binary)

# What the curated entities and the controlling platforms already show; the generic fallback skips these.
_CONTROLLED_ATTRS: dict[str, set[str]] = {
    "CONTROL_TEMPERATURE": {"targetTemp"}, "GENERATE_ALERT": {"alert"}, "ON_OFF": {"isOn"},
    "LIFT": {"liftPct"}, "TILT": {"tiltPct"}, "COLOR_HS": {"hue", "saturation"}, "BRIGHTNESS": {"brightness"},
    "COLOR_TEMP": {"temperature"}, "TRANSITION": {"transitionMsec"}, "SHUTTER": {"motorStatus", "calibrating"},
}
CURATED_ATTRS: dict[str, set[str]] = {cap: set(attrs) for cap, attrs in _CONTROLLED_ATTRS.items()}
for _definition in (*SENSORS, *BINARY_SENSORS):
    if _definition.capability and _definition.attr:
        CURATED_ATTRS.setdefault(_definition.capability, set()).add(_definition.attr)


def applicable_sensors(device: Mapping[str, Any]) -> list[SensorDef]:
    """The sensor definitions that have a value in this normalised device."""
    return [d for d in SENSORS if d.value(device) is not None]


def applicable_binary_sensors(device: Mapping[str, Any]) -> list[BinaryDef]:
    """The binary sensor definitions that have a value in this normalised device."""
    return [d for d in BINARY_SENSORS if d.value(device) is not None]


def keys(definitions: Iterable[SensorDef | BinaryDef]) -> list[str]:
    """The unique id suffixes of some definitions."""
    return [d.key for d in definitions]
