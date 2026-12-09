"""What the unique ids and device identifiers of Cozify HAN (dev) and Cozify Hub (dev) become in the dev flavour
(dev_takeover.py), checked against the dev integrations' own test fixtures and this integration's entities."""
import json
from pathlib import Path

import pytest

from custom_components.cozify_dev import dev_takeover, takeover
from custom_components.cozify_dev.hub.entity_defs import BINARY_SENSORS, SENSORS

from ..common import MockConfigEntry

FIX = Path(__file__).parent / "fixtures"
HUB_DEV = json.loads((FIX / "hub_dev_entities.json").read_text())
HUB = HUB_DEV["hub_id"]
NEW = MockConfigEntry(domain="cozify_dev", entry_id="01NEW")
OLD_HUB = MockConfigEntry(domain="cozify_hub_dev", entry_id="01OLDHUB", unique_id=HUB, data={"hub_id": HUB})
OLD_HAN = MockConfigEntry(domain="cozify_han_dev", entry_id="01OLDHAN", unique_id="SN-A01-0000")

# key of a device's entity in the hub (dev) -> its key here ("" the device's main entity; None: not moved)
DEVICE_KEYS = {
    "battery_low": "battery_low", "battery_voltage": "battery_v", "co2": "co2_ppm", "humidity": "humidity",
    "last_seen": "last_seen", "reachable": "reachable", "temperature": "temperature",
    "active_power": "active_power", "appliance_running": None, "energy_today": "power_today",
    "energy_yesterday": "power_yesterday", "total_energy": "total_power", "x_upgradeStatus": "x_upgradeStatus",
    "switch": "", "light": "", "climate": "", "cover": "", "valve": "", "fan": "",
    "alert_event": "alert_event", "heating_demand": "heating_demand", "analog_value": "analog_value",
    "set_fn_fireplace": "set_fn_fireplace", "set_isOn": "set_isOn", "set_playMute": "set_playMute",
    "set_playVolume": "set_playVolume", "set_setpointTemp": "set_setpointTemp",
    # read-only mode's mirrors
    "power": "power", "target_temperature": "target_temperature", "cover_position": "cover_position",
    "valve_opening": "valve_opening", "fan_speed": "fan_speed", "ventilation_mode": "ventilation_mode",
    "aircon_mode": "aircon_mode", "state_fn_fireplace": "state_fn_fireplace", "state_isOn": "state_isOn",
    "state_playMute": "state_playMute", "value_playVolume": "value_playVolume",
    "value_setpointTemp": "value_setpointTemp",
}
HUB_KEYS = {"access_mode": None, "version": None, "spec_revision": None,      # no counterpart: not moved
            "connection": f"hub_{HUB}_connection", "read_only": f"hub_{HUB}_read_only"}


def _expected(uid: str) -> str | None:
    rest = uid[len(HUB) + 1:]
    if rest in HUB_KEYS:
        return HUB_KEYS[rest]
    if rest.startswith(("rule_", "rule_state_")):
        return f"hub_{HUB}_{rest}"
    if rest.startswith("scene_"):
        return f"hub_{rest}"
    device, key = rest[:36], rest[37:]
    target = DEVICE_KEYS[key]
    return None if target is None else f"hub_{device}_{target}" if target else f"hub_{device}"


class _Entity:
    def __init__(self, entity_id: str) -> None:
        self.domain = entity_id.split(".")[0]
        self.device_id = None


@pytest.mark.parametrize("uid", sorted(HUB_DEV["entities"]))
def test_every_entity_of_the_hub_dev_fixture(uid):
    entity = _Entity(HUB_DEV["entities"][uid])
    assert takeover.UNIQUE_IDS["cozify_hub_dev"](OLD_HUB, NEW, uid, entity=entity) == _expected(uid)


def test_the_hub_dev_scenes_rules_and_generic_entities():
    hub = takeover.UNIQUE_IDS["cozify_hub_dev"]
    assert hub(OLD_HUB, NEW, f"{HUB}_scene_s1", entity=_Entity("scene.x")) == "hub_scene_s1"
    assert hub(OLD_HUB, NEW, f"{HUB}_rule_r1", entity=_Entity("switch.x")) == f"hub_{HUB}_rule_r1"
    assert hub(OLD_HUB, NEW, f"{HUB}_rule_state_r1", entity=_Entity("binary_sensor.x")) == f"hub_{HUB}_rule_state_r1"
    # a generic entity of an attribute this integration shows as a curated entity becomes that one
    assert hub(OLD_HUB, NEW, f"{HUB}_dev-1_x_vocPpm", entity=_Entity("sensor.x")) == "hub_dev-1_voc_ppm"
    assert hub(OLD_HUB, NEW, f"{HUB}_dev-1_x_lowTemp", entity=_Entity("binary_sensor.x")) == "hub_dev-1_low_temp"
    assert hub(OLD_HUB, NEW, f"{HUB}_dev-1_x_something", entity=_Entity("sensor.x")) == "hub_dev-1_x_something"
    # another hub's, a removed beta button, an unknown key: no mapping
    assert hub(OLD_HUB, NEW, "other-hub_dev-1_temperature", entity=_Entity("sensor.x")) is None
    assert hub(OLD_HUB, NEW, f"{HUB}_beta_report", entity=_Entity("button.x")) is None
    assert hub(OLD_HUB, NEW, f"{HUB}_dev-1_whatever", entity=_Entity("sensor.x")) is None
    # a key in the wrong platform is not taken for another (a sensor "light" is not a light)
    assert hub(OLD_HUB, NEW, f"{HUB}_dev-1_light", entity=_Entity("sensor.x")) is None


