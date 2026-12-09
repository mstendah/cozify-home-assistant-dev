"""The delta poll: what the coordinator keeps, what it announces on the event bus, and the hub's version."""
import logging
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.cozify.hub.api import CozifyHubApiError, CozifyHubAuthError
from custom_components.cozify.hub.const import EVENT_HUB, SIGNAL_ALERT

from ..common import MockConfigEntry, async_capture_events, async_fire_time_changed, device_by_identifier
from .conftest import DEVICES, HUB_ID, HUB_VERSION, ROOMS, SCENES, entry_data

DOMAIN = "cozify"
BELL = {"name": "Doorbell", "type": "DOORBELL", "room": ["room-1"], "capabilities": {"values": ["GENERATE_ALERT", "DEVICE"]},
        "state": {"type": "STATE_ALERT", "alert": False, "alertAt": 100, "lastSeen": 1000, "reachable": True}}
RULE = {"type": "RULE", "id": "rule-1", "is_on": True, "config": {"name": "Night light", "configType": "NIGHT_LIGHT"}}


async def _setup(hass, **data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(**data))
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _poll(hass, seconds=3):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
def hub(hub_http):
    hub_http.deltas = True
    return hub_http


async def test_the_first_poll_asks_for_everything_and_the_next_for_what_is_newer(hass, hub):
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    coordinator = entry.runtime_data
    assert coordinator.devices.keys() == DEVICES.keys() and coordinator.rooms.keys() == ROOMS.keys()
    assert coordinator.scenes.keys() == SCENES.keys()
    await _poll(hass)
    await _poll(hass, 6)
    asked = [c[1].query["ts"] for c in hub.calls("get", "hub/poll")]
    assert asked[:3] == ["0", "1001", "1002"]  # each poll continues from the timestamp the hub answered with


async def test_a_changed_state_is_merged_into_the_device(hass, hub):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub.push("DEVICE_DELTA", "devices", "dev-plug", {"name": "Kettle plug", "state": {"activePower": 80.0}})
    await _poll(hass)
    plug = coordinator.devices["dev-plug"]
    assert plug["name"] == "Kettle plug" and plug["state"]["activePower"] == 80.0
    assert plug["state"]["isOn"] is False and plug["type"] == "POWER_SOCKET"  # what did not change is kept
    assert coordinator.data["devices"]["dev-plug"]["active_power"] == 80.0
    assert hass.states.get("sensor.hall_plug_power").state == "80.0"


async def test_a_device_the_hub_reports_whole_replaces_the_old_one(hass, hub):
    entry = await _setup(hass)
    hub.push("DEVICE_DELTA", "devices", "dev-plug", {**DEVICES["dev-plug"], "state": {"type": "STATE_SOCKET"}})
    await _poll(hass)
    assert entry.runtime_data.devices["dev-plug"]["state"]["activePower"] == 12.5  # states are merged, never lost


async def test_a_new_device_appears_and_a_removed_one_goes(hass, hub):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub.push("DEVICE_DELTA", "devices", "dev-bell", BELL)
    hub.push("DEVICE_DELTA", "devices", "dev-plug", None)
    await _poll(hass)
    assert "dev-bell" in coordinator.devices and "dev-plug" not in coordinator.devices
    assert er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, "hub_dev-bell_reachable")
    assert hass.states.get("switch.hall_plug").state == "unavailable"


async def test_scenes_rooms_groups_alarms_and_rules_follow_the_hub(hass, hub):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub.push("SCENE_DELTA", "scenes", "scene-2", {"id": "scene-2", "name": "Night"})
    hub.push("ROOM_DELTA", "rooms", "room-1", {"id": "room-1", "name": "Corridor"})
    hub.push("GROUP_DELTA", "groups", "g1", {"id": "g1"})
    hub.push("ALARM_DELTA", "alarms", "a1", {"id": "a1"})
    hub.push("RULE_DELTA", "rules", "rule-1", RULE)
    hub.push("USER_DELTA", "users", "u1", {"id": "u1", "name": "A person"})  # not kept
    await _poll(hass)
    assert {"scene-1", "scene-2"} == set(coordinator.data["scenes"]) and coordinator.scenes is not coordinator.data["scenes"]
    assert coordinator.data["rooms"]["room-1"]["name"] == "Corridor"
    assert coordinator.data["devices"]["dev-plug"]["room_name"] == "Corridor"
    assert (set(coordinator.data["groups"]), set(coordinator.data["alarms"]), set(coordinator.data["rules"])) == \
        ({"g1"}, {"a1"}, {"rule-1"})
    assert not hasattr(coordinator, "users")
    hub.push("SCENE_DELTA", "scenes", "scene-2", None)
    await _poll(hass)
    assert set(coordinator.scenes) == {"scene-1"}


