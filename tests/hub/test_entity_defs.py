"""The curated sensor definitions: base unique id keys kept, values and presentation as the table platforms had."""
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import EntityCategory

from custom_components.cozify.hub import entity_defs as defs
from custom_components.cozify.hub.coordinator import CozifyHubCoordinator

from .conftest import DEVICES, ROOMS


def normalised(device_id):
    return CozifyHubCoordinator._normalize(None, device_id, DEVICES[device_id], {"room-1": ROOMS["room-1"]["name"]})


# every unique id suffix the base table platforms made: they must stay
BASE_SENSOR_KEYS = {
    "temperature", "humidity", "pressure", "lux", "co2_ppm", "voc_ppm", "active_power", "power",
    "phase_power_1", "phase_power_2", "phase_power_3", "phase_current_1", "phase_current_2", "phase_current_3",
    "phase_voltage_1", "phase_voltage_2", "phase_voltage_3", "total_power", "power_today", "battery", "battery_v",
    "rssi", "flow", "flow_volume", "flow_temperature", "fresh_temperature", "supply_temperature",
    "extract_temperature", "heating_demand",
}
BASE_BINARY_KEYS = {"motion", "open", "alert", "moisture", "twilight", "low_temp", "co_detected", "battery_low",
                    "siren_on"}


def test_every_base_unique_id_key_is_still_defined():
    assert BASE_SENSOR_KEYS <= set(defs.keys(defs.SENSORS))
    assert BASE_BINARY_KEYS <= set(defs.keys(defs.BINARY_SENSORS))


def test_keys_are_unique_and_new_ones_are_the_documented_additions():
    sensors, binary = defs.keys(defs.SENSORS), defs.keys(defs.BINARY_SENSORS)
    assert len(sensors) == len(set(sensors)) and len(binary) == len(set(binary))
    assert set(sensors) - BASE_SENSOR_KEYS == {"active_current", "power_yesterday", "analog_value", "last_seen"}
    assert set(binary) - BASE_BINARY_KEYS == {"reachable"}


def test_the_base_presentation_is_kept():
    by_key = {d.key: d for d in defs.SENSORS}
    assert (by_key["co2_ppm"].name, by_key["co2_ppm"].device_class) == ("CO₂", SensorDeviceClass.CO2)
    assert by_key["pressure"].device_class is SensorDeviceClass.ATMOSPHERIC_PRESSURE and by_key["pressure"].unit == "Pa"
    assert by_key["phase_power_2"].name == "Power L2" and by_key["phase_voltage_3"].name == "Voltage L3"
    assert by_key["power_today"].state_class is SensorStateClass.TOTAL_INCREASING
    assert by_key["battery"].category is EntityCategory.DIAGNOSTIC and by_key["lux"].unit == "lx"
    assert by_key["flow_volume"].unit == "L" and by_key["rssi"].unit == "dBm"
    assert by_key["fresh_temperature"].name == "Fresh Air Temp"
    open_ = {d.key: d for d in defs.BINARY_SENSORS}["open"]
    assert open_.device_class.value == "door" and open_.name == "Contact"
    assert {d.key: d for d in defs.BINARY_SENSORS}["battery_low"].category is None


def test_new_entities_are_diagnostic_or_disabled():
    new = {d.key: d for d in (*defs.SENSORS, *defs.BINARY_SENSORS)}
    assert not new["power_yesterday"].enabled and not new["last_seen"].enabled
    assert new["last_seen"].category is EntityCategory.DIAGNOSTIC and new["reachable"].category is EntityCategory.DIAGNOSTIC
    assert new["reachable"].name is None  # the device class names it
    assert all(d.enabled for d in defs.SENSORS if d.key in BASE_SENSOR_KEYS)


def test_heating_demand_is_a_percentage():
    heating = {d.key: d for d in defs.SENSORS}["heating_demand"]
    assert heating.value({"heating_demand": 0.4}) == 40.0
    assert heating.value({"heating_demand": 0.123456}) == 12.3
    assert heating.value({"heating_demand": None}) is None and heating.value({}) is None


def test_a_definition_applies_when_it_has_a_value():
    assert defs.keys(defs.applicable_sensors(normalised("dev-plug"))) == ["active_power"]
    assert defs.keys(defs.applicable_sensors(normalised("dev-multi"))) == ["temperature", "humidity"]
    assert defs.keys(defs.applicable_binary_sensors(normalised("dev-multi"))) == ["motion", "reachable"]
    assert defs.keys(defs.applicable_sensors(normalised("dev-thermostat"))) == ["temperature", "heating_demand"]
    assert defs.keys(defs.applicable_sensors(normalised("dev-vu"))) == ["supply_temperature"]
    assert defs.applicable_sensors({}) == []


def test_a_light_has_no_temperature_sensor():
    """A light's ``temperature`` is its colour temperature in Kelvin, not a reading."""
    assert defs.applicable_sensors(normalised("dev-ct")) == []


def test_curated_tables_are_indexed_by_capability():
    assert [d.key for d in defs.CURATED_SENSORS["PHASE_P"]] == ["phase_power_1", "phase_power_2", "phase_power_3"]
    assert [d.key for d in defs.CURATED_BINARY["DEVICE"]] == ["reachable"]
    assert defs.CURATED_ATTRS["MEASURE_POWER"] == {"totalPower", "powerToday", "powerYesterday"}
    assert defs.CURATED_ATTRS["CONTROL_TEMPERATURE"] == {"targetTemp", "heatingDemand"}
    assert {"liftPct"} == defs.CURATED_ATTRS["LIFT"] and "DEVICE" in defs.CURATED_ATTRS


def test_ppm_unit_is_available():
    assert defs.CONCENTRATION_PARTS_PER_MILLION == "ppm"
    assert "ON_OFF" in defs.CONTROL_CAPABILITIES
