"""What each platform shows, and the exact command it sends to the hub, in the hub firmware's terms.

The hub is mocked at the HTTP level, so the integration's own API client builds every request:
PUT /cc/1.14/devices/command with [{"id": ..., "type": "CMD_DEVICE", "state": {"type": "STATE_X", ...}}].
"""
import math

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er

from ..common import MockConfigEntry
from .conftest import HUB_ID, HUB_URL, entry_data

DOMAIN = "cozify"


@pytest.fixture
async def ids(hass, hub_http):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


async def call(hass, domain, service, entity_id, **data):
    await hass.services.async_call(domain, service, {"entity_id": entity_id, **data}, blocking=True)


async def refresh(hass):
    """Poll the hub now."""
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.async_refresh()
    await hass.async_block_till_done()


def state_cmd(device_id, **state):
    return [{"id": device_id, "type": "CMD_DEVICE", "state": state}]


async def test_requests_go_to_the_local_api_with_the_raw_key(hass, hub_http, ids):
    _, url, _, headers = hub_http.calls("get", "hub/poll")[0]
    assert (url.path, dict(url.query)) == (f"/cc/1.14/hub/poll", {"ts": "0", "cozify_uuid": "home-assistant"})
    assert headers["Authorization"] == "hub-key"  # the hub key as such, no "Bearer"
    assert "X-Hub-Key" not in headers