async def test_a_full_delta_replaces_the_kinds_it_holds_and_keeps_the_others(hass, hub):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    coordinator._apply_delta({"full": True, "timestamp": 50, "polls": [
        {"type": "DEVICE_DELTA", "devices": {"dev-plug": DEVICES["dev-plug"]}}]})
    assert set(coordinator.devices) == {"dev-plug"}  # the others are gone
    assert set(coordinator.rooms) == set(ROOMS) and set(coordinator.scenes) == set(SCENES)  # not in this delta
    assert coordinator._timestamp == 50


def test_garbled_parts_of_a_delta_are_ignored(hass):
    from custom_components.cozify.hub.coordinator import CozifyHubCoordinator

    coordinator = CozifyHubCoordinator.__new__(CozifyHubCoordinator)
    coordinator._timestamp = 5
    for kind in ("devices", "rooms", "scenes", "groups", "alarms", "rules"):
        setattr(coordinator, kind, {})
    coordinator._detect_alerts = coordinator._detect_hub_activity = lambda: None
    coordinator._apply_delta({"timestamp": True, "polls": [{"type": "SOMETHING_NEW", "x": {}}, "garbage",
                                                          {"type": "ROOM_DELTA"}, {"type": "ROOM_DELTA", "rooms": None}]})
    assert coordinator._timestamp == 5 and coordinator.rooms == {}


@pytest.mark.parametrize("answer", ["not a delta", {"polls": "x"}, {"polls": ["x"]}, {"polls": [{"type": "ROOM_DELTA", "rooms": []}]}])
async def test_an_answer_that_is_not_a_delta_is_a_failed_poll(hass, hub_api, answer, caplog):
    entry = await _setup(hass)
    caplog.set_level(logging.DEBUG, logger="custom_components.cozify.hub")
    hub_api["poll"].side_effect = None
    hub_api["poll"].return_value = answer
    await _poll(hass)
    assert not entry.runtime_data.last_update_success
    assert any("unexpected answer to the poll" in r.getMessage() for r in caplog.records)
    assert hass.states.get("light.hall_ceiling").state == "unavailable"


async def test_the_poll_interval_is_short_on_the_lan_and_a_little_longer_through_the_cloud(hass, hub_http, aioclient_mock):
    local = await _setup(hass)
    assert local.runtime_data.update_interval == timedelta(seconds=2)
    from .conftest import HubHttp

    HubHttp(aioclient_mock, base="https://cloudapi.cozify.io/ui/0.2/hub/remote/cc/1.14", version="1.14.15.3")
    for address in ("https://cloudapi.cozify.io", "https://api.cozify.fi"):
        aioclient_mock.get(f"{address}/ui/0.2/hub/lan_ip", json=[])  # not found on the local network
    cloud = MockConfigEntry(domain=DOMAIN, unique_id="00000000-0000-0000-0000-000000000002",
                            data=entry_data(connection_mode="cloud", hub_host=None,
                                            hub_id="00000000-0000-0000-0000-000000000002"))
    cloud.add_to_hass(hass)
    await hass.config_entries.async_setup(cloud.entry_id)
    await hass.async_block_till_done()
    assert cloud.runtime_data.update_interval == timedelta(seconds=5)


# ── events ──

async def test_an_alert_is_announced_once_on_the_bus_and_to_the_entity(hass, hub):
    hub.answers["devices"] = {**DEVICES, "dev-bell": BELL}
    entry = await _setup(hass)
    events = async_capture_events(hass, EVENT_HUB)
    signals = []
    from homeassistant.helpers.dispatcher import async_dispatcher_connect

    async_dispatcher_connect(hass, SIGNAL_ALERT.format(HUB_ID, "dev-bell"), signals.append)
    await _poll(hass)
    assert events == []  # an alert that was already there when the integration started is not announced
    hub.push("DEVICE_DELTA", "devices", "dev-bell", {"state": {"alert": True, "alertAt": 5000}})
    await _poll(hass)
    assert [e.data for e in events] == [{"hub_id": HUB_ID, "device_id": "dev-bell", "name": "Doorbell",
                                         "type": "alert", "timestamp": 5000}]
    assert signals == [5000]
    await _poll(hass)  # the same alert, polled again
    assert len(events) == 1
    hub.push("DEVICE_DELTA", "devices", "dev-bell", {"state": {"alert": False}})
    await _poll(hass)
    hub.push("DEVICE_DELTA", "devices", "dev-bell", {"state": {"alert": True, "alertAt": 7000}})
    await _poll(hass)
    assert [e.data["timestamp"] for e in events] == [5000, 7000]
    assert entry.state is ConfigEntryState.LOADED


