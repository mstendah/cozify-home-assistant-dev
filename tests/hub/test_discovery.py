"""A Cozify HUB found on the network: over mDNS (_cozify._tcp) or DHCP, identified by its own /hub on both paths,
then the sign-in with it chosen. A hub that is set up follows its new address, and a Cozify HAN is still found the
way it was."""
import asyncio
import json
from ipaddress import ip_address
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from custom_components.cozify.const import KIND, KIND_HAN
from custom_components.cozify.han.const import DOMAIN
from custom_components.cozify.hub.api import hub_mac
from custom_components.cozify.hub.config_flow import HubFlow

from ..common import MockConfigEntry
from .conftest import EMAIL, HUB_ID, HUB_IP, HUB_VERSION, entry_data

OTHER_ID = "00000000-0000-0000-0000-000000000002"
NEW_IP = "192.0.2.80"
HUB_INFO = {"reachable": True, "online": True, "hubId": HUB_ID, "name": "Home hub", "version": HUB_VERSION}

# today's firmware: the static file (key only) or the file written with the hub id
OLD_STYLE = [{"Cozify Hub": None}, {"Cozify Hub": HUB_ID}]
# the HAN's style, expected from later firmware
NEW_STYLE = {"vendor": "Cozify", "model": "HUB", "uuid": HUB_ID, "version": HUB_VERSION, "serial": "SN-0000"}


def _zeroconf(properties, host=HUB_IP, port=8893, extra=()):
    addresses = [ip_address(a) for a in (*extra, host)]
    return ZeroconfServiceInfo(
        ip_address=addresses[0], ip_addresses=addresses, port=port, hostname="cozify-hub.local.",
        type="_cozify._tcp.local.", name="cozify-hub._cozify._tcp.local.", properties=properties)


async def _discover(hass, properties, **kw):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf(properties, **kw))


@pytest.fixture
def found(cloud):
    cloud["get_hub_info_local"].return_value = dict(HUB_INFO)
    return cloud


@pytest.mark.parametrize("properties", [*OLD_STYLE, NEW_STYLE, {}], ids=["key", "key=id", "vendor-model", "none"])
async def test_hub_is_discovered(hass, found, properties):
    result = await _discover(hass, properties)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_discovery"
    assert result["description_placeholders"] == {"hub_name": "Home hub", "host": HUB_IP}
    flow = hass.config_entries.flow.async_get(result["flow_id"])
    assert flow["context"]["unique_id"] == HUB_ID
    assert flow["context"]["title_placeholders"] == {"name": "Cozify HUB (Home hub)"}
    found["get_hub_info_local"].assert_awaited_with(HUB_IP)


async def test_the_hub_answering_decides_not_the_txt_value(hass, found):
    found["get_hub_info_local"].return_value = {**HUB_INFO, "hubId": OTHER_ID}
    result = await _discover(hass, {"Cozify Hub": HUB_ID})
    assert hass.config_entries.flow.async_get(result["flow_id"])["context"]["unique_id"] == OTHER_ID


@pytest.mark.parametrize("answer", [{"reachable": False, "online": False}, {"reachable": True, "online": False}])
@pytest.mark.parametrize("properties", [OLD_STYLE[0], NEW_STYLE, {}])
async def test_nothing_answering_as_a_hub_aborts(hass, found, answer, properties):
    found["get_hub_info_local"].return_value = answer
    result = await _discover(hass, properties)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_a_hub"


async def test_an_ipv6_only_announcement_aborts(hass, found):
    result = await _discover(hass, OLD_STYLE[0], host="2001:db8::1")
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_a_hub"
    found["get_hub_info_local"].assert_not_awaited()


async def test_the_ipv4_address_is_used(hass, found):
    result = await _discover(hass, OLD_STYLE[0], extra=("2001:db8::1", "169.254.1.1"))
    assert result["step_id"] == "hub_discovery"
    found["get_hub_info_local"].assert_awaited_with(HUB_IP)


async def test_a_known_hub_follows_its_new_address(hass, found):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(hub_host="192.0.2.1"))
    entry.add_to_hass(hass)
    found["get_hub_info_local"].return_value = dict(HUB_INFO)
    result = await _discover(hass, OLD_STYLE[1], host=NEW_IP)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["hub_host"] == NEW_IP
    found["request_otp"].assert_not_awaited()


