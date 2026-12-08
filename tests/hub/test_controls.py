"""The shared helpers for the controllable device families (pure functions, no Home Assistant)."""
from custom_components.cozify.hub import spec
from custom_components.cozify.hub.controls import (
    AIRCON_CAPS, COVER_CAPS, CONTROL_DEFS, DEDICATED_CAPS, FAN_CAPS, STATE_TYPE_FOR, VALVE_CAPS, control_defs,
    device_command, state_type,
)


def test_dedicated_capabilities_are_the_union_of_the_families():
    assert DEDICATED_CAPS == COVER_CAPS | VALVE_CAPS | FAN_CAPS | AIRCON_CAPS
    assert {"LIFT", "VALVE", "VU", "FAN_MODE", "AIRCON"} <= DEDICATED_CAPS and "ON_OFF" not in DEDICATED_CAPS


def test_the_state_type_is_the_one_the_device_reports():
    assert state_type({"type": "STATE_SHUTTER"}, "LIFT") == "STATE_SHUTTER"
    assert state_type({"type": "STATE_AIRCON"}, "SETPOINT") == "STATE_AIRCON"


def test_without_a_reported_state_type_the_documented_one_is_used():
    assert state_type({}, "VALVE") == "STATE_VALVE"
    assert state_type({"type": "STATE_DEVICE"}, "VU") == "STATE_VENTILATION"  # generic type: use the family's
    assert state_type({"type": 5}, "FAN_MODE") == "STATE_VENTILATION"
    assert state_type({"type": "light"}, "SIGNAL") == "STATE_SIGNAL"
    assert state_type({}, "UNKNOWN") == "STATE_DEVICE"


def test_device_command_carries_the_state_type_and_the_values():
    assert device_command("d1", {"type": "STATE_VALVE"}, "VALVE", openPct=0.5) == {
        "type": "CMD_DEVICE", "id": "d1", "state": {"type": "STATE_VALVE", "openPct": 0.5}}
    assert device_command("d2", {}, "LIFT", liftPct=40)["state"] == {"type": "STATE_SHUTTER", "liftPct": 40}


def test_control_defs_by_platform_and_capabilities():
    assert [d.key for d in control_defs({"SETPOINT_TEMPERATURE", "RW_VALUE", "PLAY_MUTE"}, "number")] == \
        ["setpointTemp", "rwValue"]
    assert [d.key for d in control_defs({"PLAY_MUTE", "REC_MUTE", "VU_FN_FIREPLACE"}, "switch")] == \
        ["playMute", "recMute", "fn_fireplace"]
    assert control_defs(set(), "number") == []


def test_a_signal_switch_only_for_devices_without_on_off():
    assert [d.key for d in control_defs({"SIGNAL"}, "switch")] == ["isOn"]
    assert control_defs({"SIGNAL", "ON_OFF"}, "switch") == []


def test_every_control_is_documented_and_writable():
    """Each control's capability and attribute exist in the API docs, as writable."""
    for definition in CONTROL_DEFS:
        attributes = {spec.state_key(a["path"]): a for a in spec.capability_attributes(definition.cap)}
        assert definition.key in attributes, definition
        assert attributes[definition.key]["writable"], definition
        assert definition.platform in {"number", "switch"}
        assert definition.cap in STATE_TYPE_FOR
