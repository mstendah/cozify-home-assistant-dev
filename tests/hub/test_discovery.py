"""Finding a hub on the network (DHCP): a new hub gets a card, a hub that is set up follows its new address,
and a Cozify HAN is still found the way it was."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_DHCP, SOURCE_IGNORE
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from custom_components.cozify.const import KIND, KIND_HAN
from custom_components.cozify.hub.api import hub_mac

from ..common import MockConfigEntry
from .conftest import EMAIL, HUB_VERSION, entry_data

DOMAIN = "cozify"
MAC = "00:00:5e:00:53:01"  # a documentation MAC address
# a version 1 UUID, as the hub's ids are: its node field is the hub's MAC address
HUB_V1 = "00000000-0000-1000-8000-00005e005301"
OTHER_V1 = "00000000-0000-1000-8000-00005e005302"
IP = "192.0.2.16"
NEW_IP = "192.0.2.17"


def _info(ip=IP, mac=MAC, hostname="Cozify Home Hub"):
    return DhcpServiceInfo(ip=ip, hostname=hostname, macaddress=mac.replace(":", ""))


def _entry(hass, hub_id=HUB_V1, host=IP, **over):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=hub_id, data=entry_data(**{"hub_id": hub_id, "hub_host": host, **over}))
    entry.add_to_hass(hass)
    return entry


async def _discover(hass, info=None):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=info or _info())


def test_the_manifest_matches_hubs_without_losing_the_han():
    manifest = json.loads((Path(__file__).parents[2] / "custom_components/cozify/manifest.json").read_text())
    assert {"hostname": "cozify-han-*"} in manifest["dhcp"]
    assert {"hostname": "cozify*", "macaddress": "F8DC7A*"} in manifest["dhcp"]
    assert {"registered_devices": True} in manifest["dhcp"]


def test_a_hub_id_carries_its_mac_address():
    assert hub_mac(HUB_V1) == "00005e005301"
    assert hub_mac("00000000-0000-4000-8000-000000000001") is None and hub_mac(None) is None


async def test_a_hub_that_is_set_up_is_recognised_by_its_address_and_its_mac(hass):
    entry = _entry(hass)
    result = await _discover(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["hub_host"] == IP
    # another address, the same mac: the entry follows the hub
    result = await _discover(hass, _info(ip=NEW_IP))
    assert result["reason"] == "already_configured" and entry.data["hub_host"] == NEW_IP
    # no id with a mac, but the address is known: also recognised
    other = _entry(hass, hub_id="00000000-0000-4000-8000-000000000003", host="192.0.2.30")
    result = await _discover(hass, _info(ip="192.0.2.30", mac="00:00:5e:00:53:99"))
    assert result["reason"] == "already_configured" and other.data["hub_host"] == "192.0.2.30"


async def test_a_hub_reached_through_the_cloud_keeps_no_address(hass):
    entry = _entry(hass, connection_mode="cloud", hub_host=None)
    result = await _discover(hass)
    assert result["reason"] == "already_configured" and entry.data["hub_host"] is None


async def test_an_ignored_hub_is_not_offered_again(hass):
    MockConfigEntry(domain=DOMAIN, unique_id=HUB_V1, source=SOURCE_IGNORE, data={}).add_to_hass(hass)
    result = await _discover(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    # an ignored hub with another id does not stop this one
    other = MockConfigEntry(domain=DOMAIN, unique_id=OTHER_V1, source=SOURCE_IGNORE, data={})
    other.add_to_hass(hass)
    assert (await _discover(hass, _info(mac="00:00:5e:00:53:55")))["step_id"] == "hub_discovery_confirm"


async def test_a_han_entry_of_another_kind_is_left_alone(hass):
    han = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, "host": "192.0.2.50"})
    han.add_to_hass(hass)
    result = await _discover(hass)
    assert result["step_id"] == "hub_discovery_confirm"  # the HAN's entry is not the hub's
    assert han.data["host"] == "192.0.2.50"


async def test_something_that_is_not_a_cozify_hub_is_ignored(hass):
    result = await _discover(hass, _info(hostname="printer", mac="00:00:5e:00:53:77"))
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_a_hub"
    result = await _discover(hass, DhcpServiceInfo(ip=IP, hostname="", macaddress="00005e005377"))
    assert result["reason"] == "not_a_hub"


async def test_a_han_is_still_found_by_its_host_name_or_its_address(hass):
    with patch("custom_components.cozify.han.config_flow.HanFlow.async_step_dhcp",
               AsyncMock(return_value={"type": FlowResultType.ABORT, "reason": "han"})) as han:
        # cozify-han-* is a HAN whatever its MAC address
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP}, data=_info(hostname="cozify-han-a01-0000", mac="f8:dc:7a:00:00:01"))
        assert han.await_count == 1
        # a HAN that reported under another host name, found at its address
        MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, "host": IP}).add_to_hass(hass)
        await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=_info(hostname="meter"))
        assert han.await_count == 2


async def test_a_new_hub_gets_one_card_and_is_picked_by_itself(hass, cloud, hub_api):
    _entry(hass, hub_id=OTHER_V1, host="192.0.2.20")  # another hub is set up already
    result = await _discover(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_discovery_confirm"
    assert result["description_placeholders"] == {"name": "Cozify Home Hub", "host": IP}
    again = await _discover(hass)
    assert again["type"] is FlowResultType.ABORT and again["reason"] == "already_in_progress"

    cloud["get_hub_keys"].return_value = {OTHER_V1: "k1", HUB_V1: "k2"}
    cloud["get_all_hub_keys"].return_value = {OTHER_V1: "k1", HUB_V1: "k2"}
    cloud["get_hub_info_local"].return_value = {"reachable": True, "hubId": HUB_V1, "name": "Home hub",
                                                 "version": HUB_VERSION}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "hub"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.CREATE_ENTRY  # no list of hubs: the one seen on the network was taken
    assert result["result"].unique_id == HUB_V1 and result["data"]["hub_host"] == IP
    cloud["get_lan_addresses"].assert_not_awaited()


async def test_a_discovered_hub_that_does_not_answer_asks_for_its_address(hass, cloud):
    result = await _discover(hass)
    cloud["get_hub_keys"].return_value = cloud["get_all_hub_keys"].return_value = {HUB_V1: "k2"}
    cloud["get_hub_info_local"].return_value = {"reachable": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["step_id"] == "hub_ip"


async def test_a_discovered_hub_that_is_not_on_the_account_gives_the_usual_flow(hass, cloud):
    result = await _discover(hass)  # the account has only the hub with the id ending 1
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["step_id"] == "hub_ip"  # nothing was found for the account's own hub: its address is asked