async def test_an_ignored_hub_stays_ignored(hass, found):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, source=config_entries.SOURCE_IGNORE, data={})
    entry.add_to_hass(hass)
    result = await _discover(hass, OLD_STYLE[0])
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.source == config_entries.SOURCE_IGNORE and "kind" not in entry.data


async def test_the_discovered_hub_can_be_ignored(hass, found):
    result = await _discover(hass, OLD_STYLE[0])
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_IGNORE}, data={"unique_id": HUB_ID, "title": "Home hub"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN) == []
    result = await _discover(hass, OLD_STYLE[0])
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_full_discovered_flow_creates_the_entry(hass, found, hub_api):
    result = await _discover(hass, OLD_STYLE[0])
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert result["step_id"] == "otp"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home hub" and result["result"].unique_id == HUB_ID
    assert result["data"] == entry_data(hub_name="Home hub", hub_version=HUB_VERSION)
    found["get_lan_addresses"].assert_not_awaited()  # no list, no address step: the hub and address are known
    assert found["get_hub_info_local"].await_count == 2  # identified, then checked again before the entry
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_discovered_hub_not_on_the_account_aborts(hass, found):
    found["get_hub_keys"].return_value = {OTHER_ID: "key"}
    found["get_all_hub_keys"].return_value = {OTHER_ID: "key"}
    result = await _discover(hass, OLD_STYLE[0])
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "hub_not_on_account"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_discovered_hub_moved_meanwhile_asks_its_address(hass, found, hub_api):
    result = await _discover(hass, OLD_STYLE[0])
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    found["get_hub_info_local"].return_value = {"reachable": False, "online": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_ip"
    assert result["description_placeholders"] == {"hub_name": "Home hub"}
    found["get_hub_info_local"].return_value = dict(HUB_INFO)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": NEW_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["data"]["hub_host"] == NEW_IP
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_the_hub_version_picks_the_cloud(hass, found):
    """The discovered hub's version is known before the first cloud call, as in a reauth."""
    with patch("custom_components.cozify.hub.config_flow.CozifyHubAuth", wraps=None) as auth:
        auth.return_value.get_hub_info_local = AsyncMock(return_value=dict(HUB_INFO, version="1.13.0"))
        auth.return_value.request_otp = AsyncMock()
        result = await _discover(hass, NEW_STYLE)
        await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert auth.call_args_list[-1].kwargs["hub_version"] == "1.13.0"


async def test_a_han_announcement_goes_to_the_han(hass, found):
    """The HAN's announcement matches two of the manifest's entries: the HAN's steps, and one flow only."""
    with patch("custom_components.cozify.han.config_flow.async_fetch_han_info",
               AsyncMock(return_value={"uuid": "han-uuid", "hostname": "Cozify-HAN-A01-0000"})):
        data = ZeroconfServiceInfo(
            ip_address=ip_address(HUB_IP), ip_addresses=[ip_address(HUB_IP)], port=80,
            hostname="Cozify-HAN-A01-0000.local.", type="_cozify._tcp.local.",
            name="Cozify-HAN-A01-0000._cozify._tcp.local.", properties={"vendor": "Cozify", "model": "HAN"})
        results = await asyncio.gather(*(hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=data) for _ in range(2)))
    forms = [r for r in results if r["type"] is FlowResultType.FORM]
    assert [r["step_id"] for r in forms] == ["discovery_confirm"]
    assert len(hass.config_entries.flow.async_progress_by_handler(DOMAIN)) == 1
    found["get_hub_info_local"].assert_not_awaited()


def test_hub_flow_has_no_zeroconf_step_of_its_own():
    """Dispatching is the integration's flow's: HubFlow only offers the hub's part."""
    assert not hasattr(HubFlow, "async_step_zeroconf")


# ── DHCP ──

MAC = "00:00:5e:00:53:01"  # a documentation MAC address
# a version 1 UUID, as the hub's ids are: its node field is the hub's MAC address
HUB_V1 = "00000000-0000-1000-8000-00005e005301"
OTHER_V1 = "00000000-0000-1000-8000-00005e005302"
DHCP_IP = "192.0.2.16"
DHCP_NEW_IP = "192.0.2.17"
V1_INFO = {"reachable": True, "online": True, "hubId": HUB_V1, "name": "Home hub", "version": HUB_VERSION}


def _dhcp_info(ip=DHCP_IP, mac=MAC, hostname="Cozify Home Hub"):
    return DhcpServiceInfo(ip=ip, hostname=hostname, macaddress=mac.replace(":", ""))


