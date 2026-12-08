"""The controllable families beyond the plain platforms: curtains with the reverse option, air conditioners,
writable values, alerts as events, the hub's rules and scenes. The hub is mocked at the HTTP level."""
import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, entry_data

DOMAIN = "cozify"

AIRCON = {"name": "Heat pump", "type": "AIRCON", "room": ["room-1"],
          "capabilities": {"type": "SET", "values": ["AIRCON", "ON_OFF"]},
          "mode_capabilities": [
              {"modes": ["auto", "cool", "dry"], "fan": ["auto", "min", "max"], "hswing": False,
               "tempMin": 18, "tempMax": 28},
              {"modes": ["heat", "lowheat"], "fan": ["auto", "norm"], "hswing": True, "tempMin": 10, "tempMax": 30}],
          "state": {"type": "STATE_AIRCON", "isOn": True, "mode": "heat", "fan": "norm", "targetTemp": 22,
                    "hswing": True, "temperature": 19.5}}
PLAIN_AIRCON = {"name": "Split", "type": "AIRCON", "capabilities": {"type": "SET", "values": ["AIRCON"]},
                "state": {"type": "STATE_AIRCON", "isOn": False, "mode": "cool"}}
CURTAIN = {"name": "Curtain", "type": "SHUTTER", "capabilities": {"type": "SET", "values": ["SHUTTER", "LIFT", "TILT"]},
           "state": {"type": "STATE_SHUTTER", "liftPct": 20, "tiltPct": 50, "motorStatus": 1}}
PERCENT_VALVE = {"name": "Radiator valve", "type": "VALVE", "capabilities": {"type": "SET", "values": ["VALVE"]},
                 "state": {"type": "STATE_VALVE", "openPct": 40}}
SPEAKER = {"name": "Speaker", "type": "SPEAKER",
           "capabilities": {"type": "SET", "values": ["PLAY_VOLUME", "REC_VOLUME", "PLAY_MUTE", "REC_MUTE"]},
           "state": {"type": "STATE_SPEAKER", "playVolume": 30, "recVolume": 60, "playMute": False, "recMute": True,
                     "reachable": True}}
SETPOINTS = {"name": "Boiler", "type": "BOILER",
             "capabilities": {"type": "SET", "values": ["SETPOINT_TEMPERATURE", "RW_VALUE", "SIGNAL"]},
             "state": {"type": "STATE_SETPOINT_TEMPERATURE", "setpointTemp": 55.5, "rwValue": 1.25, "isOn": True}}
BELL = {"name": "Doorbell", "type": "DOORBELL", "capabilities": {"values": ["GENERATE_ALERT"]},
        "state": {"type": "STATE_ALERT", "alert": False, "alertAt": 100, "lastSeen": 1000, "reachable": True}}
BUTTON = {"name": "Panic button", "type": "ALARM_BUTTON", "capabilities": {"values": ["GENERATE_ALERT"]},
          "state": {"type": "STATE_ALERT", "alert": False, "reachable": True}}
SMOKE = {"name": "Smoke", "type": "SMOKE_SENSOR", "capabilities": {"values": ["GENERATE_ALERT", "SMOKE"]},
         "state": {"type": "STATE_ALERT", "alert": False, "reachable": True}}
DIMMER = {"name": "Dimmer", "type": "LIGHT", "capabilities": {"type": "SET", "values": ["ON_OFF", "BRIGHTNESS", "TRANSITION"]},
          "state": {"type": "STATE_LIGHT", "isOn": True, "brightness": 0.5}}
RULE = {"id": "rule-1", "is_on": True, "config": {"name": "Night light", "configType": "NIGHT_LIGHT",
                                                    "inputs": ["a"], "outputs": ["b"]}}
SCENE = {"id": "scene-1", "name": "Evening", "isOn": False, "category": "LIGHTING"}


def state_cmd(device_id, **state):
    return [{"id": device_id, "type": "CMD_DEVICE", "state": state}]