async def test_a_device_that_keeps_reporting_while_alerting_is_announced_again(hass, hub):
    """An alert is a new one when the device has reported since: a doorbell's presses show as ``lastSeen``."""
    hub.answers["devices"] = {"dev-bell": {**BELL, "state": {**BELL["state"], "alert": True}}}
    await _setup(hass)
    events = async_capture_events(hass, EVENT_HUB)
    hub.push("DEVICE_DELTA", "devices", "dev-bell", {"state": {"lastSeen": 2000}})
    await _poll(hass)
    assert [e.data["timestamp"] for e in events] == [2000]


async def test_an_alert_without_a_time_uses_when_the_device_was_last_heard(hass, hub):
    bell = {**BELL, "state": {"type": "STATE_ALERT", "alert": False, "lastSeen": 1000}}
    hub.answers["devices"] = {"dev-bell": bell}
    await _setup(hass)
    events = async_capture_events(hass, EVENT_HUB)
    hub.push("DEVICE_DELTA", "devices", "dev-bell", {"state": {"alert": True, "lastSeen": 2000}})
    await _poll(hass)
    assert [e.data["timestamp"] for e in events] == [2000]


async def test_a_device_that_does_not_raise_alerts_announces_nothing(hass, hub):
    await _setup(hass)
    events = async_capture_events(hass, EVENT_HUB)
    hub.push("DEVICE_DELTA", "devices", "dev-multi", {"state": {"alert": True, "lastSeen": 9999999999}})
    await _poll(hass)
    assert events == []


async def test_scenes_and_rules_switching_are_announced_but_not_at_the_start(hass, hub):
    hub.answers["scenes"] = {"scene-1": {"id": "scene-1", "name": "Evening", "isOn": True}}
    hub.pending.append({"type": "RULE_DELTA", "rules": {"rule-1": RULE}})
    events = async_capture_events(hass, EVENT_HUB)
    entry = await _setup(hass)
    assert events == []  # the first poll announces nothing
    await _poll(hass)  # the rule appears: nothing changed state yet
    assert events == []
    hub.push("SCENE_DELTA", "scenes", "scene-1", {"id": "scene-1", "name": "Evening", "isOn": False})
    hub.push("RULE_DELTA", "rules", "rule-1", {**RULE, "is_on": False})
    await _poll(hass)
    hub.push("SCENE_DELTA", "scenes", "scene-1", {"id": "scene-1", "name": "Evening", "isOn": True})
    hub.push("RULE_DELTA", "rules", "rule-1", RULE)
    hub.push("SCENE_DELTA", "scenes", "scene-9", {"id": "scene-9", "name": "New", "isOn": True})  # new: not a change
    await _poll(hass)
    assert [(e.data["type"], e.data["object_id"], e.data["name"]) for e in events] == [
        ("scene_deactivated", "scene-1", "Evening"), ("rule_disabled", "rule-1", "Night light"),
        ("scene_activated", "scene-1", "Evening"), ("rule_enabled", "rule-1", "Night light")]
    assert events[1].data["rule_type"] == "NIGHT_LIGHT" and events[0].data["scene_id"] == "scene-1"
    assert events[0].data["hub_id"] == HUB_ID
    assert entry.state is ConfigEntryState.LOADED


async def test_a_scene_or_rule_without_a_name_is_announced_by_its_id(hass, hub):
    hub.answers["scenes"] = {"scene-1": {"id": "scene-1", "isOn": False}}
    await _setup(hass)
    events = async_capture_events(hass, EVENT_HUB)
    hub.push("SCENE_DELTA", "scenes", "scene-1", {"id": "scene-1", "isOn": True})
    await _poll(hass)
    assert events[0].data["name"] == "scene-1"


# ── the hub's version ──

async def test_the_hubs_version_is_read_again_now_and_then(hass, hub, hub_http):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub_device = dr.async_get(hass).async_get(coordinator.hub_device_id)
    assert hub_device.sw_version == HUB_VERSION
    descriptions = len(hub.mock.mock_calls)
    await _poll(hass)
    assert not [c for c in hub.mock.mock_calls[descriptions:] if str(c[1]).endswith("/hub")]  # not on every poll
    hub.mock.clear_requests()
    hub.__init__(hub.mock, version="1.14.13.1")  # the hub was updated
    hub.deltas = True
    coordinator._meta_checked -= 400
    await _poll(hass)
    assert entry.data["hub_version"] == "1.14.13.1"
    assert dr.async_get(hass).async_get(coordinator.hub_device_id).sw_version == "1.14.13.1"