def _dhcp_entry(hass, hub_id=HUB_V1, host=DHCP_IP, **over):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=hub_id,
                            data=entry_data(**{"hub_id": hub_id, "hub_host": host, **over}))
    entry.add_to_hass(hass)
    return entry


async def _dhcp(hass, info=None):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=info or _dhcp_info())


@pytest.fixture
def found_v1(cloud):
    cloud["get_hub_info_local"].return_value = dict(V1_INFO)
    return cloud


def test_the_manifest_matches_hubs_without_losing_the_han():
    manifest = json.loads((Path(__file__).parents[2] / "custom_components/cozify/manifest.json").read_text())
    assert {"hostname": "cozify-han-*"} in manifest["dhcp"]
    assert {"hostname": "cozify*", "macaddress": "F8DC7A*"} in manifest["dhcp"]
    assert {"registered_devices": True} in manifest["dhcp"]
    assert "_cozify._tcp.local." in manifest["zeroconf"]


def test_a_hub_id_carries_its_mac_address():
    assert hub_mac(HUB_V1) == "00005e005301"
    assert hub_mac("00000000-0000-4000-8000-000000000001") is None and hub_mac(None) is None


async def test_dhcp_a_hub_that_is_set_up_is_recognised_by_its_address_and_its_mac(hass, cloud):
    entry = _dhcp_entry(hass)
    result = await _dhcp(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["hub_host"] == DHCP_IP
    # another address, the same mac: the entry follows the hub
    result = await _dhcp(hass, _dhcp_info(ip=DHCP_NEW_IP))
    assert result["reason"] == "already_configured" and entry.data["hub_host"] == DHCP_NEW_IP
    # no id with a mac, but the address is known: also recognised
    other = _dhcp_entry(hass, hub_id="00000000-0000-4000-8000-000000000003", host="192.0.2.30")
    result = await _dhcp(hass, _dhcp_info(ip="192.0.2.30", mac="00:00:5e:00:53:99"))
    assert result["reason"] == "already_configured" and other.data["hub_host"] == "192.0.2.30"
    cloud["get_hub_info_local"].assert_not_awaited()  # a local entry is matched without asking the hub


async def test_dhcp_a_new_address_reloads_a_running_entry(hass, cloud):
    entry = _dhcp_entry(hass)
    entry.mock_state(hass, config_entries.ConfigEntryState.LOADED)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await _dhcp(hass, _dhcp_info(ip=DHCP_NEW_IP))
    reload.assert_called_once_with(entry.entry_id)


async def test_dhcp_a_hub_reached_through_the_cloud_that_does_not_answer_stays_remote(hass, cloud):
    entry = _dhcp_entry(hass, connection_mode="cloud", hub_host=None)
    cloud["get_hub_info_local"].return_value = {"reachable": False}
    result = await _dhcp(hass)
    assert result["reason"] == "already_configured"
    assert entry.data["hub_host"] is None and entry.data["connection_mode"] == "cloud"


async def test_dhcp_a_hub_reached_through_the_cloud_turns_local_where_it_answers(hass, found_v1):
    entry = _dhcp_entry(hass, connection_mode="cloud", hub_host=None)
    result = await _dhcp(hass)
    assert result["reason"] == "already_configured"
    assert entry.data["hub_host"] == DHCP_IP and entry.data["connection_mode"] == "local"
    found_v1["get_hub_info_local"].assert_awaited_with(DHCP_IP)


async def test_dhcp_another_hub_answering_does_not_turn_a_remote_entry_local(hass, cloud):
    entry = _dhcp_entry(hass, connection_mode="cloud", hub_host=None)
    cloud["get_hub_info_local"].return_value = {**V1_INFO, "hubId": OTHER_V1}
    await _dhcp(hass)
    assert entry.data["connection_mode"] == "cloud" and entry.data["hub_host"] is None


async def test_dhcp_an_ignored_hub_is_not_offered_again(hass, found_v1):
    MockConfigEntry(domain=DOMAIN, unique_id=HUB_V1, source=config_entries.SOURCE_IGNORE, data={}).add_to_hass(hass)
    result = await _dhcp(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    found_v1["get_hub_info_local"].assert_not_awaited()  # matched by the mac in its id, not asked
    # an ignored hub with another id does not stop this one
    other = MockConfigEntry(domain=DOMAIN, unique_id=OTHER_V1, source=config_entries.SOURCE_IGNORE, data={})
    other.add_to_hass(hass)
    found_v1["get_hub_info_local"].return_value = dict(HUB_INFO)
    assert (await _dhcp(hass, _dhcp_info(mac="00:00:5e:00:53:55")))["step_id"] == "hub_discovery"


async def test_dhcp_a_han_entry_of_another_kind_is_left_alone(hass, found_v1):
    han = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, "host": "192.0.2.50"})
    han.add_to_hass(hass)
    result = await _dhcp(hass)
    assert result["step_id"] == "hub_discovery"  # the HAN's entry is not the hub's
    assert han.data["host"] == "192.0.2.50"


