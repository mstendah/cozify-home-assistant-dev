"""Local first, the cloud relay as the fallback: the relay's answers, the remote choice in the flow, the switch back
to local, the Connection sensor and the repair issues of a refused relay (placeholder data only)."""
from datetime import timedelta
from ipaddress import ip_address
import json
import logging
from pathlib import Path

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util import dt as dt_util

from custom_components.cozify.hub.api import (
    CozifyHubApi,
    CozifyHubAuth,
    CozifyHubAuthError,
    CozifyHubConnectionError,
    CozifyHubOffline,
    CozifyHubRemoteNotAllowed,
    CozifyHubRemoteRefused,
)
from custom_components.cozify.hub.connection import REMOTE_REFUSED_FIRST, REMOTE_REFUSED_MAX

from ..common import MockConfigEntry, async_fire_time_changed
from custom_components.cozify.hub import api as hub_api_module, connection
from .conftest import EMAIL, HUB_ID, HUB_IP, HUB_VERSION, HubHttp, entry_data
from .test_config_flow import NEW, OLD, account, hub_key

DOMAIN = "cozify"
OTHER_ID = "00000000-0000-0000-0000-000000000002"
REMOTE_INFO = {"hubId": HUB_ID, "name": "Home hub", "version": HUB_VERSION}
NOT_CONNECTED = {"status": 400, "text": "Hub 00000000 is not presently connected"}
CONNECTION = "sensor.cozify_hub_connection"


@pytest.fixture
async def session(hass, aioclient_mock):
    session = aioclient_mock.create_session(hass.loop)
    yield session
    await session.close()


def cloud_api(session, **kw):
    return CozifyHubApi(session, hub_token="hub-key", connection_mode="cloud", cloud_token="cloud-token", **kw)


# ── the relay's answers ──

@pytest.mark.parametrize(("answer", "error"), [
    ({"status": 402}, CozifyHubRemoteNotAllowed),
    ({"status": 403}, CozifyHubRemoteRefused),
    (NOT_CONNECTED, CozifyHubOffline),
    ({"status": 408}, CozifyHubOffline),
    ({"status": 401}, CozifyHubAuthError),
    ({"status": 400, "text": "bad request"}, CozifyHubConnectionError),
])
async def test_relay_answers_are_told_apart(session, aioclient_mock, answer, error):
    for cloud in (NEW, OLD):  # "not connected" is asked of the other cloud too
        aioclient_mock.get(f"{cloud}/hub/remote/cc/1.14/devices", **answer)
        aioclient_mock.get(f"{cloud}/hub/remote/hub", **answer)
    with pytest.raises(error):
        await cloud_api(session).get_devices()
    with pytest.raises(error):
        await cloud_api(session).get_hub_info()


def test_a_refusal_is_not_a_connection_error():
    """A refused relay is not retried as an unreachable hub, and 402 is a kind of refusal."""
    assert not issubclass(CozifyHubRemoteRefused, CozifyHubConnectionError)
    assert issubclass(CozifyHubRemoteNotAllowed, CozifyHubRemoteRefused)
    assert (CozifyHubRemoteNotAllowed.reason, CozifyHubRemoteRefused.reason) == ("remote_not_allowed", "remote_refused")


async def test_local_403_still_asks_to_sign_in_again(session, aioclient_mock):
    aioclient_mock.get(f"http://{HUB_IP}:8893/cc/1.14/devices", status=403)
    api = CozifyHubApi(session, hub_token="hub-key", hub_host=HUB_IP)
    with pytest.raises(CozifyHubAuthError):
        await api.get_devices()


async def test_the_relay_probe_asks_both_clouds(session, aioclient_mock):
    aioclient_mock.get(f"{NEW}/hub/remote/hub", **NOT_CONNECTED)
    aioclient_mock.get(f"{OLD}/hub/remote/hub", json={**REMOTE_INFO, "version": "1.14.12.20"})
    cloud, info = await CozifyHubAuth(session).get_hub_info_remote("cloud-token", "hub-key")
    assert cloud == OLD and info["hubId"] == HUB_ID and info["version"] == "1.14.12.20"
    for call in aioclient_mock.mock_calls:
        assert (call[3]["Authorization"], call[3]["X-Hub-Key"]) == ("cloud-token", "hub-key")


