"""Moving from Cozify HAN (dev) and Cozify Hub (dev) into the dev flavour: the old registries are shaped as the
dev integrations leave them (their unique ids and device identifiers, placeholder data from their own test
fixtures), every entity with a counterpart moves with its entity id, and the rest stays where it was."""
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryDisabler, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cozify_dev.const import DOMAIN, MOVED_FROM

from ..common import MockConfigEntry
from ..han.conftest import HAN_INFO, HOST, mock_han  # noqa: F401 - the fixture

DEV_HAN, DEV_HUB = "cozify_han_dev", "cozify_hub_dev"
MAC = HAN_INFO["mac"]
HAN_ENTRY = "OLDHANDEV01"
# Cozify HAN (dev): `{entry id}_{key}`, entity ids from "Cozify HAN Dev <name>"
HAN_ENTITIES = {
    "pi_0": "sensor.cozify_han_dev_power_import_total", "pi_1": "sensor.cozify_han_dev_power_import_l1",
    "ic": "sensor.cozify_han_dev_energy_import", "cheap_now": "binary_sensor.cozify_han_dev_cheap_now",
    "setting_prefer_sse": "switch.cozify_han_dev_live_stream",
}
HAN_LEARNING = {"nilm_status": "sensor.cozify_han_dev_appliance_learning_status"}
HAN_NOT_MADE_HERE = {"setting_share": "switch.cozify_han_dev_shared_library"}

# Cozify Hub (dev) 0.6.7: a version 1 uuid as the hub id (its node is the hub's MAC address, here a placeholder)
HUB_ID = "99999999-0000-1000-8000-0200000000aa"
HUB_MAC = "02:00:00:00:00:aa"
HUB_ENTRY = "OLDHUBDEV01"
AIR, PLUG, LAMP = ("00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002",
                   "00000000-0000-4000-8000-000000000004")
RULE, SCENE = "20000000-0000-4000-8000-000000000001", "30000000-0000-4000-8000-000000000001"
DEVICES = {
    AIR: {"name": "Air quality sensor", "type": "MULTI_SENSOR",
          "capabilities": {"values": ["DEVICE", "TEMPERATURE", "CO2", "HUMIDITY", "BATTERY_U"]},
          "state": {"type": "STATE_MULTI_SENSOR", "temperature": 21.5, "co2Ppm": 600, "humidity": 40,
                    "batteryV": 3.0, "batteryLow": False, "reachable": True}},
    PLUG: {"name": "Coffee machine plug", "type": "POWER_SOCKET",
           "capabilities": {"values": ["DEVICE", "ON_OFF", "ACTIVE_POWER", "MEASURE_POWER"]},
           "state": {"type": "STATE_SOCKET", "isOn": True, "activePower": 12.5, "totalPower": 100.0,
                     "powerToday": 1.0, "powerYesterday": 2.0, "reachable": True}},
    LAMP: {"name": "Desk lamp", "type": "LIGHT", "capabilities": {"values": ["DEVICE", "ON_OFF", "BRIGHTNESS"]},
           "state": {"type": "STATE_LIGHT", "isOn": True, "brightness": 0.5, "reachable": True}},
}
# unique id (after `{hub id}_`) -> entity id, as Cozify Hub (dev) 0.6.7 makes them (its test fixture)
HUB_ENTITIES = {
    f"{AIR}_temperature": "sensor.office_air_quality_sensor_temperature",
    f"{AIR}_co2": "sensor.office_air_quality_sensor_carbon_dioxide",
    f"{AIR}_battery_voltage": "sensor.office_air_quality_sensor_battery_voltage",
    f"{AIR}_battery_low": "binary_sensor.office_air_quality_sensor_battery_low",
    f"{PLUG}_switch": "switch.office_coffee_machine_plug",
    f"{PLUG}_active_power": "sensor.office_coffee_machine_plug_power",
    f"{PLUG}_total_energy": "sensor.office_coffee_machine_plug_energy",
    f"{PLUG}_energy_today": "sensor.office_coffee_machine_plug_energy_today",
    f"{LAMP}_light": "light.office_desk_lamp",
    "connection": "sensor.test_hub_connection",
    "read_only": "switch.test_hub_read_only_mode",
    f"rule_{RULE}": "switch.test_hub_rule_coffee_watcher",
    f"scene_{SCENE}": "scene.test_hub_evening",
}
HUB_NOT_MADE_HERE = {
    f"{PLUG}_appliance_running": "binary_sensor.office_coffee_machine_plug_appliance_running",
    "access_mode": "sensor.test_hub_access_mode", "version": "sensor.test_hub_software_version",
    "spec_revision": "sensor.test_hub_api_documentation_revision",
}


