"""Read-only mode: nothing is written to the hub, what controlled something is shown as a sensor, and the
controlling entities keep their ids for when the mode ends."""
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.hub.api import CozifyHubReadOnlyError
from custom_components.cozify.hub.entity import send_command
from custom_components.cozify.hub.readonly import READ_ONLY_PLATFORMS, platforms_for

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, entry_data
from .test_families import (AIRCON, BELL, CURTAIN, PERCENT_VALVE, RULE, SCENE, SETPOINTS, SPEAKER, call, ids_of, poll,
                            setup)

DOMAIN = "cozify"
EVERYTHING = {"dev-ac": AIRCON, "dev-curtain": CURTAIN, "dev-rad": PERCENT_VALVE, "dev-speaker": SPEAKER,
              "dev-boiler": SETPOINTS, "dev-bell": BELL}
CONTROLLING = {"light", "cover", "climate", "fan", "valve", "scene", "number"}


def domains(hass, entry):
    return {eid.split(".")[0] for eid in ids_of(hass, entry).values()}


async def test_a_read_only_entry_loads_only_what_reports(hass, hub_http):
    entry = await setup(hass, hub_http, EVERYTHING, rules={"rule-1": RULE}, scenes={"scene-1": SCENE},
                        read_only=True)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.loaded_platforms == READ_ONLY_PLATFORMS == platforms_for(entry)
    assert domains(hass, entry) <= {"sensor", "binary_sensor", "event", "switch"}
    assert not CONTROLLING & {eid.split(".")[0] for eid in hass.states.async_entity_ids()}
    switches = [uid for uid, eid in ids_of(hass, entry).items() if eid.startswith("switch.")]
    assert switches == [f"hub_{HUB_ID}_read_only"]  # only the toggle itself: nothing that could write to the hub
    assert hass.states.get(ids_of(hass, entry)[f"hub_{HUB_ID}_read_only"]).state == "on"
    assert "hub_dev-ac_set_isOn" not in ids_of(hass, entry) and f"hub_{HUB_ID}_rule_rule-1" not in ids_of(hass, entry)
    assert hub_http.commands() == []


async def test_what_controlled_something_is_shown_as_a_sensor(hass, hub_http):
    entry = await setup(hass, hub_http, EVERYTHING, rules={"rule-1": RULE}, read_only=True)
    ids = ids_of(hass, entry)

    def state(uid):
        return hass.states.get(ids[uid]).state

    assert (state("hub_dev-plug_power"), state("hub_dev-light_power"), state("hub_dev-away_power")) == (
        "off", "on", "unavailable")  # the plug the hub reports unreachable
    assert state("hub_dev-thermostat_target_temperature") == "22.0"
    assert state("hub_dev-radiator_target_temperature") == "21.0"
    assert state("hub_dev-ac_target_temperature") == "22"
    assert state("hub_dev-ac_aircon_mode") == "heat"
    assert state("hub_dev-curtain_cover_position") == "80"
    assert state("hub_dev-shutter_cover_position") == "75"
    assert state("hub_dev-valve_valve_opening") == "75"
    assert state("hub_dev-rad_valve_opening") == "40"
    assert state("hub_dev-vu_ventilation_mode") == "home" and state("hub_dev-vu_fan_speed") == "medium"
    assert state("hub_dev-fan_fan_speed") == "auto" and state("hub_dev-fireplace_ventilation_mode") == "home"
    assert state("hub_dev-speaker_value_playVolume") == "30"
    assert state("hub_dev-boiler_value_setpointTemp") == "55.5"
    assert state("hub_dev-speaker_state_recMute") == "on" and state("hub_dev-speaker_state_playMute") == "off"
    assert state("hub_dev-boiler_state_isOn") == "on"
    assert state("hub_dev-vu_state_fn_fireplace") == "off"  # the fan's fireplace preset is a state here
    assert state(f"hub_{HUB_ID}_rule_state_rule-1") == "on"
    rule = hass.states.get(ids[f"hub_{HUB_ID}_rule_state_rule-1"])
    assert rule.attributes["rule_type"] == "NIGHT_LIGHT" and rule.attributes["friendly_name"].endswith(
        "Rule: Night light")
    assert hass.states.get(ids["hub_dev-ac_target_temperature"]).attributes["device_class"] == "temperature"
    assert hass.states.get(ids["hub_dev-plug_power"]).attributes["device_class"] == "power"
    # the readings that do not control anything are made as before
    assert "hub_dev-plug_active_power" in ids and "hub_dev-multi_temperature" in ids