async def test_thermostat(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-thermostat"])
    assert st.state == "heat"
    assert (st.attributes["current_temperature"], st.attributes["temperature"]) == (20.5, 22.0)
    assert (st.attributes["min_temp"], st.attributes["max_temp"]) == (10, 35)
    assert st.attributes["hvac_action"] == "heating"
    assert st.attributes["hvac_modes"] == ["off", "heat"]
    await call(hass, "climate", "set_temperature", ids["hub_dev-thermostat"], temperature=21.5)
    await call(hass, "climate", "set_hvac_mode", ids["hub_dev-thermostat"], hvac_mode="off")
    await call(hass, "climate", "set_hvac_mode", ids["hub_dev-thermostat"], hvac_mode="heat")
    assert hub_http.commands() == [
        state_cmd("dev-thermostat", type="STATE_THERMOSTAT", targetTemp=21.5),
        [{"id": "dev-thermostat", "type": "CMD_DEVICE_OFF"}],
        [{"id": "dev-thermostat", "type": "CMD_DEVICE_ON"}],
    ]
    assert hass.states.get(ids["hub_dev-thermostat_heating_demand"]).state == "40.0"  # 0.4 of full demand


async def test_thermostat_without_on_off_has_only_heat(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-radiator"])
    assert st.state == "heat" and st.attributes["hvac_modes"] == ["heat"]
    assert (st.attributes["min_temp"], st.attributes["max_temp"]) == (5, 30)  # no limits on the device
    assert st.attributes.get("hvac_action") is None  # no heating demand reported
    await call(hass, "climate", "set_hvac_mode", ids["hub_dev-radiator"], hvac_mode="heat")
    assert hub_http.commands() == []  # nothing to switch


async def test_thermostat_that_is_off(hass, hub_http, ids):
    hub_http.answers["devices"] = {**hub_http.answers["devices"], "dev-thermostat": {
        **hub_http.answers["devices"]["dev-thermostat"],
        "state": {"type": "STATE_THERMOSTAT", "temperature": 20.5, "targetTemp": 22.0, "heatingDemand": 0,
                  "isOn": False}}}
    await refresh(hass)
    st = hass.states.get(ids["hub_dev-thermostat"])
    assert (st.state, st.attributes["hvac_action"]) == ("off", "off")


async def test_shutter_position_is_the_inverse_of_lift(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-shutter"])
    assert st.state == "open"
    assert st.attributes["current_position"] == 75  # liftPct 25 = a quarter closed
    assert st.attributes["current_tilt_position"] == 10
    await call(hass, "cover", "set_cover_position", ids["hub_dev-shutter"], position=40)
    await call(hass, "cover", "open_cover", ids["hub_dev-shutter"])
    await call(hass, "cover", "close_cover", ids["hub_dev-shutter"])
    await call(hass, "cover", "set_cover_tilt_position", ids["hub_dev-shutter"], tilt_position=30)
    assert hub_http.commands() == [
        state_cmd("dev-shutter", type="STATE_SHUTTER", liftPct=60),
        state_cmd("dev-shutter", type="STATE_SHUTTER", liftPct=0),
        state_cmd("dev-shutter", type="STATE_SHUTTER", liftPct=100),
        state_cmd("dev-shutter", type="STATE_SHUTTER", tiltPct=30),
    ]


async def test_shutter_without_position_opens_and_closes(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-awning"])
    assert st.state == "open" and "current_position" not in st.attributes
    await call(hass, "cover", "close_cover", ids["hub_dev-awning"])
    await call(hass, "cover", "open_cover", ids["hub_dev-awning"])
    assert hub_http.commands() == [
        state_cmd("dev-awning", type="STATE_SHUTTER", isOn=False),
        state_cmd("dev-awning", type="STATE_SHUTTER", isOn=True),
    ]


async def test_ventilation_modes_speeds_and_fireplace(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-vu"])
    assert st.state == "on"
    assert st.attributes["preset_mode"] == "home"
    assert st.attributes["preset_modes"] == ["traveling", "away", "home", "boost", "fireplace", "auto"]
    assert st.attributes["percentage"] == 60  # NORMAL = 3rd of 5 speeds
    await call(hass, "fan", "set_preset_mode", ids["hub_dev-vu"], preset_mode="boost")
    await call(hass, "fan", "set_preset_mode", ids["hub_dev-vu"], preset_mode="fireplace")
    await call(hass, "fan", "set_preset_mode", ids["hub_dev-vu"], preset_mode="auto")
    await call(hass, "fan", "set_percentage", ids["hub_dev-vu"], percentage=100)
    await call(hass, "fan", "set_percentage", ids["hub_dev-vu"], percentage=20)
    await call(hass, "fan", "turn_on", ids["hub_dev-vu"])
    await call(hass, "fan", "turn_on", ids["hub_dev-vu"], preset_mode="away")
    await call(hass, "fan", "turn_on", ids["hub_dev-vu"], percentage=40)
    vu = "STATE_VENTILATION"
    assert hub_http.commands() == [
        state_cmd("dev-vu", type=vu, mode=4),
        state_cmd("dev-vu", type=vu, fn_fireplace=True),
        state_cmd("dev-vu", type=vu, fanMode=6),
        state_cmd("dev-vu", type=vu, fanMode=5),
        state_cmd("dev-vu", type=vu, fanMode=1),
        state_cmd("dev-vu", type=vu, mode=3),
        state_cmd("dev-vu", type=vu, mode=2),
        state_cmd("dev-vu", type=vu, fanMode=2),
    ]


async def test_ventilation_with_the_fireplace_on(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-fireplace"])
    assert st.attributes["preset_mode"] == "fireplace"
    assert st.attributes["preset_modes"] == ["traveling", "away", "home", "boost", "fireplace"]
    assert st.attributes.get("percentage") is None  # no FAN_MODE, no speeds
    await call(hass, "fan", "set_preset_mode", ids["hub_dev-fireplace"], preset_mode="home")
    # a mode ends the fireplace function in the same command
    assert hub_http.commands() == [
        state_cmd("dev-fireplace", type="STATE_VENTILATION", mode=3, fn_fireplace=False)]


async def test_fan_with_speeds_only(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-fan"])
    assert st.state == "on"
    assert (st.attributes["preset_mode"], st.attributes["percentage"]) == ("auto", None)
    assert st.attributes["preset_modes"] == ["auto"]
    await call(hass, "fan", "turn_off", ids["hub_dev-fan"])
    await call(hass, "fan", "turn_on", ids["hub_dev-fan"])
    await call(hass, "fan", "set_percentage", ids["hub_dev-fan"], percentage=0)
    vu = "STATE_VENTILATION"
    assert hub_http.commands() == [
        state_cmd("dev-fan", type=vu, fanMode=0),
        state_cmd("dev-fan", type=vu, fanMode=3),
        state_cmd("dev-fan", type=vu, fanMode=0),
    ]


async def test_fan_speed_off_reads_as_off(hass, hub_http, ids):
    devices = dict(hub_http.answers["devices"])
    devices["dev-fan"] = {**devices["dev-fan"], "state": {"type": "STATE_VENTILATION", "fanMode": 0}}
    hub_http.answers["devices"] = devices
    await refresh(hass)
    st = hass.states.get(ids["hub_dev-fan"])
    assert (st.state, st.attributes["percentage"], st.attributes["preset_mode"]) == ("off", 0, None)


async def test_valve_position_is_a_fraction_at_the_hub(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-valve"])
    assert st.attributes["current_position"] == 75
    await call(hass, "valve", "set_valve_position", ids["hub_dev-valve"], position=30)
    await call(hass, "valve", "open_valve", ids["hub_dev-valve"])
    await call(hass, "valve", "close_valve", ids["hub_dev-valve"])
    assert hub_http.commands() == [
        state_cmd("dev-valve", type="STATE_VALVE", openPct=0.3),
        state_cmd("dev-valve", type="STATE_VALVE", openPct=1.0),
        state_cmd("dev-valve", type="STATE_VALVE", openPct=0.0),
    ]


async def test_colour_temperature_light(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-ct"])
    assert st.attributes["color_mode"] == "color_temp"
    assert st.attributes["color_temp_kelvin"] == 2700
    assert (st.attributes["min_color_temp_kelvin"], st.attributes["max_color_temp_kelvin"]) == (2200, 4000)
    assert "dev-ct_temperature" not in ids  # the light's Kelvin is not a room temperature
    await call(hass, "light", "turn_on", ids["hub_dev-ct"], color_temp_kelvin=3000)
    await call(hass, "light", "turn_on", ids["hub_dev-ct"], color_temp_kelvin=3000, brightness=51)
    assert hub_http.commands() == [
        state_cmd("dev-ct", type="STATE_LIGHT", colorMode="ct", temperature=3000),
        state_cmd("dev-ct", type="STATE_LIGHT", colorMode="ct", temperature=3000, brightness=0.2),
    ]


async def test_colour_light_hue_is_in_radians_at_the_hub(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-hs"])
    assert st.attributes["color_mode"] == "hs"
    assert st.attributes["hs_color"] == (180.0, 50.0)
    assert st.attributes["brightness"] == 51
    await call(hass, "light", "turn_on", ids["hub_dev-hs"], hs_color=(90, 100))
    await call(hass, "light", "turn_on", ids["hub_dev-hs"], hs_color=(90, 100), brightness=255)
    first, second = hub_http.commands()
    assert first[0]["state"] == {"type": "STATE_LIGHT", "colorMode": "hs", "hue": pytest.approx(math.pi / 2),
                                 "saturation": 1.0}
    assert second[0]["state"]["brightness"] == 1.0


async def test_on_off_light_and_dimmer(hass, hub_http, ids):
    st = hass.states.get(ids["hub_dev-onoff"])
    assert (st.state, st.attributes["supported_color_modes"]) == ("off", ["onoff"])
    assert hass.states.get(ids["hub_dev-light"]).attributes["brightness"] == 127
    await call(hass, "light", "turn_on", ids["hub_dev-onoff"])
    await call(hass, "light", "turn_off", ids["hub_dev-onoff"])
    await call(hass, "light", "turn_on", ids["hub_dev-light"], brightness=255)
    assert hub_http.commands() == [
        [{"id": "dev-onoff", "type": "CMD_DEVICE_ON"}],
        [{"id": "dev-onoff", "type": "CMD_DEVICE_OFF"}],
        state_cmd("dev-light", type="STATE_LIGHT", brightness=1.0),
    ]


async def test_switch(hass, hub_http, ids):
    assert hass.states.get(ids["hub_dev-plug"]).state == "off"
    await call(hass, "switch", "turn_on", ids["hub_dev-plug"])
    await call(hass, "switch", "turn_off", ids["hub_dev-plug"])
    assert hub_http.commands() == [
        [{"id": "dev-plug", "type": "CMD_DEVICE_ON"}],
        [{"id": "dev-plug", "type": "CMD_DEVICE_OFF"}],
    ]
    # devices with a platform of their own are not switches as well
    switches = {k for k, v in ids.items() if v.startswith("switch.")}
    assert switches == {"hub_dev-plug", "hub_dev-away", f"hub_{HUB_ID}_read_only"}


async def test_scene(hass, hub_http, ids):
    entity_id = ids["hub_scene_scene-1"]
    assert hass.states.get(entity_id).attributes["friendly_name"] == "Evening"
    await call(hass, "scene", "turn_on", entity_id)
    assert hub_http.commands("scenes/command") == [[{"id": "scene-1", "type": "CMD_SCENE_ON"}]]


async def test_a_command_is_read_back_from_the_hub(hass, hub_http, ids):
    polls = len(hub_http.calls("get", "hub/poll"))
    await call(hass, "switch", "turn_on", ids["hub_dev-plug"])
    await hass.async_block_till_done()
    assert len(hub_http.calls("get", "hub/poll")) == polls + 1


async def test_colour_values_not_in_use_read_as_unknown(hass, hub_http, ids):
    devices = dict(hub_http.answers["devices"])
    devices["dev-hs"] = {**devices["dev-hs"], "state": {"type": "STATE_LIGHT", "isOn": True, "colorMode": "hs",
                                                        "hue": -1, "saturation": -1}}  # -1: not in use
    devices["dev-ct"] = {**devices["dev-ct"], "state": {"type": "STATE_LIGHT", "isOn": True, "temperature": 2700}}
    hub_http.answers["devices"] = devices
    await refresh(hass)
    assert hass.states.get(ids["hub_dev-hs"]).attributes["hs_color"] is None
    assert hass.states.get(ids["hub_dev-ct"]).attributes["color_temp_kelvin"] is None  # no colorMode "ct"


def test_temperature_only_from_a_thermometer():
    """TEMPERATURE (°C) and COLOR_TEMP (K) share the state key "temperature": a light's is never a reading."""
    from custom_components.cozify.hub.coordinator import _is_thermometer

    assert _is_thermometer("STATE_MULTI_SENSOR", ["TEMPERATURE", "HUMIDITY"])
    assert _is_thermometer("STATE_THERMOSTAT", ["CONTROL_TEMPERATURE", "TEMPERATURE"])
    assert not _is_thermometer("STATE_LIGHT", ["ON_OFF", "BRIGHTNESS", "COLOR_TEMP"])
    assert not _is_thermometer("STATE_LIGHT", ["TEMPERATURE", "COLOR_TEMP"])
    assert not _is_thermometer("STATE_SOCKET", ["COLOR_TEMP"])
    assert _is_thermometer("STATE_SOCKET", ["COLOR_TEMP", "TEMPERATURE"])


async def test_the_hub_is_a_device_and_its_devices_are_connected_via_it(hass, hub_http, ids):
    """The hub's own device has hub_<hub id> as identifier, its name and firmware from GET /hub; each device on
    it points to it and is identified by hub_<its id on the hub> (collision-free beside a HAN's uuid)."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    registered = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    devices = {next(iter(d.identifiers)): d for d in registered}
    hub = devices[(DOMAIN, f"hub_{HUB_ID}")]
    assert hub.name == "Home hub" and hub.sw_version == "1.14.12.20" and hub.manufacturer == "Cozify"
    plug = devices[(DOMAIN, "hub_dev-plug")]
    assert plug.identifiers == {(DOMAIN, "hub_dev-plug")} and plug.via_device_id == hub.id
    assert hub.via_device_id is None
    assert all(d.via_device_id == hub.id for key, d in devices.items() if key != (DOMAIN, f"hub_{HUB_ID}"))
    assert "hub_dev-plug" in ids and "hub_dev-plug_active_power" in ids  # hub_<device id>[_<key>]