def _old_han(hass):
    """A Cozify HAN (dev) entry, disabled for the move: on the serial number, its device on the MAC address."""
    han = MockConfigEntry(domain=DEV_HAN, entry_id=HAN_ENTRY, title="Cozify HAN", unique_id=HAN_INFO["serial"],
                          data={"host": HOST}, options={"prefer_sse": False}, version=1, minor_version=2,
                          disabled_by=ConfigEntryDisabler.USER)
    han.add_to_hass(hass)
    area = ar.async_get(hass).async_get_or_create("Utility room")
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(config_entry_id=HAN_ENTRY, identifiers={(DEV_HAN, MAC)},
                                         connections={(dr.CONNECTION_NETWORK_MAC, MAC)},
                                         name="Cozify HAN Dev", manufacturer="Cozify")
    devices.async_update_device(device.id, area_id=area.id)
    reg = er.async_get(hass)
    for key, entity_id in {**HAN_ENTITIES, **HAN_LEARNING, **HAN_NOT_MADE_HERE}.items():
        domain, object_id = entity_id.split(".", 1)
        reg.async_get_or_create(domain, DEV_HAN, f"{HAN_ENTRY}_{key}", config_entry=han, device_id=device.id,
                                suggested_object_id=object_id, disabled_by=er.RegistryEntryDisabler.CONFIG_ENTRY)
    return han, device, area


def _old_hub(hass):
    """A Cozify Hub (dev) 0.6.7 entry, disabled for the move: the hub's device `{hub id}` with its MAC address,
    the devices `{hub id}_{device id}`, the entities `{hub id}_[{device id}_]{key}`."""
    hub = MockConfigEntry(domain=DEV_HUB, entry_id=HUB_ENTRY, title="Test hub", unique_id=HUB_ID, data={
        "email": "user@example.com", "cloud_token": "cloud-token", "cloud_base": "https://api.cozify.fi/ui/0.2",
        "hub_id": HUB_ID, "hub_key": "hub-key", "hub_name": "Test hub", "host": "192.0.2.75", "client_id": "ha-x"},
        options={"read_only": False, "prefer_local": True}, version=1, disabled_by=ConfigEntryDisabler.USER)
    hub.add_to_hass(hass)
    devices, reg = dr.async_get(hass), er.async_get(hass)
    office = ar.async_get(hass).async_get_or_create("Office")
    own = devices.async_get_or_create(config_entry_id=HUB_ENTRY, identifiers={(DEV_HUB, HUB_ID)},
                                      connections={(dr.CONNECTION_NETWORK_MAC, HUB_MAC)}, name="Test hub",
                                      manufacturer="Cozify")
    ids = {}
    for device_id, info in DEVICES.items():
        device = devices.async_get_or_create(config_entry_id=HUB_ENTRY, identifiers={(DEV_HUB, f"{HUB_ID}_{device_id}")},
                                             name=info["name"], manufacturer="Cozify")
        devices.async_update_device(device.id, area_id=office.id, via_device_id=own.id)
        ids[device_id] = device.id
    for rest, entity_id in {**HUB_ENTITIES, **HUB_NOT_MADE_HERE}.items():
        domain, object_id = entity_id.split(".", 1)
        device = next((ids[d] for d in ids if rest.startswith(f"{d}_")), own.id if domain != "scene" else None)
        reg.async_get_or_create(domain, DEV_HUB, f"{HUB_ID}_{rest}", config_entry=hub, device_id=device,
                                suggested_object_id=object_id, disabled_by=er.RegistryEntryDisabler.CONFIG_ENTRY)
    return hub, own