async def test_the_option_reverses_the_position_mirror_too(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-curtain": CURTAIN}, read_only=True, invert_covers=True)
    assert hass.states.get(ids_of(hass, entry)["hub_dev-curtain_cover_position"]).state == "20"


async def test_mirrors_that_the_device_does_not_report_are_unknown(hass, hub_http):
    bare = {"type": "THING", "capabilities": {"values": ["LIFT", "VALVE", "VU", "FAN_MODE", "AIRCON", "ON_OFF",
                                                         "SETPOINT_TEMPERATURE"]},
            "name": "Bare", "state": {"type": "STATE_X", "liftPct": "x", "openPct": "y", "mode": "z",
                                      "fanMode": 99, "isOn": None}}
    entry = await setup(hass, hub_http, {"dev-bare": bare, "dev-bare2": {**bare, "state": {"type": "STATE_X"}}},
                        read_only=True)
    ids = ids_of(hass, entry)
    for key in ("cover_position", "valve_opening", "ventilation_mode", "fan_speed", "aircon_mode",
                "target_temperature", "value_setpointTemp", "power"):
        assert hass.states.get(ids[f"hub_dev-bare_{key}"]).state == "unknown", key
        assert hass.states.get(ids[f"hub_dev-bare2_{key}"]).state == "unknown", key
    # an air conditioner that is off says so
    hub_http.answers["devices"] = {**hub_http.answers["devices"], "dev-bare": {**bare, "state": {
        "type": "STATE_AIRCON", "isOn": False, "mode": "cool"}}}
    await poll(hass)
    assert hass.states.get(ids["hub_dev-bare_aircon_mode"]).state == "off"


async def test_nothing_reaches_the_hub_in_read_only_mode(hass, hub_http):
    entry = await setup(hass, hub_http, read_only=True)
    api = entry.runtime_data.api
    assert api.read_only
    for call_ in (api.turn_on("dev-plug"), api.device_command([]), api.rule_command("r", True),
                  api.scene_command("s", True), api.set_brightness("d", 0.5)):
        with pytest.raises(CozifyHubReadOnlyError):
            await call_
    with pytest.raises(HomeAssistantError) as raised:
        await send_command(entry.runtime_data, api.turn_off("dev-plug"))
    assert (raised.value.translation_domain, raised.value.translation_key) == (DOMAIN, "hub_read_only")
    assert hub_http.commands() == [] and hub_http.commands("scenes/command") == []
    assert await api.get_devices()  # reading goes on


async def test_the_switch_turns_the_mode_on_and_the_controlling_entities_come_back_unchanged(hass, hub_http):
    entry = await setup(hass, hub_http, EVERYTHING, rules={"rule-1": RULE}, scenes={"scene-1": SCENE})
    full = ids_of(hass, entry)
    controlling = {uid: eid for uid, eid in full.items() if eid.split(".")[0] in CONTROLLING | {"switch"}}
    switch = full[f"hub_{HUB_ID}_read_only"]
    assert hass.states.get(switch).state == "off"
    assert hass.states.get(switch).attributes["friendly_name"].endswith("Read-only mode")

    await call(hass, "switch", "turn_on", switch)
    await hass.async_block_till_done()
    assert entry.options["read_only"] is True and entry.state is ConfigEntryState.LOADED
    now = ids_of(hass, entry)
    assert set(controlling) <= set(now)  # the registry keeps every controlling entity ...
    assert all(now[uid] == eid for uid, eid in controlling.items())  # ... with its entity id
    assert hass.states.get(controlling["hub_dev-light"]).state == "unavailable"  # nothing provides it meanwhile
    assert "hub_dev-light_power" in now and "hub_dev-curtain_cover_position" in now

    await call(hass, "switch", "turn_off", switch)  # a second time is a no-op for the entry
    await hass.async_block_till_done()
    assert entry.options["read_only"] is False
    back = ids_of(hass, entry)
    assert {uid: eid for uid, eid in back.items() if uid in controlling} == controlling
    assert hass.states.get(controlling["hub_dev-light"]).state == "on"
    assert not [uid for uid in back if uid.endswith(("-light_power", "_cover_position", "_valve_opening", "_aircon_mode"))
                or "rule_state_" in uid or "_value_" in uid or "_state_" in uid]  # the mirrors went with the mode
    assert "hub_dev-plug_active_power" in back and f"hub_{HUB_ID}_rule_rule-1" in back
    assert hub_http.commands() == []


async def test_the_switch_is_available_when_the_hub_is_not_and_does_nothing_twice(hass, hub_http):
    entry = await setup(hass, hub_http)
    switch = ids_of(hass, entry)[f"hub_{HUB_ID}_read_only"]
    hub_http.status["hub/poll"] = 500
    await poll(hass)
    assert hass.states.get(switch).state == "off"
    await call(hass, "switch", "turn_off", switch)  # already off: the entry is not changed
    assert "read_only" not in entry.options
    entity = er.async_get(hass).async_get(switch)
    assert entity.entity_category is er.EntityCategory.CONFIG and entity.device_id


async def test_a_new_device_gets_its_mirrors_without_a_reload(hass, hub_http):
    hub_http.deltas = True
    entry = await setup(hass, hub_http, read_only=True)
    hub_http.push("DEVICE_DELTA", "devices", "dev-curtain", CURTAIN)
    hub_http.push("RULE_DELTA", "rules", "rule-1", RULE)
    await poll(hass)
    ids = ids_of(hass, entry)
    assert "hub_dev-curtain_cover_position" in ids and f"hub_{HUB_ID}_rule_state_rule-1" in ids
    hub_http.push("RULE_DELTA", "rules", "rule-1", None)
    await poll(hass)
    assert f"hub_{HUB_ID}_rule_state_rule-1" not in ids_of(hass, entry)


async def test_the_default_is_full_control(hass, hub_http):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    assert platforms_for(entry) != READ_ONLY_PLATFORMS and set(READ_ONLY_PLATFORMS) < set(platforms_for(entry))
    assert DEVICES  # the fixture hub is the one the other tests use