@pytest.mark.parametrize(("new", "old", "error"), [
    (NOT_CONNECTED, {"status": 402}, CozifyHubRemoteNotAllowed),
    ({"status": 403}, NOT_CONNECTED, CozifyHubRemoteRefused),
    ({"status": 402}, {"status": 403}, CozifyHubRemoteNotAllowed),
    (NOT_CONNECTED, {"status": 408}, CozifyHubOffline),
    ({"exc": TimeoutError()}, {"exc": aiohttp.ClientError()}, CozifyHubOffline),
    ({"status": 500}, {"json": {"not": "a hub"}}, CozifyHubConnectionError),
])
async def test_the_relay_probe_raises_the_most_telling_refusal(session, aioclient_mock, new, old, error):
    aioclient_mock.get(f"{NEW}/hub/remote/hub", **new)
    aioclient_mock.get(f"{OLD}/hub/remote/hub", **old)
    with pytest.raises(error):
        await CozifyHubAuth(session).get_hub_info_remote("cloud-token", "hub-key")


async def test_the_search_logs_what_each_cloud_and_candidate_gave(session, aioclient_mock, caplog):
    aioclient_mock.get(f"{NEW}/hub/lan_ip", status=401)  # One with a user's token
    aioclient_mock.get(f"{OLD}/hub/lan_ip", json=["192.0.2.10", "192.0.2.11", "192.0.2.12"])
    aioclient_mock.get("http://192.0.2.10:8893/hub", json={"hubId": HUB_ID})
    aioclient_mock.get("http://192.0.2.11:8893/hub", text="<html>")
    aioclient_mock.get("http://192.0.2.12:8893/hub", exc=TimeoutError())
    with caplog.at_level(logging.DEBUG, logger="custom_components.cozify.hub"):
        found = await CozifyHubAuth(session).find_hubs("secret-cloud-token")
    assert found == {HUB_ID: ("192.0.2.10", {"online": True, "reachable": True, "hubId": HUB_ID})}
    log = caplog.text
    assert f"LAN addresses from {NEW}: none (401)" in log
    assert f"LAN addresses from {OLD}: 3 candidate(s)" in log
    assert f"Candidate 192.0.2.10: hub {HUB_ID}" in log
    assert "Candidate 192.0.2.11: not a hub (something else answers)" in log
    assert "Candidate 192.0.2.12: not a hub (no answer)" in log
    assert "secret-cloud-token" not in log


# ── the flow: not found on this network ──

async def _signed_in(hass):
    from .conftest import hub_form

    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})


async def _unload(hass, result):
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_relay_reaches_the_hub_and_the_user_picks_remote(hass, cloud, hub_api):
    cloud["get_hub_info_remote"].side_effect = None
    cloud["get_hub_info_remote"].return_value = (NEW, dict(REMOTE_INFO))
    result = await _signed_in(hass)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "hub_remote"
    assert result["menu_options"] == ["hub_remote_use", "hub_ip"]
    assert result["description_placeholders"] == {"hub_name": "Home hub"}
    cloud["get_hub_info_remote"].assert_awaited_once_with("cloud-token", "hub-key")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "hub_remote_use"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == entry_data(connection_mode="cloud", hub_host=None, hub_name="Home hub",
                                        hub_version=HUB_VERSION, cloud_url=NEW)
    await _unload(hass, result)


async def test_relay_reaches_the_hub_and_the_user_enters_the_address(hass, cloud, hub_api):
    cloud["get_hub_info_remote"].side_effect = None
    cloud["get_hub_info_remote"].return_value = (NEW, dict(REMOTE_INFO))
    result = await _signed_in(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "hub_ip"})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_ip" and not result["errors"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == entry_data(hub_version=HUB_VERSION)
    await _unload(hass, result)