async def _moved(hass, old_id):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU and result["menu_options"][0] == "move"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "move"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"old_entry": old_id})
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    return result["result"]


def _entities(hass, entry_id):
    return {e.entity_id: e for e in er.async_entries_for_config_entry(er.async_get(hass), entry_id)}


@pytest.fixture
def hub_api():
    """The hub's local API of the dev flavour, answering with the devices, the scene and the rule above."""
    from tests.hub.conftest import full_delta

    async def poll(timestamp=0):
        return full_delta(timestamp + 1, devices=DEVICES, rooms={}, groups={}, alarms={},
                          scenes={SCENE: {"id": SCENE, "name": "Evening"}},
                          rules={RULE: {"id": RULE, "config": {"name": "Coffee watcher"}, "is_on": True}})

    mocks = {name: AsyncMock() for name in ("turn_on", "turn_off", "device_command", "scene_command",
                                            "rule_command")}
    mocks["poll"] = AsyncMock(side_effect=poll)
    mocks["refresh_version"] = AsyncMock(return_value=None)
    with patch.multiple("custom_components.cozify_dev.hub.api.CozifyHubApi", **mocks):
        yield mocks


async def test_a_cozify_han_dev_entry_moves_with_its_entity_ids(hass, mock_han, caplog):  # noqa: F811
    mock_han()
    _old_han(hass)
    entry = await _moved(hass, HAN_ENTRY)
    assert entry.state is ConfigEntryState.LOADED and entry.data[MOVED_FROM] == HAN_ENTRY
    assert entry.unique_id == HAN_INFO["uuid"]          # the serial number turned into the HAN's uuid (identity.py)
    reg = er.async_get(hass)
    for key, entity_id in {**HAN_ENTITIES, **HAN_LEARNING}.items():
        moved = reg.async_get(entity_id)
        assert (moved.platform, moved.unique_id, moved.config_entry_id) == (DOMAIN, f"{entry.entry_id}_{key}",
                                                                            entry.entry_id), entity_id
    assert hass.states.get(HAN_ENTITIES["pi_0"]).state not in ("unavailable", "unknown")
    # what Cozify HAN (dev) has and this integration does not make: left alone, never deleted, and told
    left = _entities(hass, HAN_ENTRY)
    assert set(left) == set(HAN_NOT_MADE_HERE.values())
    assert left[HAN_NOT_MADE_HERE["setting_share"]].platform == DEV_HAN
    assert f"{HAN_NOT_MADE_HERE['setting_share']} ({HAN_ENTRY}_setting_share)" in caplog.text
    assert "nilm_status" not in caplog.text.split("Not moved from", 1)[1]      # the learning's moved

    device, = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.identifiers == {(DOMAIN, HAN_INFO["uuid"])} and (dr.CONNECTION_NETWORK_MAC, MAC) in device.connections
    assert ar.async_get(hass).async_get_area(device.area_id).name == "Utility room"
    assert device.name.endswith("(dev)")
    # a new entity of the dev flavour gets an entity id of its own, never one of the other integrations'
    new_ids = set(_entities(hass, entry.entry_id)) - {*HAN_ENTITIES.values(), *HAN_LEARNING.values()}
    assert new_ids and all(".cozify_dev_han_" in e or ".cozify_dev_" in e for e in new_ids), new_ids
    assert not [e for e in new_ids if ".cozify_han_" in e]