async def setup(hass, hub_http, devices=None, rules=None, scenes=None, **options):
    hub_http.answers["devices"] = {**DEVICES, **(devices or {})}
    if rules is not None:
        hub_http.answers["rules"] = rules
    if scenes is not None:
        hub_http.answers["scenes"] = scenes
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), options=options)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def ids_of(hass, entry):
    return {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


async def poll(hass):
    """Poll the hub now."""
    await hass.config_entries.async_entries(DOMAIN)[0].runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


async def call(hass, domain, service, entity_id, **data):
    await hass.services.async_call(domain, service, {"entity_id": entity_id, **data}, blocking=True)


# ── covers ──

async def test_a_curtain_shows_the_position_the_other_way_round_by_default(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-curtain": CURTAIN})
    ids = ids_of(hass, entry)
    st = hass.states.get(ids["hub_dev-curtain"])
    assert st.state == "opening"  # motorStatus 1: the motor runs up
    assert (st.attributes["current_position"], st.attributes["current_tilt_position"]) == (80, 50)
    await call(hass, "cover", "open_cover_tilt", ids["hub_dev-curtain"])
    await call(hass, "cover", "close_cover_tilt", ids["hub_dev-curtain"])
    await call(hass, "cover", "open_cover", ids["hub_dev-curtain"])
    assert hub_http.commands() == [
        state_cmd("dev-curtain", type="STATE_SHUTTER", tiltPct=100),
        state_cmd("dev-curtain", type="STATE_SHUTTER", tiltPct=0),
        state_cmd("dev-curtain", type="STATE_SHUTTER", liftPct=0),
    ]


async def test_the_option_reverses_the_curtain_position(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-curtain": CURTAIN}, invert_covers=True)
    ids = ids_of(hass, entry)
    assert hass.states.get(ids["hub_dev-curtain"]).attributes["current_position"] == 20  # as the lift is
    await call(hass, "cover", "set_cover_position", ids["hub_dev-curtain"], position=70)
    await call(hass, "cover", "open_cover", ids["hub_dev-curtain"])
    await call(hass, "cover", "close_cover", ids["hub_dev-curtain"])
    assert hub_http.commands() == [
        state_cmd("dev-curtain", type="STATE_SHUTTER", liftPct=70),
        state_cmd("dev-curtain", type="STATE_SHUTTER", liftPct=100),
        state_cmd("dev-curtain", type="STATE_SHUTTER", liftPct=0),
    ]


async def test_a_curtain_that_stops_or_closes_and_one_without_a_position(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-curtain": CURTAIN})
    ids = ids_of(hass, entry)
    for status, expected in ((0, "open"), (-1, "closing")):
        hub_http.answers["devices"] = {**hub_http.answers["devices"], "dev-curtain": {
            **CURTAIN, "state": {**CURTAIN["state"], "motorStatus": status}}}
        await poll(hass)
        assert hass.states.get(ids["hub_dev-curtain"]).state == expected
    awning = hass.states.get(ids["hub_dev-awning"])
    assert awning.attributes["assumed_state"] is True and "assumed_state" not in hass.states.get(
        ids["hub_dev-curtain"]).attributes
    hub_http.answers["devices"] = {**hub_http.answers["devices"], "dev-curtain": {
        **CURTAIN, "state": {"type": "STATE_SHUTTER", "liftPct": "x"}}}
    await poll(hass)
    assert hass.states.get(ids["hub_dev-curtain"]).attributes.get("current_position") is None


# ── valves ──

async def test_a_valve_that_reports_percent_is_commanded_in_percent(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-rad": PERCENT_VALVE})
    ids = ids_of(hass, entry)
    assert hass.states.get(ids["hub_dev-rad"]).attributes["current_position"] == 40
    await call(hass, "valve", "set_valve_position", ids["hub_dev-rad"], position=65)
    assert hub_http.commands() == [state_cmd("dev-rad", type="STATE_VALVE", openPct=65.0)]


# ── lights ──

async def test_a_light_with_transition_takes_the_time_along(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-dimmer": DIMMER})
    ids = ids_of(hass, entry)
    st = hass.states.get(ids["hub_dev-dimmer"])
    assert st.attributes["supported_features"] & 32  # LightEntityFeature.TRANSITION
    await call(hass, "light", "turn_on", ids["hub_dev-dimmer"], transition=2)
    await call(hass, "light", "turn_on", ids["hub_dev-dimmer"], transition=1.5, brightness=255)
    await call(hass, "light", "turn_off", ids["hub_dev-dimmer"], transition=3)
    await call(hass, "light", "turn_off", ids["hub_dev-dimmer"])
    assert hub_http.commands() == [
        state_cmd("dev-dimmer", type="STATE_LIGHT", isOn=True, transitionMsec=2000),
        state_cmd("dev-dimmer", type="STATE_LIGHT", brightness=1.0, transitionMsec=1500),
        state_cmd("dev-dimmer", type="STATE_LIGHT", isOn=False, transitionMsec=3000),
        [{"id": "dev-dimmer", "type": "CMD_DEVICE_OFF"}],
    ]
    assert not hass.states.get(ids["hub_dev-light"]).attributes["supported_features"] & 32


async def test_the_colour_commands_take_the_transition_too(hass, hub_http):
    entry = await setup(hass, hub_http)
    ids = ids_of(hass, entry)
    api = entry.runtime_data.api
    await api.set_color_hs("dev-hs", 1.0, 0.5, transition_ms=500)
    await api.set_color_temperature("dev-ct", 3000, 0.5, transition_ms=500)
    assert hub_http.commands() == [
        state_cmd("dev-hs", type="STATE_LIGHT", colorMode="hs", hue=1.0, saturation=0.5, transitionMsec=500),
        state_cmd("dev-ct", type="STATE_LIGHT", colorMode="ct", temperature=3000, brightness=0.5,
                  transitionMsec=500),
    ]
    assert ids


# ── air conditioners ──

async def test_an_air_conditioner_offers_what_its_profiles_support(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-ac": AIRCON, "dev-split": PLAIN_AIRCON})
    ids = ids_of(hass, entry)
    st = hass.states.get(ids["hub_dev-ac"])
    assert st.state == "heat"
    assert st.attributes["hvac_modes"] == ["off", "auto", "cool", "dry", "heat"]
    assert st.attributes["preset_modes"] == ["none", "low_heat"] and st.attributes["preset_mode"] == "none"
    assert (st.attributes["fan_modes"], st.attributes["fan_mode"]) == (["auto", "norm"], "norm")  # the heat profile
    assert (st.attributes["swing_modes"], st.attributes["swing_mode"]) == (["off", "horizontal"], "horizontal")
    assert (st.attributes["min_temp"], st.attributes["max_temp"]) == (10, 30)
    assert (st.attributes["current_temperature"], st.attributes["temperature"]) == (19.5, 22)
    plain = hass.states.get(ids["hub_dev-split"])  # no profiles: the documented defaults
    assert plain.state == "off" and plain.attributes["hvac_modes"] == ["off", "auto", "cool", "dry", "heat"]
    assert plain.attributes["fan_modes"] == ["auto", "min", "norm", "max"] and "swing_modes" not in plain.attributes
    assert "preset_modes" not in plain.attributes and (plain.attributes["min_temp"], plain.attributes["max_temp"]) == (16, 30)


async def test_an_air_conditioner_commands_carry_the_whole_state(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-ac": AIRCON})
    ac = ids_of(hass, entry)["hub_dev-ac"]
    ai = "STATE_AIRCON"
    await call(hass, "climate", "set_hvac_mode", ac, hvac_mode="cool")
    await call(hass, "climate", "set_hvac_mode", ac, hvac_mode="off")
    await call(hass, "climate", "set_preset_mode", ac, preset_mode="low_heat")
    await call(hass, "climate", "set_preset_mode", ac, preset_mode="none")
    await call(hass, "climate", "set_fan_mode", ac, fan_mode="auto")
    await call(hass, "climate", "set_swing_mode", ac, swing_mode="off")
    await call(hass, "climate", "turn_off", ac)
    await call(hass, "climate", "turn_on", ac)
    await call(hass, "climate", "set_temperature", ac, temperature=24)
    await call(hass, "climate", "set_temperature", ac, temperature=21, hvac_mode="heat")
    entity = next(e for e in hass.data["climate"].entities if e.entity_id == ac)
    await entity.async_set_temperature(hvac_mode="dry")  # a mode alone is set with set_hvac_mode; this is the call's shape
    full = {"isOn": True, "mode": "heat", "fan": "norm", "targetTemp": 22, "hswing": True}
    assert hub_http.commands() == [
        state_cmd("dev-ac", type=ai, **{**full, "mode": "cool"}),
        state_cmd("dev-ac", type=ai, **{**full, "isOn": False}),
        state_cmd("dev-ac", type=ai, **{**full, "mode": "lowheat"}),
        state_cmd("dev-ac", type=ai, **{**full, "mode": "heat"}),
        state_cmd("dev-ac", type=ai, **{**full, "fan": "auto"}),
        state_cmd("dev-ac", type=ai, **{**full, "hswing": False}),
        state_cmd("dev-ac", type=ai, **{**full, "isOn": False}),
        state_cmd("dev-ac", type=ai, **full),
        state_cmd("dev-ac", type=ai, **{**full, "targetTemp": 24.0}),
        state_cmd("dev-ac", type=ai, **{**full, "targetTemp": 21.0}),  # heat: one command with the mode and the target
        state_cmd("dev-ac", type=ai, **{**full, "mode": "dry"}),
    ]


async def test_an_air_conditioner_mode_the_model_lacks_is_not_sent(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-ac": {**AIRCON, "mode_capabilities": [{"modes": ["cool"]}]}})
    ac = ids_of(hass, entry)["hub_dev-ac"]
    assert hass.states.get(ac).attributes["hvac_modes"] == ["off", "cool"]
    # the service only takes the modes on offer, so the entity is called directly for one the model lacks
    entity = next(e for e in hass.data["climate"].entities if e.entity_id == ac)
    await entity.async_set_hvac_mode("heat")
    await entity.async_set_temperature()
    assert hub_http.commands() == []


async def test_an_air_conditioner_without_a_known_mode_has_no_hvac_mode(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-ac": {**AIRCON, "state": {"type": "STATE_AIRCON", "isOn": True}}})
    assert hass.states.get(ids_of(hass, entry)["hub_dev-ac"]).state == "unknown"


# ── writable values ──

async def test_writable_values_are_numbers_and_switches(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-speaker": SPEAKER, "dev-boiler": SETPOINTS})
    ids = ids_of(hass, entry)
    assert hass.states.get(ids["hub_dev-speaker_set_playVolume"]).state == "30.0"
    assert hass.states.get(ids["hub_dev-speaker_set_recMute"]).state == "on"
    assert hass.states.get(ids["hub_dev-speaker_set_playMute"]).state == "off"
    boiler = hass.states.get(ids["hub_dev-boiler_set_setpointTemp"])
    assert (boiler.state, boiler.attributes["unit_of_measurement"], boiler.attributes["step"]) == ("55.5", "°C", 0.5)
    assert hass.states.get(ids["hub_dev-boiler_set_rwValue"]).attributes["mode"] == "box"
    assert hass.states.get(ids["hub_dev-boiler_set_isOn"]).state == "on"  # a signal output
    await call(hass, "number", "set_value", ids["hub_dev-speaker_set_playVolume"], value=45)
    await call(hass, "number", "set_value", ids["hub_dev-boiler_set_setpointTemp"], value=25.5)
    await call(hass, "number", "set_value", ids["hub_dev-boiler_set_rwValue"], value=2.5)
    await call(hass, "switch", "turn_on", ids["hub_dev-speaker_set_playMute"])
    await call(hass, "switch", "turn_off", ids["hub_dev-speaker_set_recMute"])
    await call(hass, "switch", "turn_off", ids["hub_dev-boiler_set_isOn"])
    assert hub_http.commands() == [
        state_cmd("dev-speaker", type="STATE_SPEAKER", playVolume=45),
        state_cmd("dev-boiler", type="STATE_SETPOINT_TEMPERATURE", setpointTemp=25.5),
        state_cmd("dev-boiler", type="STATE_SETPOINT_TEMPERATURE", rwValue=2.5),
        state_cmd("dev-speaker", type="STATE_SPEAKER", playMute=True),
        state_cmd("dev-speaker", type="STATE_SPEAKER", recMute=False),
        state_cmd("dev-boiler", type="STATE_SETPOINT_TEMPERATURE", isOn=False),
    ]


async def test_a_value_that_is_not_a_number_is_unknown(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-boiler": {**SETPOINTS, "state": {
        "type": "STATE_SETPOINT_TEMPERATURE", "setpointTemp": "warm"}}})
    ids = ids_of(hass, entry)
    assert hass.states.get(ids["hub_dev-boiler_set_setpointTemp"]).state == "unknown"
    assert hass.states.get(ids["hub_dev-boiler_set_rwValue"]).state == "unknown"
    assert hass.states.get(ids["hub_dev-boiler_set_isOn"]).state == "unknown"


async def test_the_fireplace_function_is_a_preset_of_the_fan_not_a_switch(hass, hub_http):
    entry = await setup(hass, hub_http)
    assert "hub_dev-vu_set_fn_fireplace" not in ids_of(hass, entry)


# ── events ──

async def test_a_doorbell_rings_and_a_button_is_pressed(hass, hub_http):
    hub_http.deltas = True
    entry = await setup(hass, hub_http, {"dev-bell": BELL, "dev-button": BUTTON, "dev-smoke": SMOKE})
    ids = ids_of(hass, entry)
    assert "hub_dev-smoke_alert_event" not in ids  # a smoke detector is a binary sensor
    bell, button = ids["hub_dev-bell_alert_event"], ids["hub_dev-button_alert_event"]
    assert hass.states.get(bell).attributes["event_types"] == ["ring"]
    assert hass.states.get(bell).attributes["device_class"] == "doorbell"
    assert hass.states.get(button).attributes["event_types"] == ["pressed"]
    assert hass.states.get(bell).state == "unknown"
    hub_http.push("DEVICE_DELTA", "devices", "dev-bell", {"state": {"alert": True, "alertAt": 5000}})
    hub_http.push("DEVICE_DELTA", "devices", "dev-button", {"state": {"alert": True, "alertAt": 6000}})
    await poll(hass)
    assert hass.states.get(bell).attributes["event_type"] == "ring"
    assert hass.states.get(bell).attributes["timestamp"] == 5000
    assert hass.states.get(button).attributes["event_type"] == "pressed"


# ── rules and scenes ──

async def test_a_rule_is_a_switch_on_the_hub_device(hass, hub_http):
    entry = await setup(hass, hub_http, rules={"rule-1": RULE})
    ids = ids_of(hass, entry)
    uid = f"hub_{HUB_ID}_rule_rule-1"
    st = hass.states.get(ids[uid])
    assert (st.state, st.attributes["friendly_name"]) == ("on", "Cozify Hub Rule: Night light") or st.state == "on"
    assert st.attributes["rule_id"] == "rule-1" and st.attributes["rule_type"] == "NIGHT_LIGHT"
    assert (st.attributes["inputs"], st.attributes["outputs"]) == (["a"], ["b"])
    await call(hass, "switch", "turn_off", ids[uid])
    assert hass.states.get(ids[uid]).state == "off"
    await call(hass, "switch", "turn_on", ids[uid])
    assert hub_http.commands("rules/command") == [[{"id": "rule-1", "type": "RULE_OFF_COMMAND"}],
                                                  [{"id": "rule-1", "type": "RULE_ON_COMMAND"}]]
    entity = er.async_get(hass).async_get(ids[uid])
    assert entity.device_id and entity.entity_category is None


async def test_a_rule_follows_its_rename_and_goes_when_the_hub_drops_it(hass, hub_http):
    hub_http.deltas = True
    entry = await setup(hass, hub_http, rules={"rule-1": RULE})
    ids = ids_of(hass, entry)
    uid = f"hub_{HUB_ID}_rule_rule-1"
    assert hass.states.get(ids[uid]).attributes["friendly_name"].endswith("Rule: Night light")
    hub_http.push("RULE_DELTA", "rules", "rule-1", {**RULE, "config": {**RULE["config"], "name": "Late light"}})
    await poll(hass)
    assert hass.states.get(ids[uid]).attributes["friendly_name"].endswith("Rule: Late light")
    hub_http.push("RULE_DELTA", "rules", "rule-2", {**RULE, "id": "rule-2", "config": {"name": "Second"}})
    await poll(hass)
    assert f"hub_{HUB_ID}_rule_rule-2" in ids_of(hass, entry)
    hub_http.push("RULE_DELTA", "rules", "rule-1", None)
    await poll(hass)
    assert uid not in ids_of(hass, entry) and f"hub_{HUB_ID}_rule_rule-2" in ids_of(hass, entry)


async def test_a_scene_follows_the_hub(hass, hub_http):
    hub_http.deltas = True
    entry = await setup(hass, hub_http, scenes={"scene-1": SCENE})
    ids = ids_of(hass, entry)
    st = hass.states.get(ids["hub_scene_scene-1"])
    assert st.attributes["friendly_name"].endswith("Evening")
    assert (st.attributes["scene_id"], st.attributes["is_on"], st.attributes["category"]) == (
        "scene-1", False, "LIGHTING")
    hub_http.push("SCENE_DELTA", "scenes", "scene-1", {**SCENE, "name": "Dinner", "isOn": True})
    hub_http.push("SCENE_DELTA", "scenes", "scene-2", {**SCENE, "id": "scene-2", "name": "Night"})
    await poll(hass)
    assert hass.states.get(ids["hub_scene_scene-1"]).attributes["friendly_name"].endswith("Dinner")
    assert hass.states.get(ids["hub_scene_scene-1"]).attributes["is_on"] is True
    assert "hub_scene_scene-2" in ids_of(hass, entry)
    hub_http.push("SCENE_DELTA", "scenes", "scene-1", None)
    await poll(hass)
    assert "hub_scene_scene-1" not in ids_of(hass, entry)
    assert hass.states.get(ids["hub_scene_scene-1"]) is None


async def test_a_scene_the_hub_has_dropped_is_unavailable_until_it_is_removed(hass, hub_http):
    entry = await setup(hass, hub_http, scenes={"scene-1": SCENE})
    scene_id = ids_of(hass, entry)["hub_scene_scene-1"]
    entity = next(e for e in hass.data["scene"].entities if e.entity_id == scene_id)
    entry.runtime_data.data["scenes"].pop("scene-1")
    assert entity.available is False and entity.name == "Evening"


# ── devices that appear later, on every platform ──

async def test_every_platform_follows_the_devices_that_appear_later(hass, hub_http):
    hub_http.deltas = True
    entry = await setup(hass, hub_http)
    before = set(ids_of(hass, entry))
    for key, device in {"dev-ac": AIRCON, "dev-curtain": CURTAIN, "dev-rad": PERCENT_VALVE, "dev-speaker": SPEAKER,
                        "dev-bell": BELL, "dev-dimmer": DIMMER}.items():
        hub_http.push("DEVICE_DELTA", "devices", key, device)
    await poll(hass)
    added = {uid: eid.split(".")[0] for uid, eid in ids_of(hass, entry).items() if uid not in before}
    assert {added[u] for u in ("hub_dev-ac", "hub_dev-curtain", "hub_dev-rad", "hub_dev-dimmer",
                               "hub_dev-speaker_set_playVolume", "hub_dev-speaker_set_playMute",
                               "hub_dev-bell_alert_event")} == {"climate", "cover", "valve", "light", "number",
                                                                 "switch", "event"}


# ── errors ──

@pytest.mark.parametrize(("status", "key"), [(401, "hub_key_refused"), (500, "hub_error")])
async def test_a_refused_command_is_a_translated_error(hass, hub_http, status, key):
    entry = await setup(hass, hub_http, {"dev-speaker": SPEAKER})
    hub_http.status["devices/command"] = status
    with pytest.raises(HomeAssistantError) as raised:
        await call(hass, "number", "set_value", ids_of(hass, entry)["hub_dev-speaker_set_playVolume"], value=10)
    assert (raised.value.translation_domain, raised.value.translation_key) == (DOMAIN, key)
    assert raised.value.translation_placeholders["error"]


async def test_a_change_of_what_only_the_raw_state_holds_reaches_the_entities(hass, hub_http):
    """The normalised view has no volume; the number reads the raw state, so a poll that changes only that
    must still update it."""
    entry = await setup(hass, hub_http, {"dev-speaker": SPEAKER})
    volume = ids_of(hass, entry)["hub_dev-speaker_set_playVolume"]
    assert hass.states.get(volume).state == "30.0"
    hub_http.answers["devices"] = {**hub_http.answers["devices"], "dev-speaker": {
        **SPEAKER, "state": {**SPEAKER["state"], "playVolume": 55}}}
    await poll(hass)
    assert hass.states.get(volume).state == "55.0"
    revision = entry.runtime_data.data["revision"]
    await poll(hass)  # nothing changed: nothing counted
    assert entry.runtime_data.data["revision"] == revision
