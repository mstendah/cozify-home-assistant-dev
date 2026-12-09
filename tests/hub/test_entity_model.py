"""The entity model: curated definitions plus generic fallbacks, devices that appear later, the device tree."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.cozify.hub import entity as entity_module
from custom_components.cozify.hub.api import CozifyHubConnectionError
from custom_components.cozify.hub.binary_sensor import generic_binary_defs
from custom_components.cozify.hub.sensor import generic_sensor_defs, humanize

from ..common import MockConfigEntry, async_fire_time_changed, device_by_identifier
from .conftest import DEVICES, HUB_ID, entry_data

DOMAIN = "cozify"

CONTACT = {"name": "Window", "type": "CONTACT_SENSOR", "room": ["room-1"],
           "capabilities": {"values": ["CONTACT", "SELF_MOTION", "FLOW_VOLUME", "DETERIORATION", "ON_OFF"]},
           "state": {"type": "STATE_CONTACT", "open": False, "lastChange": 1793914039897, "selfMotion": True,
                     "motionLevel": 0.25, "volumeToday": 12.5, "hotWater": True, "deterioration": True,
                     "isOn": True, "reachable": True, "lastSeen": 1793914039897}}
VALVE_VALUE = {"name": "Control (%)", "type": "ANALOG", "capabilities": {"values": ["ANALOG_VALUE"]},
               "state": {"type": "STATE_ANALOG", "value": 50, "reachable": True}}
RAW_VALUE = {"name": "Raw value", "type": "ANALOG", "capabilities": {"values": ["ANALOG_VALUE"]},
             "state": {"type": "STATE_ANALOG", "value": 3, "reachable": True}}


async def _setup(hass, **data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(**data))
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _ids(hass, entry):
    return {e.unique_id: e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


async def _poll(hass):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await hass.async_block_till_done(wait_background_tasks=True)


async def _enable(hass, entry, *unique_ids):
    reg = er.async_get(hass)
    for uid in unique_ids:
        reg.async_update_entity(_ids(hass, entry)[uid].entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_the_coordinator_keeps_what_the_hub_reported(hass, hub_api):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    assert coordinator.devices["dev-plug"]["state"]["activePower"] == 12.5  # as the hub reports it
    assert coordinator.rooms["room-1"]["name"] == "Hall"
    assert coordinator.scenes == coordinator.groups == coordinator.alarms == {}
    assert coordinator.data["devices"]["dev-plug"]["active_power"] == 12.5  # normalised view stays
    assert coordinator.capabilities("dev-multi") == ["TEMPERATURE", "HUMIDITY", "MOTION"]
    assert coordinator.capabilities("nope") == []
    assert coordinator.hub_device_id == device_by_identifier(dr.async_get(hass), (DOMAIN, f"hub_{HUB_ID}"), entry.entry_id).id


async def test_the_new_readings_are_normalised(hass, hub_api):
    hub_api["get_devices"].return_value = {
        "meter": {"name": "Meter", "capabilities": {"values": ["MEASURE_POWER", "ACTIVE_CURRENT", "DEVICE"]},
                  "state": {"type": "STATE_POWER_METER", "activeCurrent": 1.5, "powerYesterday": 4.5,
                            "lastSeen": 1793914039897, "value": 7}},
        "analog": VALVE_VALUE}
    coordinator = (await _setup(hass)).runtime_data
    meter, analog = coordinator.data["devices"]["meter"], coordinator.data["devices"]["analog"]
    assert (meter["active_current"], meter["power_yesterday"], meter["last_seen"]) == (1.5, 4.5, 1793914039897)
    assert meter["analog_value"] is None  # only a device with the capability has an analog value
    assert analog["analog_value"] == 50


async def test_the_new_curated_entities(hass, hub_api):
    hub_api["get_devices"].return_value = {
        "meter": {"name": "Meter", "capabilities": {"values": ["MEASURE_POWER", "ACTIVE_CURRENT", "DEVICE"]},
                  "state": {"type": "STATE_POWER_METER", "activeCurrent": 1.5, "powerYesterday": 4.5,
                            "totalPower": 10.0, "lastSeen": 1793914039897, "reachable": True}}}
    entry = await _setup(hass)
    entities = _ids(hass, entry)
    assert hass.states.get(entities["hub_meter_active_current"].entity_id).state == "1.5"
    for key in ("power_yesterday", "last_seen"):  # noisy or rarely wanted: off until the user asks
        assert entities[f"hub_meter_{key}"].disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert entities[f"hub_meter_{key}"].entity_category is (EntityCategory.DIAGNOSTIC if key == "last_seen" else None)
    await _enable(hass, entry, "hub_meter_power_yesterday", "hub_meter_last_seen")
    entities = _ids(hass, entry)
    assert hass.states.get(entities["hub_meter_power_yesterday"].entity_id).state == "4.5"
    assert hass.states.get(entities["hub_meter_last_seen"].entity_id).state.startswith("2026-")


async def test_a_timestamp_the_hub_garbles_is_unknown(hass, hub_api):
    hub_api["get_devices"].return_value = {
        "meter": {"name": "Meter", "capabilities": {"values": ["DEVICE"]},
                  "state": {"type": "STATE_X", "lastSeen": "garbled", "reachable": True}}}
    entry = await _setup(hass)
    await _enable(hass, entry, "hub_meter_last_seen")
    assert hass.states.get(_ids(hass, entry)["hub_meter_last_seen"].entity_id).state == "unknown"


async def test_an_analog_value_is_a_percentage_when_its_name_says_so(hass, hub_api):
    hub_api["get_devices"].return_value = {"valve": VALVE_VALUE, "raw": RAW_VALUE}
    entry = await _setup(hass)
    entities = _ids(hass, entry)
    percent = hass.states.get(entities["hub_valve_analog_value"].entity_id)
    assert (percent.state, percent.attributes["unit_of_measurement"]) == ("50", "%")
    raw = hass.states.get(entities["hub_raw_analog_value"].entity_id)
    assert raw.state == "3" and "unit_of_measurement" not in raw.attributes
    assert not [uid for uid in entities if "_x_value" in uid]  # not repeated as a generic diagnostic sensor


async def test_connectivity_follows_the_device_and_says_when_it_was_last_heard(hass, hub_api):
    state = {"type": "STATE_SOCKET", "isOn": True, "reachable": True, "lastSeen": 1793914039897}
    hub_api["get_devices"].return_value = {"plug": {"name": "Plug", "capabilities": {"values": ["ON_OFF", "DEVICE"]},
                                                     "state": state}}
    entry = await _setup(hass)
    entity = _ids(hass, entry)["hub_plug_reachable"]
    assert entity.entity_id == "binary_sensor.plug_connectivity" and entity.entity_category is EntityCategory.DIAGNOSTIC
    assert hass.states.get(entity.entity_id).state == "on"
    assert "last_seen" not in hass.states.get(entity.entity_id).attributes
    hub_api["get_devices"].return_value = {"plug": {**hub_api["get_devices"].return_value["plug"],
                                                     "state": {**state, "reachable": False}}}
    await _poll(hass)
    unreachable = hass.states.get(entity.entity_id)
    assert unreachable.state == "off"  # available, and off
    assert unreachable.attributes["last_seen"].startswith("2026-")
    assert hass.states.get("switch.plug").state == "unavailable"
    # no usable time: no attribute
    hub_api["get_devices"].return_value["plug"]["state"]["lastSeen"] = None
    await _poll(hass)
    assert "last_seen" not in hass.states.get(entity.entity_id).attributes


async def test_connectivity_is_unavailable_when_the_hub_does_not_answer(hass, hub_api):
    entry = await _setup(hass)
    hub_api["get_devices"].side_effect = CozifyHubConnectionError("down")
    await _poll(hass)
    entity_id = _ids(hass, entry)["hub_dev-plug_reachable"].entity_id
    assert hass.states.get(entity_id).state == "unavailable"


async def test_documented_attributes_without_a_curated_entity_get_a_generic_one(hass, hub_api):
    hub_api["get_devices"].return_value = {"window": CONTACT}
    entry = await _setup(hass)
    entities = _ids(hass, entry)
    generic = {uid: e for uid, e in entities.items() if "_x_" in uid}
    assert set(generic) == {"hub_window_x_lastChange", "hub_window_x_selfMotion", "hub_window_x_motionLevel",
                            "hub_window_x_volumeToday", "hub_window_x_deterioration"}
    for e in generic.values():
        assert e.disabled_by is er.RegistryEntryDisabler.INTEGRATION and e.entity_category is EntityCategory.DIAGNOSTIC
    assert generic["hub_window_x_lastChange"].domain == "sensor" and generic["hub_window_x_selfMotion"].domain == "binary_sensor"
    assert generic["hub_window_x_motionLevel"].original_name == "Motion level"
    # curated attributes, writable ones (hotWater) and controls (isOn) are not repeated
    assert not [uid for uid in entities if uid.endswith(("_x_open", "_x_hotWater", "_x_isOn", "_x_lastSeen"))]
    await _enable(hass, entry, *generic)
    entities = _ids(hass, entry)
    assert hass.states.get(entities["hub_window_x_motionLevel"].entity_id).state == "0.25"
    assert hass.states.get(entities["hub_window_x_volumeToday"].entity_id).state == "12.5"
    assert hass.states.get(entities["hub_window_x_selfMotion"].entity_id).state == "on"
    assert hass.states.get(entities["hub_window_x_lastChange"].entity_id).state.startswith("2026-")


async def test_a_generic_entity_needs_a_documented_capability_and_a_value(hass, hub_api):
    device = {"name": "X", "capabilities": {"values": ["SELF_MOTION", "NOT_IN_THE_DOCS", "SHUTTER", "PM25", "BASS"]},
              "state": {"type": "STATE_X", "motionLevel": [1, 2], "lastSelfMotion": None, "calibrating": True,
                        "motorStatus": 1, "rcData": {"bass": 3}}}
    hub_api["get_devices"].return_value = {"x": device}
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    keys = {d.key for d in generic_sensor_defs(coordinator, "x")}
    assert keys == {"x_lastSelfMotion"}  # a list is no sensor value; controls' attributes are shown elsewhere
    assert generic_binary_defs(coordinator, "x") == []  # calibrating belongs to the shutter control
    assert generic_sensor_defs(coordinator, "gone") == [] and generic_binary_defs(coordinator, "gone") == []


def test_attribute_names_are_made_readable():
    assert humanize("motionLevel") == "Motion level" and humanize("co2_ppm") == "Co2 ppm"
    assert humanize("lux") == "Lux"


async def test_a_device_paired_later_gets_its_entities_without_a_reload(hass, hub_api):
    entry = await _setup(hass)
    before = set(_ids(hass, entry))
    hub_api["get_devices"].return_value = {**DEVICES, "dev-new": CONTACT, "dev-new2": VALVE_VALUE}
    await _poll(hass)
    after = _ids(hass, entry)
    new = set(after) - before
    assert {"hub_dev-new_open", "hub_dev-new_reachable", "hub_dev-new2_analog_value",
            "hub_dev-new_x_motionLevel"} <= new
    # a device with ON_OFF gets its switch too (every platform follows the devices that appear later)
    assert all(uid == "hub_dev-new" or uid.startswith(("hub_dev-new_", "hub_dev-new2_")) for uid in new)
    assert after["hub_dev-new"].domain == "switch"
    assert hass.states.get(after["hub_dev-new_open"].entity_id).state == "off"
    # an existing device's entities are not made twice, and another poll adds nothing
    await _poll(hass)
    assert set(_ids(hass, entry)) == set(after)
    assert device_by_identifier(dr.async_get(hass), (DOMAIN, "hub_dev-new"), entry.entry_id)


async def test_a_device_that_goes_and_returns_keeps_its_entities(hass, hub_api):
    entry = await _setup(hass)
    hub_api["get_devices"].return_value = {k: v for k, v in DEVICES.items() if k != "dev-multi"}
    await _poll(hass)
    assert hass.states.get(_ids(hass, entry)["hub_dev-multi_temperature"].entity_id).state == "unavailable"
    hub_api["get_devices"].return_value = DEVICES
    await _poll(hass)
    assert hass.states.get(_ids(hass, entry)["hub_dev-multi_temperature"].entity_id).state == "21.5"


async def test_a_generic_entity_the_user_enabled_is_not_removed_when_the_hub_stops_reporting_it(hass, hub_api):
    hub_api["get_devices"].return_value = {"window": CONTACT}
    entry = await _setup(hass)
    await _enable(hass, entry, "hub_window_x_motionLevel")
    state = {k: v for k, v in CONTACT["state"].items() if k != "motionLevel"}
    hub_api["get_devices"].return_value = {"window": {**CONTACT, "state": state}}
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert "hub_window_x_motionLevel" in _ids(hass, entry)
    assert hass.states.get(_ids(hass, entry)["hub_window_x_motionLevel"].entity_id).attributes.get("restored")


async def test_an_entity_this_release_does_not_make_is_still_removed(hass, hub_api):
    """The cleanup after setup keeps working for what it was made for (a colour temperature read as a temperature)."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id,
                                                    identifiers={(DOMAIN, "hub_dev-ct")}, name="Desk")
    er.async_get(hass).async_get_or_create("sensor", DOMAIN, "hub_dev-ct_temperature", config_entry=entry,
                                           device_id=device.id)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert "hub_dev-ct_temperature" not in _ids(hass, entry)