@pytest.mark.parametrize(("error", "expected"), [
    (CozifyHubRemoteNotAllowed("402"), "remote_not_allowed"),
    (CozifyHubOffline("400"), "hub_offline"),
    (CozifyHubRemoteRefused("403"), "remote_refused"),
])
async def test_relay_refused_still_asks_the_address_saying_why(hass, cloud, hub_api, error, expected):
    cloud["get_hub_info_remote"].side_effect = error
    result = await _signed_in(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_ip"
    assert result["errors"] == {"base": expected}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["data"]["connection_mode"] == "local"
    await _unload(hass, result)


async def test_relay_answering_for_another_hub_is_not_offered(hass, cloud):
    cloud["get_hub_info_remote"].side_effect = None
    cloud["get_hub_info_remote"].return_value = (NEW, {**REMOTE_INFO, "hubId": OTHER_ID})
    result = await _signed_in(hass)
    assert result["step_id"] == "hub_ip" and not result["errors"]


async def test_a_hub_found_on_the_network_never_asks_the_relay(hass, cloud, hub_api):
    cloud["get_lan_addresses"].return_value = [HUB_IP]
    result = await _signed_in(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["data"]["connection_mode"] == "local"
    cloud["get_hub_info_remote"].assert_not_awaited()
    await _unload(hass, result)


async def test_the_discovered_path_stays_local(hass, cloud, hub_api):
    """Found over mDNS and gone before the entry: the address is asked, the relay is not offered."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf(HUB_IP))
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    cloud["get_hub_info_local"].return_value = {"reachable": False, "online": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["step_id"] == "hub_ip"
    cloud["get_hub_info_remote"].assert_not_awaited()


async def test_remote_through_the_older_cloud_polls_that_cloud(hass, aioclient_mock):
    """At the HTTP level: the hub answers through api.cozify.fi only; the entry keeps the version from the relay,
    and the version sends the polls there."""
    old_version = "1.14.12.20"
    account(aioclient_mock, {HUB_ID: hub_key(HUB_ID, "Home hub")}, relay_new=NOT_CONNECTED,
            relay_old={"json": {**REMOTE_INFO, "version": old_version}})
    hub_http = HubHttp(aioclient_mock, base=f"{OLD}/hub/remote/cc/1.14", version=old_version)
    result = await _signed_in(hass)
    assert result["step_id"] == "hub_remote"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "hub_remote_use"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["hub_version"] == old_version and result["data"]["hub_host"] is None
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    headers = hub_http.calls("get", "hub/poll")[0][3]  # the delta poll, through the relay
    assert (headers["Authorization"], headers["X-Hub-Key"]) == ("cloud-token", hub_key(HUB_ID, "Home hub"))
    assert hass.states.get("sensor.home_hub_connection").state == "remote"
    await _unload(hass, result)


# ── at run time: back to local as soon as the hub is found ──

def _zeroconf(host):
    return ZeroconfServiceInfo(
        ip_address=ip_address(host), ip_addresses=[ip_address(host)], port=8893, hostname="cozify-hub.local.",
        type="_cozify._tcp.local.", name="cozify-hub._cozify._tcp.local.", properties={"Cozify Hub": None})


def _remote_entry(**over):
    return MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID,
                           data=entry_data(connection_mode="cloud", hub_host=None, **over))


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_a_remote_entry_found_at_start_starts_local(hass, cloud, hub_api):
    cloud["get_lan_addresses"].return_value = ["192.0.2.10", HUB_IP]
    cloud["get_hub_info_local"].side_effect = lambda host, **kw: (
        {"reachable": True, "online": True, "hubId": HUB_ID, "version": HUB_VERSION} if host == HUB_IP
        else {"reachable": False, "online": False})
    entry = _remote_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert (entry.data["connection_mode"], entry.data["hub_host"]) == ("local", HUB_IP)
    assert hass.states.get(CONNECTION).state == "local"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_remote_entry_turns_local_when_the_periodic_search_finds_the_hub(hass, cloud, hub_api):
    entry = _remote_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(CONNECTION).state == "remote"
    assert cloud["get_lan_addresses"].await_count == 1  # at start
    cloud["get_lan_addresses"].return_value = [HUB_IP]
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=11))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (entry.data["connection_mode"], entry.data["hub_host"]) == ("local", HUB_IP)
    assert entry.state is ConfigEntryState.LOADED  # reloaded, now local
    assert hass.states.get(CONNECTION).state == "local"
    calls = cloud["get_lan_addresses"].await_count
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=25))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert cloud["get_lan_addresses"].await_count == calls  # a local entry does not search
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_remote_entry_turns_local_when_the_hub_announces_itself(hass, cloud, hub_api):
    entry = _remote_entry()
    await _setup(hass, entry)
    assert hass.states.get(CONNECTION).state == "remote"
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf(HUB_IP))
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert (entry.data["connection_mode"], entry.data["hub_host"]) == ("local", HUB_IP)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(CONNECTION).state == "local"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_address_entered_for_a_remote_entry_turns_it_local(hass, cloud, hub_api):
    entry = _remote_entry()
    entry.add_to_hass(hass)
    result = await _signed_in(hass)  # every hub on the account set up: the address is asked
    assert result["step_id"] == "hub_ip"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert (entry.data["connection_mode"], entry.data["hub_host"]) == ("local", HUB_IP)


async def test_a_local_entry_that_stops_answering_stays_local(hass, cloud, hub_api):
    """No silent move to the relay: the entities go unavailable and the address comes from mDNS or the user."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    hub_api["get_devices"].side_effect = CozifyHubConnectionError("down")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(CONNECTION).state == "offline"
    assert hass.states.get("light.hall_ceiling").state == "unavailable"
    assert entry.data["connection_mode"] == "local"
    cloud["get_hub_info_remote"].assert_not_awaited()
    cloud["get_lan_addresses"].assert_not_awaited()
    assert await hass.config_entries.async_unload(entry.entry_id)


# ── the Connection sensor ──

async def test_the_connection_sensor(hass, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    state = hass.states.get(CONNECTION)
    assert state.state == "local"
    assert state.attributes["options"] == ["local", "remote", "offline"]
    assert state.attributes["device_class"] == "enum"
    reg = er.async_get(hass).async_get(CONNECTION)
    assert reg.unique_id == f"hub_{HUB_ID}_connection" and reg.entity_category is EntityCategory.DIAGNOSTIC
    assert reg.translation_key == "connection"
    hub_api["get_devices"].side_effect = CozifyHubConnectionError("down")
    await entry.runtime_data.async_refresh()
    assert hass.states.get(CONNECTION).state == "offline"
    hub_api["get_devices"].side_effect = None
    await entry.runtime_data.async_refresh()
    assert hass.states.get(CONNECTION).state == "local"
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_the_connection_states_have_icons_and_names():
    base = Path(__file__).parent.parent.parent / "custom_components" / "cozify"
    icons = json.loads((base / "icons.json").read_text(encoding="utf-8"))["entity"]["sensor"]["connection"]
    assert icons["state"] == {"local": "mdi:lan-connect", "remote": "mdi:cloud-outline", "offline": "mdi:lan-disconnect"}
    for lang in ("en", "fi", "sv"):
        names = json.loads((base / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
        assert set(names["entity"]["sensor"]["connection"]["state"]) == {"local", "remote", "offline"}, lang


# ── the relay refuses: a repair issue and a backoff ──

def _issue(hass, reason, entry):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"{reason}_{entry.entry_id}")


async def test_402_at_start_is_a_repair_issue_and_setup_waits(hass, cloud, hub_api):
    hub_api["get_devices"].side_effect = CozifyHubRemoteNotAllowed("402")
    entry = _remote_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY  # retried by Home Assistant, at most every 10 min
    issue = _issue(hass, "remote_not_allowed", entry)
    assert issue is not None and issue.translation_key == "remote_not_allowed"
    assert issue.translation_placeholders == {"hub_name": "Cozify HUB"} and not issue.is_fixable


async def test_a_refusal_at_run_time_backs_off_and_clears(hass, cloud, hub_api):
    entry = _remote_entry()
    await _setup(hass, entry)
    coordinator = entry.runtime_data
    assert coordinator.update_interval == timedelta(seconds=5)  # the delta poll through the cloud
    hub_api["get_devices"].side_effect = CozifyHubRemoteNotAllowed("402")
    await coordinator.async_refresh()
    assert _issue(hass, "remote_not_allowed", entry) is not None
    assert coordinator.update_interval == REMOTE_REFUSED_FIRST
    assert hass.states.get(CONNECTION).state == "offline"
    hub_api["get_devices"].side_effect = CozifyHubRemoteRefused("403")
    await coordinator.async_refresh()
    assert coordinator.update_interval == REMOTE_REFUSED_FIRST * 2
    assert _issue(hass, "remote_refused", entry) is not None and _issue(hass, "remote_not_allowed", entry) is None
    for _ in range(60):  # refused for days: the wait stays at its longest
        await coordinator.async_refresh()
    assert coordinator.update_interval == REMOTE_REFUSED_MAX
    hub_api["get_devices"].side_effect = None
    await coordinator.async_refresh()
    assert coordinator.update_interval == timedelta(seconds=5)  # the delta poll through the cloud
    assert _issue(hass, "remote_refused", entry) is None
    assert hass.states.get(CONNECTION).state == "remote"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_turning_local_clears_the_relay_issue(hass, cloud, hub_api):
    hub_api["get_devices"].side_effect = CozifyHubRemoteNotAllowed("402")
    entry = _remote_entry()
    await _setup(hass, entry)
    assert _issue(hass, "remote_not_allowed", entry) is not None
    hub_api["get_devices"].side_effect = None
    cloud["get_lan_addresses"].return_value = [HUB_IP]
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED and entry.data["connection_mode"] == "local"
    assert _issue(hass, "remote_not_allowed", entry) is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_refusal_at_start_clears_when_the_relay_answers_again(hass, cloud, hub_api, freezer):
    """Refused at the first setup, answering at the retry after the wait while still remote: the issue goes."""
    hub_api["get_devices"].side_effect = CozifyHubRemoteNotAllowed("402")
    entry = _remote_entry()
    await _setup(hass, entry)
    assert _issue(hass, "remote_not_allowed", entry) is not None
    hub_api["get_devices"].side_effect = None
    await _retry_after(hass, freezer, timedelta(minutes=11))
    assert entry.state is ConfigEntryState.LOADED and entry.data["connection_mode"] == "cloud"
    assert _issue(hass, "remote_not_allowed", entry) is None
    assert hass.states.get(CONNECTION).state == "remote"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_removing_a_waiting_entry_leaves_no_issue(hass, cloud, hub_api):
    hub_api["get_devices"].side_effect = CozifyHubRemoteRefused("403")
    entry = _remote_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY and _issue(hass, "remote_refused", entry) is not None
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, "remote_refused", entry) is None


async def _retry_after(hass, freezer, wait):
    """Let time pass so that Home Assistant's setup retry (and anything else due) runs."""
    freezer.tick(wait)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup_retries_honour_the_refusal_backoff(hass, cloud, hub_api, freezer):
    """The refusals count across setup retries (each makes a new coordinator): 10, 20, 40 min, then 1 h. A retry
    before the wait is over looks for the hub locally but does not ask the relay."""
    hub_api["get_devices"].side_effect = CozifyHubRemoteRefused("403")
    entry = _remote_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    relay_calls = hub_api["get_devices"].await_count
    for minutes in (10, 20, 40, 60, 60):
        refusal = connection.async_refusal(hass, entry)
        assert refusal.not_before - dt_util.utcnow() == timedelta(minutes=minutes)
        searches = cloud["get_lan_addresses"].await_count
        # Home Assistant's own retries before the wait is over (before 2026.12 every 5 s … 10 min)
        await _retry_after(hass, freezer, timedelta(minutes=minutes) - timedelta(seconds=30))
        assert hub_api["get_devices"].await_count == relay_calls  # the relay is not asked
        assert entry.state is ConfigEntryState.SETUP_RETRY
        await _retry_after(hass, freezer, timedelta(seconds=31))
        if hub_api["get_devices"].await_count == relay_calls:  # the next retry falls after the wait
            await _retry_after(hass, freezer, timedelta(minutes=10))
        assert hub_api["get_devices"].await_count == relay_calls + 1  # asked once more, and refused again
        assert cloud["get_lan_addresses"].await_count > searches  # every retry looked for the hub locally
        relay_calls = hub_api["get_devices"].await_count
    assert connection.async_refusal(hass, entry).count == 6
    await hass.config_entries.async_remove(entry.entry_id)


def test_setup_waits_with_retry_after_where_home_assistant_takes_it(hass):
    refusal = connection.Refusal("remote_not_allowed", 1, dt_util.utcnow() + timedelta(minutes=10))
    err = connection.remote_not_ready(refusal)
    if connection.RETRY_AFTER_HONOURED:  # Home Assistant 2026.12 and later
        assert 590 < err.retry_after <= 600
    assert "asking again in 10 min" in str(err)


def test_the_refusal_waits():
    assert [connection.refusal_wait(n) for n in (1, 2, 3, 4, 5, 100)] == [
        timedelta(minutes=10), timedelta(minutes=20), timedelta(minutes=40), timedelta(hours=1), timedelta(hours=1),
        timedelta(hours=1)]


async def test_a_user_reload_of_a_waiting_entry(hass, cloud, hub_api):
    hub_api["get_devices"].side_effect = CozifyHubRemoteNotAllowed("402")
    entry = _remote_entry()
    await _setup(hass, entry)
    hub_api["get_devices"].side_effect = None
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    if connection.RETRY_AFTER_HONOURED:  # Home Assistant 2026.12 and later: a reload asks at once
        assert entry.state is ConfigEntryState.LOADED
        assert await hass.config_entries.async_unload(entry.entry_id)
    else:  # before: the wait holds until it is over
        assert entry.state is ConfigEntryState.SETUP_RETRY
        await hass.config_entries.async_remove(entry.entry_id)


# ── which cloud the relay goes to ──

async def test_the_cloud_that_answered_is_used_without_a_version(session, aioclient_mock):
    aioclient_mock.get(f"{OLD}/hub/remote/cc/1.14/devices", json={"d": {}})
    api = cloud_api(session, cloud_url=OLD)
    assert await api.get_devices() == {"d": {}} and api.cloud_url == OLD


async def test_an_unknown_cloud_address_is_not_taken(session, aioclient_mock):
    assert cloud_api(session, cloud_url="https://example.com/ui/0.2").cloud_url == NEW
    assert cloud_api(session, cloud_url=OLD, hub_version="1.15.0.1").cloud_url == OLD  # the observed one wins


@pytest.mark.parametrize(("pinned", "version", "answers_on"), [
    (None, None, OLD),  # an entry made before the cloud was kept: the version-derived cloud says not connected
    (OLD, "1.14.12.20", NEW),  # the hub moved to the newer cloud with its firmware
])
async def test_not_connected_tries_the_other_cloud_and_keeps_it(session, aioclient_mock, pinned, version, answers_on):
    other = NEW if answers_on == OLD else OLD
    aioclient_mock.get(f"{other}/hub/remote/cc/1.14/devices", **NOT_CONNECTED)
    aioclient_mock.get(f"{answers_on}/hub/remote/cc/1.14/devices", json={"d": {}})
    api = cloud_api(session, cloud_url=pinned, hub_version=version)
    assert await api.get_devices() == {"d": {}}
    assert api.cloud_url == answers_on
    assert await api.get_devices() == {"d": {}}
    assert [str(c[1]).split("/ui/")[0] for c in aioclient_mock.mock_calls] == [
        other.split("/ui/")[0], answers_on.split("/ui/")[0], answers_on.split("/ui/")[0]]


async def test_offline_on_both_clouds_stays_on_the_first(session, aioclient_mock):
    for cloud in (NEW, OLD):
        aioclient_mock.get(f"{cloud}/hub/remote/cc/1.14/devices", **NOT_CONNECTED)
    api = cloud_api(session, cloud_url=OLD)
    with pytest.raises(CozifyHubOffline):
        await api.get_devices()
    assert api.cloud_url == OLD


async def test_the_entry_keeps_the_cloud_that_answers(hass, aioclient_mock):
    """An entry without the field (made by an earlier release) learns its cloud on the first answer."""
    for cloud in (NEW, OLD):
        aioclient_mock.get(f"{cloud}/hub/lan_ip", json=[])
    aioclient_mock.get(f"{NEW}/hub/remote/hub", **NOT_CONNECTED)
    aioclient_mock.get(f"{NEW}/hub/remote/cc/1.14/devices", **NOT_CONNECTED)
    HubHttp(aioclient_mock, base=f"{OLD}/hub/remote/cc/1.14", version="1.14.12.20")
    entry = _remote_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["cloud_url"] == OLD
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_the_probe_does_not_wait_for_a_silent_cloud(session, aioclient_mock):
    """One cloud answers at once, the other never: the answer comes back at once and the other request ends."""
    import asyncio

    from ..common import AiohttpClientMockResponse

    never = asyncio.Event()
    cancelled = []

    async def silent(method, url, data):
        try:
            await never.wait()
        except asyncio.CancelledError:
            cancelled.append(url)
            raise
        return AiohttpClientMockResponse(method, url, status=500)

    aioclient_mock.get(f"{NEW}/hub/remote/hub", json=dict(REMOTE_INFO))
    aioclient_mock.get(f"{OLD}/hub/remote/hub", side_effect=silent)
    async with asyncio.timeout(1):
        cloud, info = await CozifyHubAuth(session).get_hub_info_remote("cloud-token", "hub-key")
    assert cloud == NEW and info["hubId"] == HUB_ID
    assert len(cancelled) == 1


# ── many candidates ──

class _Lan:
    """Candidate addresses behind a shared public address: most never answer, a few are hubs."""

    def __init__(self, hubs, delay=0.0, stale=3600):
        self.hubs, self.delay, self.stale = hubs, delay, stale
        self.asked, self.running, self.most = [], 0, 0

    async def __call__(self, address, timeout=None):
        import asyncio

        self.asked.append(address)
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            if address in self.hubs:
                await asyncio.sleep(self.delay)
                return {"reachable": True, "online": True, "hubId": self.hubs[address]}
            await asyncio.sleep(self.stale)  # a stale row: nothing there until the probe's timeout
            return {"reachable": False, "online": False}
        finally:
            self.running -= 1


CANDIDATES = [f"198.51.100.{i}" for i in range(249)]  # as many as one shared public address gave


@pytest.fixture
def many(monkeypatch):
    monkeypatch.setattr(CozifyHubAuth, "_search_resume", {})

    def setup(hubs, deadline=0.3, delay=0.0, stale=3600):
        lan = _Lan(hubs, delay, stale)
        monkeypatch.setattr(CozifyHubAuth, "get_lan_addresses", AsyncMockList(CANDIDATES))
        monkeypatch.setattr(CozifyHubAuth, "get_hub_info_local", lambda self, address, timeout=None: lan(address))
        monkeypatch.setattr(hub_api_module, "SEARCH_DEADLINE_S", deadline)
        return lan
    return setup


def AsyncMockList(value):
    from unittest.mock import AsyncMock
    return AsyncMock(return_value=list(value))


async def test_many_candidates_are_asked_at_once_newest_first_and_stop_at_the_hub(hass, many):
    """As at an office: about 250 rows, oldest first, the live hubs nearly all at the end."""
    import asyncio

    hubs = {CANDIDATES[i]: OTHER_ID for i in (93, 162, *range(203, 230))}
    hubs[CANDIDATES[235]] = HUB_ID
    lan = many(hubs, deadline=5, delay=0.05)
    loop = asyncio.get_running_loop()
    began = loop.time()
    found = await CozifyHubAuth(None).find_hubs("cloud-token", wanted={HUB_ID})
    assert loop.time() - began < 1  # the hub answered: no wait for the stale rows
    assert found[HUB_ID][0] == CANDIDATES[235]
    assert lan.asked[0] == CANDIDATES[-1]  # newest first
    assert lan.most == len(CANDIDATES) <= hub_api_module.SEARCH_CONCURRENCY  # all at once
    assert lan.running == 0  # the rest were cancelled


async def test_a_search_that_hits_the_deadline_resumes_where_it_stopped(hass, many, monkeypatch):
    import asyncio

    monkeypatch.setattr(hub_api_module, "SEARCH_CONCURRENCY", 10)
    lan = many({CANDIDATES[0]: HUB_ID}, deadline=0.2)  # the oldest row, and every other row silent
    async with asyncio.timeout(1):
        assert await CozifyHubAuth(None).find_hubs("cloud-token", wanted={HUB_ID}) == {}
    assert lan.asked == CANDIDATES[::-1][:10] and lan.running == 0
    lan.asked.clear()
    await CozifyHubAuth(None).find_hubs("cloud-token", wanted={HUB_ID})
    assert lan.asked == CANDIDATES[::-1][10:20]  # not the same prefix again
    lan.asked.clear()
    await CozifyHubAuth(None).find_hubs("cloud-token", wanted={OTHER_ID})  # another hub: from the newest
    assert lan.asked[0] == CANDIDATES[-1]


async def test_without_a_wanted_hub_every_hub_answering_is_kept_the_newest_address(hass, many):
    lan = many({CANDIDATES[3]: HUB_ID, CANDIDATES[5]: OTHER_ID, CANDIDATES[7]: HUB_ID}, deadline=5, stale=0.001)
    found = await CozifyHubAuth(None).find_hubs("cloud-token")
    assert {hub_id: address for hub_id, (address, _) in found.items()} == {
        HUB_ID: CANDIDATES[7], OTHER_ID: CANDIDATES[5]}
    assert len(lan.asked) == len(CANDIDATES)


async def test_overlapping_requests_each_fail_over_on_their_own(session, aioclient_mock):
    """A poll and an action both refused by the old cloud: both go on to the other one, neither fails."""
    import asyncio

    from ..common import AiohttpClientMockResponse

    both_sent = asyncio.Event()
    sent = []

    async def not_connected(method, url, data):  # answers only once both requests are on their way
        sent.append(url)
        if len(sent) == 2:
            both_sent.set()
        await both_sent.wait()
        return AiohttpClientMockResponse(method, url, status=400, text=NOT_CONNECTED["text"])

    aioclient_mock.get(f"{NEW}/hub/remote/cc/1.14/devices", side_effect=not_connected)
    aioclient_mock.put(f"{NEW}/hub/remote/cc/1.14/devices/command", side_effect=not_connected)
    aioclient_mock.get(f"{OLD}/hub/remote/cc/1.14/devices", json={"d": {}})
    aioclient_mock.put(f"{OLD}/hub/remote/cc/1.14/devices/command", json={})
    api = cloud_api(session)
    devices, _ = await asyncio.gather(api.get_devices(), api.turn_on("dev-1"))
    assert devices == {"d": {}} and api.cloud_url == OLD
    assert sum(str(c[1]).startswith(NEW.split("/ui/")[0]) for c in aioclient_mock.mock_calls) == 2