async def test_dhcp_something_that_is_not_a_cozify_hub_is_ignored(hass, found_v1):
    result = await _dhcp(hass, _dhcp_info(hostname="printer", mac="00:00:5e:00:53:77"))
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_a_hub"
    result = await _dhcp(hass, DhcpServiceInfo(ip=DHCP_IP, hostname="", macaddress="00005e005377"))
    assert result["reason"] == "not_a_hub"
    found_v1["get_hub_info_local"].assert_not_awaited()
    # the right host name, but nothing answers there as a hub
    found_v1["get_hub_info_local"].return_value = {"reachable": True, "online": False}
    assert (await _dhcp(hass))["reason"] == "not_a_hub"


async def test_a_han_is_still_found_by_its_host_name_or_its_address(hass):
    with patch("custom_components.cozify.han.config_flow.HanFlow.async_step_dhcp",
               AsyncMock(return_value={"type": FlowResultType.ABORT, "reason": "han"})) as han:
        # cozify-han-* is a HAN whatever its MAC address
        await _dhcp(hass, _dhcp_info(hostname="cozify-han-a01-0000", mac="f8:dc:7a:00:00:01"))
        assert han.await_count == 1
        # a HAN that reported under another host name, found at its address
        MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, "host": DHCP_IP}).add_to_hass(hass)
        await _dhcp(hass, _dhcp_info(hostname="meter"))
        assert han.await_count == 2


async def test_dhcp_and_mdns_make_one_discovery_per_hub(hass, found_v1):
    result = await _dhcp(hass)
    assert result["step_id"] == "hub_discovery"
    assert result["description_placeholders"] == {"hub_name": "Home hub", "host": DHCP_IP}
    flow = hass.config_entries.flow.async_get(result["flow_id"])
    assert flow["context"]["unique_id"] == HUB_V1
    again = await _discover(hass, OLD_STYLE[0], host=DHCP_IP)
    assert again["type"] is FlowResultType.ABORT and again["reason"] == "already_in_progress"
    again = await _dhcp(hass)
    assert again["type"] is FlowResultType.ABORT and again["reason"] == "already_in_progress"


async def test_dhcp_a_new_hub_is_set_up_without_a_list(hass, found_v1, hub_api):
    _dhcp_entry(hass, hub_id=OTHER_V1, host="192.0.2.20")  # another hub is set up already
    result = await _dhcp(hass)
    # the account of the hub set up already is offered first; another e-mail address is taken too
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_discovery_account"
    assert result["description_placeholders"] == {"hub_name": "Home hub", "host": DHCP_IP}

    found_v1["get_hub_keys"].return_value = {OTHER_V1: "k1", HUB_V1: "k2"}
    found_v1["get_all_hub_keys"].return_value = {OTHER_V1: "k1", HUB_V1: "k2"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert result["step_id"] == "otp"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.CREATE_ENTRY  # no list of hubs: the one seen on the network was taken
    assert result["result"].unique_id == HUB_V1 and result["data"]["hub_host"] == DHCP_IP
    found_v1["get_lan_addresses"].assert_not_awaited()
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_dhcp_a_discovered_hub_that_stops_answering_asks_for_its_address(hass, found_v1):
    result = await _dhcp(hass)
    found_v1["get_hub_keys"].return_value = found_v1["get_all_hub_keys"].return_value = {HUB_V1: "k2"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    found_v1["get_hub_info_local"].return_value = {"reachable": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["step_id"] == "hub_ip"


async def test_dhcp_a_discovered_hub_that_is_not_on_the_account_aborts(hass, found_v1):
    result = await _dhcp(hass)  # the account has only the hub with the id ending 1
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "hub_not_on_account"