def test_the_hub_dev_device_identifiers():
    ident = takeover.IDENTIFIERS["cozify_hub_dev"]
    assert ident(OLD_HUB, NEW, HUB) == f"hub_{HUB}"
    assert ident(OLD_HUB, NEW, f"{HUB}_00000000-0000-4000-8000-000000000001") == \
        "hub_00000000-0000-4000-8000-000000000001"


def test_every_target_key_is_one_this_integration_makes():
    made = {("sensor", d.key) for d in SENSORS} | {("binary_sensor", d.key) for d in BINARY_SENSORS}
    made |= {("sensor", k) for k in ("target_temperature", "cover_position", "valve_opening", "ventilation_mode",
                                     "fan_speed", "aircon_mode")}       # hub/readonly.py's mirrors
    made |= {("binary_sensor", "power"), ("event", "alert_event")}
    assert {(domain, key) for (domain, _old), key in dev_takeover.HUB_DEVICE_KEYS.items()} <= made


def test_the_han_dev_unique_ids():
    han = takeover.UNIQUE_IDS["cozify_han_dev"]
    assert han(OLD_HAN, NEW, "01OLDHAN_pi_1") == "01NEW_pi_1"
    assert han(OLD_HAN, NEW, "01OLDHAN_conf_wifi_ssid") == "01NEW_conf_wifi_ssid"
    assert han(OLD_HAN, NEW, "01OLDHAN_setting_alarm_periods") == "01NEW_setting_alarm_periods"
    assert han(OLD_HAN, NEW, "01OLDHAN_nilm_status") is None          # with the learning (energy/takeover.py)
    assert han(OLD_HAN, NEW, "01OLDHAN_appliance_sauna") is None
    assert han(OLD_HAN, NEW, "01OLDHAN_setting_share") is None        # the dev HAN's own: not made here
    assert han(OLD_HAN, NEW, "someone_else_pi_1") is None
    assert takeover.IDENTIFIERS["cozify_han_dev"](OLD_HAN, NEW, "aa:bb:cc:dd:ee:ff") == "aa:bb:cc:dd:ee:ff"
    assert takeover.IDENTIFIERS["cozify_han_dev"](OLD_HAN, NEW, "01OLDHAN") == "01NEW"


def test_keys_of_entities_that_depend_on_the_setup_are_mapped():
    """The baseline holds only what a plain HAN makes; the current tariff only exists with a tariff set up."""
    han = takeover.UNIQUE_IDS["cozify_han_dev"]
    assert han(OLD_HAN, NEW, "01OLDHAN_tariff") == "01NEW_tariff"


def test_every_key_of_a_han_is_mapped():
    baseline = json.loads((Path(__file__).parents[1] / "han" / "fixtures" / "entity_baseline.json").read_text())
    for key in baseline["entities"]:
        mapped = takeover.UNIQUE_IDS["cozify_han_dev"](OLD_HAN, NEW, f"01OLDHAN_{key}")
        assert mapped == (None if key.startswith(("nilm_", "appliance_")) else f"01NEW_{key}"), key


def test_the_hub_dev_entry_data():
    old = MockConfigEntry(domain="cozify_hub_dev", entry_id="01OLDHUB", unique_id=HUB, title="Test hub", data={
        "email": "user@example.com", "cloud_token": "cloud-token", "cloud_base": "https://api.cozify.fi/ui/0.2",
        "hub_id": HUB, "hub_key": "hub-key", "hub_name": "Test hub", "host": "192.0.2.75", "client_id": "ha-x"},
        options={"host": "192.0.2.76", "prefer_local": True, "read_only": True, "invert_covers": True,
                 "entity_names": "language", "appliance_devices": ["x"]})
    data, options = takeover.import_entry(old)
    assert data == {"hub_id": HUB, "hub_token": "hub-key", "cloud_token": "cloud-token", "email": "user@example.com",
                    "hub_name": "Test hub", "api_environment": "production", "connection_mode": "local",
                    "hub_host": "192.0.2.76", "kind": "hub", "moved_from": "01OLDHUB", "takeover_from": "01OLDHUB"}
    assert options == {"read_only": True, "invert_covers": True, "entity_names": "language"}
    remote = MockConfigEntry(domain="cozify_hub_dev", unique_id=HUB, data={"hub_id": HUB, "hub_key": "k"})
    data, options = takeover.import_entry(remote)
    assert data["connection_mode"] == "cloud" and "hub_host" not in data and options == {"read_only": False}