@pytest.fixture(params=[True, False], ids=["via_device_id", "via_device"])
def via(request, monkeypatch):
    if request.param and not entity_module._supports_via_device_id():
        pytest.skip("this Home Assistant links a device to its parent by identifier only (before 2026.8)")
    monkeypatch.setattr(entity_module, "SUPPORTS_VIA_DEVICE_ID", request.param)
    return request.param


async def test_devices_are_connected_to_the_hub_either_way(hass, hub_api, via):
    entry = await _setup(hass)
    dev_reg = dr.async_get(hass)
    hub = device_by_identifier(dev_reg, (DOMAIN, f"hub_{HUB_ID}"), entry.entry_id)
    device = device_by_identifier(dev_reg, (DOMAIN, "hub_dev-light"), entry.entry_id)
    assert device.via_device_id == hub.id and hub.via_device_id is None
    assert device.identifiers == {(DOMAIN, "hub_dev-light")}


def test_via_device_id_is_detected_from_the_device_info_type(monkeypatch):
    assert entity_module._supports_via_device_id() is entity_module.SUPPORTS_VIA_DEVICE_ID
    monkeypatch.setattr(entity_module, "DeviceInfo", SimpleNamespace(__annotations__={"identifiers": set}))
    assert entity_module._supports_via_device_id() is False

    class Broken:
        @property
        def __annotations__(self):
            raise RuntimeError("no annotations")

    monkeypatch.setattr(entity_module, "DeviceInfo", Broken())
    assert entity_module._supports_via_device_id() is False


async def test_entities_unload_with_the_entry(hass, hub_api):
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get("sensor.hall_hall_sensor_temperature").state == "unavailable"