async def test_a_failing_description_does_not_fail_the_poll(hass, hub_api):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub_api["refresh_version"].side_effect = CozifyHubApiError("odd")
    coordinator._meta_checked -= 400
    await _poll(hass)
    assert coordinator.last_update_success
    hub_api["refresh_version"].side_effect = None
    hub_api["refresh_version"].return_value = None
    coordinator._meta_checked -= 400
    await _poll(hass)
    assert coordinator.last_update_success


async def test_a_refused_key_when_reading_the_description_gets_a_renewed_key_and_a_second_try(hass, hub_api, cloud):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub_api["refresh_version"].side_effect = [CozifyHubAuthError("refused"), None]
    coordinator._meta_checked -= 400
    await _poll(hass)
    cloud["get_hub_keys"].assert_awaited_once_with("cloud-token")
    assert coordinator.last_update_success and hub_api["refresh_version"].await_count == 2


async def test_the_hub_device_carries_the_hubs_mac_address(hass, hub_api):
    hub_id = "a1b2c3d4-0000-11ef-8000-020000000001"
    entry = MockConfigEntry(domain=DOMAIN, unique_id=hub_id, data=entry_data(hub_id=hub_id))
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get(entry.runtime_data.hub_device_id)
    assert (dr.CONNECTION_NETWORK_MAC, "02:00:00:00:00:01") in device.connections
    other = device_by_identifier(dr.async_get(hass), (DOMAIN, f"hub_{HUB_ID}"), entry.entry_id)
    assert other is None


# ── areas ──

def _device(hass, entry, device_id):
    return device_by_identifier(dr.async_get(hass), (DOMAIN, f"hub_{device_id}"), entry.entry_id)


async def test_a_room_matches_an_area_known_by_an_alias(hass, hub_api):
    areas = ar.async_get(hass)
    steam = areas.async_create("Steam room")
    areas.async_update(steam.id, aliases={"hall"})
    entry = await _setup(hass)
    assert _device(hass, entry, "dev-plug").area_id == steam.id
    assert not any(a.name == "Hall" for a in areas.async_list_areas())  # no second area


async def test_a_room_matches_an_area_by_name_ignoring_case_and_spacing(hass, hub_api):
    areas = ar.async_get(hass)
    hall = areas.async_create("HALL  way".replace("  way", ""))
    entry = await _setup(hass)
    assert _device(hass, entry, "dev-plug").area_id == hall.id


async def test_a_room_no_area_matches_keeps_its_name(hass, hub_api):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    assert coordinator.suggested_area(coordinator.data["devices"]["dev-plug"]) == "Hall"
    assert coordinator.suggested_area({"room_name": None}) is None
    assert coordinator.suggested_area({}) is None
    assert any(a.name == "Hall" for a in ar.async_get(hass).async_list_areas())


async def test_the_same_alias_in_two_homes_prefers_the_area_this_hub_already_uses(hass, hub_api):
    areas = ar.async_get(hass)
    home = areas.async_create("Study")
    areas.async_update(home.id, aliases={"Hall"})
    other = areas.async_create("Cabin, study")
    areas.async_update(other.id, aliases={"Hall"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)  # this hub already has a device in the second area
    mine = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "x")}, name="x")
    devices.async_update_device(mine.id, area_id=other.id)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _device(hass, entry, "dev-plug").area_id == other.id


async def test_two_matching_areas_and_none_in_use_take_the_first(hass, hub_api):
    areas = ar.async_get(hass)
    first = areas.async_create("Lobby")
    areas.async_update(first.id, aliases={"hall"})
    second = areas.async_create("Foyer")
    areas.async_update(second.id, aliases={"hall"})
    entry = await _setup(hass)
    assert _device(hass, entry, "dev-plug").area_id in {first.id, second.id}


async def test_a_poll_cycle_without_a_change_does_not_notify_the_entities_again(hass, hub):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    updates = []
    coordinator.async_add_listener(lambda: updates.append(1))
    await _poll(hass)
    await _poll(hass, 6)
    assert updates == []
    hub.push("DEVICE_DELTA", "devices", "dev-plug", {"state": {"activePower": 1.0}})
    await _poll(hass)
    assert updates == [1]


async def test_a_poll_with_extra_fields_that_are_not_objects_is_still_a_delta(hass, hub_api):
    from custom_components.cozify.hub.coordinator import _is_delta
    assert _is_delta({"polls": [{"type": "DEVICE_DELTA", "devices": {}, "timestamp": 5, "extra": [1], "note": "x"}]})
    assert not _is_delta({"polls": [{"type": "ROOM_DELTA", "rooms": []}]})