async def test_a_cozify_hub_dev_entry_moves_with_its_entity_ids(hass, hub_api):
    _old_hub(hass)
    with patch("homeassistant.components.persistent_notification.async_create") as notify:
        entry = await _moved(hass, HUB_ENTRY)
    told = " ".join(str(c) for c in notify.call_args_list)
    assert all(entity_id in told for entity_id in HUB_NOT_MADE_HERE.values())
    assert entry.state is ConfigEntryState.LOADED and entry.unique_id == HUB_ID
    assert entry.data["connection_mode"] == "local" and entry.data["hub_host"] == "192.0.2.75"
    assert entry.data["hub_token"] == "hub-key" and "hub_key" not in entry.data
    reg = er.async_get(hass)
    expected = {
        f"{AIR}_temperature": f"hub_{AIR}_temperature", f"{AIR}_co2": f"hub_{AIR}_co2_ppm",
        f"{AIR}_battery_voltage": f"hub_{AIR}_battery_v", f"{AIR}_battery_low": f"hub_{AIR}_battery_low",
        f"{PLUG}_switch": f"hub_{PLUG}", f"{PLUG}_active_power": f"hub_{PLUG}_active_power",
        f"{PLUG}_total_energy": f"hub_{PLUG}_total_power", f"{PLUG}_energy_today": f"hub_{PLUG}_power_today",
        f"{LAMP}_light": f"hub_{LAMP}", "connection": f"hub_{HUB_ID}_connection",
        "read_only": f"hub_{HUB_ID}_read_only", f"rule_{RULE}": f"hub_{HUB_ID}_rule_{RULE}",
        f"scene_{SCENE}": f"hub_scene_{SCENE}",
    }
    for rest, entity_id in HUB_ENTITIES.items():
        moved = reg.async_get(entity_id)
        assert moved is not None, entity_id
        assert (moved.platform, moved.unique_id) == (DOMAIN, expected[rest]), entity_id
    assert hass.states.get(HUB_ENTITIES[f"{PLUG}_active_power"]).state == "12.5"
    assert hass.states.get(HUB_ENTITIES[f"{LAMP}_light"]).state == "on"
    # one entity each, not a second one beside the moved one
    for domain in ("light", "scene", "switch"):
        made = [e for e in _entities(hass, entry.entry_id) if e.startswith(f"{domain}.")]
        assert len(made) == len(set(made))
    assert [e for e in _entities(hass, entry.entry_id) if e.startswith("light.")] == [HUB_ENTITIES[f"{LAMP}_light"]]
    # without a counterpart: left on the old entry, not deleted
    assert set(_entities(hass, HUB_ENTRY)) == set(HUB_NOT_MADE_HERE.values())
    # the devices: made again here with the area kept; the hub's own one has the MAC address now
    devices = {next(iter(d.identifiers))[1]: d for d in dr.async_entries_for_config_entry(dr.async_get(hass),
                                                                                         entry.entry_id)}
    assert {f"hub_{HUB_ID}", f"hub_{AIR}", f"hub_{PLUG}", f"hub_{LAMP}"} <= set(devices)
    assert ar.async_get(hass).async_get_area(devices[f"hub_{AIR}"].area_id).name == "Office"
    assert (dr.CONNECTION_NETWORK_MAC, HUB_MAC) in devices[f"hub_{HUB_ID}"].connections
    # the old hub device keeps the entities without a counterpart, but lets go of the MAC address
    left = dr.async_entries_for_config_entry(dr.async_get(hass), HUB_ENTRY)
    assert len(left) == 2 and all(d.connections == set() for d in left)     # the hub's and the plug's
    assert devices[f"hub_{AIR}"].name == "Air quality sensor (dev)"
    # a new entity is named after the device, "(dev)" included: no entity id of the other integrations
    new = set(_entities(hass, entry.entry_id)) - set(HUB_ENTITIES.values())
    air = [e for e in new if "air_quality_sensor" in e]
    assert air and all("air_quality_sensor_dev" in e for e in air), air
    # the next start changes nothing
    before = set(_entities(hass, entry.entry_id))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert set(_entities(hass, entry.entry_id)) == before
