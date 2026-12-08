"""The diagnostics of a hub: stable placeholders, no private value, the raw state of the new device families."""
import json
import time
from types import SimpleNamespace

from custom_components.cozify.diagnostics import async_get_config_entry_diagnostics
from custom_components.cozify.hub.diagnostics import Anonymizer, expiry, hub_diagnostics, new_family_devices

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, HUB_IP, ROOMS, entry_data, jwt

DOMAIN = "cozify"
SECRET_NAME = "Maple Residence"
ROOM = "Loft"  # a short name: replaced as a whole word only
MAC = "00:00:5e:00:53:01"


def _devices():
    devices = json.loads(json.dumps(DEVICES))
    devices["dev-light"]["name"] = f"{SECRET_NAME} ceiling"
    devices["dev-light"]["state"]["note"] = f"set in the {ROOM} by the hub at {HUB_IP} ({MAC})"
    devices["dev-light"]["state"]["wifiSsid"] = "NeighbourNet"
    devices["dev-vu"]["mode_capabilities"] = {"HOME": ["fan"], "label": f"{SECRET_NAME} unit"}
    devices["dev-unknown"] = {"name": "Camera", "type": "CAMERA", "capabilities": {"values": ["RECORD_VIDEO", "NEW_CAP"]},
                              "state": {"type": "STATE_DEVICE"}}
    devices["dev-roomless"] = {"name": "Roomless", "type": "SHUTTER", "room": "room-9", "capabilities": ["LIFT"],
                               "state": {"type": "STATE_SHUTTER", "liftPct": 5}}
    devices["dev-listroom"] = {"name": "In loft", "type": "VALVE", "room": ["room-1"],
                               "capabilities": {"values": ["VALVE"]}, "state": {"type": "STATE_VALVE", "openPct": 0.5}}
    return devices


async def _setup(hass, hub_api, **data):
    hub_api["get_devices"].return_value = _devices()
    hub_api["get_rooms"].return_value = {"room-1": {"id": "room-1", "name": ROOM}}
    hub_api["get_scenes"].return_value = {"scene-1": {"id": "scene-1", "name": f"{SECRET_NAME} evening"}}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, title=SECRET_NAME, data=entry_data(**data))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_nothing_private_is_in_the_diagnostics(hass, hub_api):
    cloud = jwt({"exp": time.time() + 86400 * 20})
    key = jwt({"exp": time.time() + 86400 * 25, "hub_name": SECRET_NAME})
    entry = await _setup(hass, hub_api, cloud_token=cloud, hub_token=key, hub_name=SECRET_NAME)
    coordinator = entry.runtime_data
    coordinator.rules = {"rule-1": {"config": {"name": f"{SECRET_NAME} rule", "configType": "X"}, "is_on": True}}
    out = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(out)
    for private in (SECRET_NAME, HUB_IP, MAC, HUB_ID, "user@example.com", cloud, key, "NeighbourNet",
                    "dev-light", "dev-vu", "room-1", "scene-1", "rule-1", "hub-key"):
        assert private not in text, private
    assert f" {ROOM} " not in text and "[name]" in text  # the short room name went as a whole word
    assert out["entry"]["kind"] == "hub"
    assert out["entry"]["data"]["connection_mode"] == "local"
    assert out["hub"]["local"] is True and out["hub"]["read_only"] is False
    assert out["auth"]["cloud_token_expires"] and out["auth"]["hub_key_expires"]
    assert out["counts"]["devices"] == len(_devices())
    assert out["capabilities_not_in_spec"] == {"NEW_CAP": 1}
    unsupported = out["device_types_without_dedicated_platform"]
    assert list(unsupported) == ["CAMERA"] and unsupported["CAMERA"][0].startswith("device ")


async def test_placeholders_are_stable_and_follow_the_sorted_ids(hass, hub_api):
    entry = await _setup(hass, hub_api)
    first = await async_get_config_entry_diagnostics(hass, entry)
    second = await async_get_config_entry_diagnostics(hass, entry)
    assert first == second
    devices = first["devices"]
    assert sorted(devices) == sorted(f"dev-{n}" for n in range(1, len(_devices()) + 1))
    assert devices["dev-1"]["model"] is None and "state_keys" in devices["dev-1"]
    assert devices["dev-1"]["type"] == "POWER_SOCKET"  # dev-away, the first of the sorted ids
    anon = Anonymizer(entry.runtime_data)
    assert anon.id("dev-away") == "dev-1" and anon.label("dev-away") == "device 1" and anon.id("nothing") == "unknown"
    assert anon.label("room-1") == "room 1" and anon.label(None) == "unknown"


async def test_the_new_families_come_with_their_raw_state(hass, hub_api):
    entry = await _setup(hass, hub_api)
    out = (await async_get_config_entry_diagnostics(hass, entry))["new_family_devices"]
    assert {"VENTILATION", "SHUTTER", "VALVE"} <= {d["type"] for d in out}
    vu = next(d for d in out if "mode_capabilities" in d)
    assert vu["mode_capabilities"]["label"] == "[name] unit" and SECRET_NAME not in json.dumps(out)
    assert vu["state"]["mode"] == 3 and vu["label"].startswith("device ")
    valve = next(d for d in out if d["type"] == "VALVE" and d["room"])
    assert valve["room"] == "room 1" and "mode_capabilities" not in valve
    roomless = next(d for d in out if d["state"].get("liftPct") == 5)
    assert roomless["room"] is None


async def test_an_entry_that_is_not_loaded_gives_its_settings_only(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), options={"read_only": True})
    entry.add_to_hass(hass)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["options"] == {"read_only": True} and "hub" not in out
    assert out["entry"]["data"]["hub_token"] == "**REDACTED**" and HUB_IP not in json.dumps(out)
    assert hub_diagnostics(SimpleNamespace(runtime_data=None, data={}, options={})) == {"data": {}, "options": {}}


def test_an_expiry_is_a_time_never_the_token():
    assert expiry(None) is None and expiry("") is None
    assert expiry(jwt({"hub": 1})) == "no expiry claim"
    assert expiry(jwt({"exp": 1_800_000_000})).startswith("2027-")


def test_the_family_helper_handles_a_hub_without_rooms():
    hub = SimpleNamespace(devices={"d1": {"name": "N", "type": "VALVE", "state": {}, "capabilities": ["VALVE"]}},
                          rooms={}, scenes={}, rules={}, api=None, capabilities=lambda d: ["VALVE"])
    assert ROOMS and new_family_devices(hub, Anonymizer(hub))[0]["room"] is None


async def test_a_meter_s_learning_settings_are_summed_up_never_its_appliances(hass):
    options = {"read_only": False, "meters": {"dev-3em": {
        "learning_role": "group", "appliance_areas": ["area_1"], "described": [{"name": f"{SECRET_NAME} sauna"}]}}}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), options=options)
    entry.add_to_hass(hass)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["options"] == {"read_only": False, "meters": [{"learning_role": "group", "appliance_areas": 1}]}
    assert SECRET_NAME not in json.dumps(out) and "dev-3em" not in json.dumps(out)
