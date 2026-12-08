"""Adding a hub, its errors, and signing in again."""
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cozify.hub.api import CozifyHubAuthError, CozifyHubConnectionError

from ..common import MockConfigEntry
from .conftest import hub_form, EMAIL, HUB_ID, HUB_IP, HUB_VERSION, entry_data

OTHER_ID = "00000000-0000-0000-0000-000000000002"
STRANGER_ID = "00000000-0000-0000-0000-000000000009"  # a hub behind the same public address, on no one's account here
OTHER_IP = "192.0.2.76"
STRANGER_IP = "192.0.2.77"

DOMAIN = "cozify"


async def _to_hub_ip(hass):
    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": f" {EMAIL} "})
    assert result["step_id"] == "otp"
    assert result["description_placeholders"] == {"email": EMAIL}
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})


async def test_full_flow_creates_the_entry(hass, cloud, hub_api):
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "hub_ip"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Cozify HUB"
    assert result["result"].unique_id == HUB_ID
    assert result["data"] == entry_data(hub_version=HUB_VERSION)
    cloud["request_otp"].assert_awaited_once_with(EMAIL)


@pytest.mark.parametrize(("error", "expected"), [
    (CozifyHubAuthError("refused"), "invalid_email"),
    (CozifyHubConnectionError("down"), "cannot_connect"),
    (RuntimeError("boom"), "unknown"),
])
async def test_email_step_errors(hass, cloud, error, expected):
    cloud["request_otp"].side_effect = error
    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": expected}


@pytest.mark.parametrize(("error", "expected"), [
    (CozifyHubAuthError("wrong code"), "invalid_auth"),
    (CozifyHubConnectionError("down"), "cannot_connect"),
])
async def test_code_step_errors(hass, cloud, error, expected):
    cloud["verify_otp"].side_effect = error
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "otp" and result["errors"] == {"base": expected}


async def test_no_hubs_on_the_account(hass, cloud):
    cloud["get_hub_keys"].return_value = {}
    cloud["get_all_hub_keys"].return_value = {}
    result = await _to_hub_ip(hass)
    assert result["errors"] == {"base": "no_hubs"}


async def test_hub_not_reachable_or_another_hub(hass, cloud):
    result = await _to_hub_ip(hass)
    assert result["description_placeholders"] == {"hub_name": "Cozify HUB"}
    cloud["get_hub_info_local"].return_value = {"reachable": False, "online": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["errors"] == {"base": "hub_not_found"}
    assert result["description_placeholders"] == {"hub_name": "Cozify HUB"}  # also when the form comes back
    cloud["get_hub_info_local"].return_value = {"reachable": True, "hubId": OTHER_ID}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["errors"] == {"base": "wrong_hub"}  # the one hub on the account is the chosen one


async def test_same_hub_again_aborts_and_keeps_the_new_address(hass, cloud, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(hub_host="192.0.2.1"))
    entry.add_to_hass(hass)
    result = await _to_hub_ip(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["hub_host"] == HUB_IP and entry.data["hub_version"] == HUB_VERSION


async def test_reauth_replaces_the_keys(hass, cloud, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID,
                            data=entry_data(cloud_token="old", hub_token="old"))
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data["hub_token"] == "hub-key" and entry.data["cloud_token"] == "cloud-token"
    assert entry.data["hub_version"] == HUB_VERSION  # read from the hub when the reauth started
    # the reauth reloaded the entry: unload it, so its coordinator leaves no timer behind
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_reauth_with_an_account_without_the_hub(hass, cloud):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    cloud["get_hub_keys"].return_value = {"other-hub": "key"}
    cloud["get_all_hub_keys"].return_value = {"other-hub": "key"}
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "hub_not_on_account"


async def test_unexpected_error_signing_in(hass, cloud):
    cloud["verify_otp"].side_effect = RuntimeError("boom")
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "otp" and result["errors"] == {"base": "unknown"}


async def test_reauth_form_keeps_the_stored_address_and_shows_errors(hass, cloud):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["data_schema"]({}) == {"email": EMAIL}  # the stored address is the default
    cloud["request_otp"].side_effect = CozifyHubConnectionError("down")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert result["step_id"] == "reauth_confirm" and result["errors"] == {"base": "cannot_connect"}
    cloud["request_otp"].side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert result["step_id"] == "otp"
    cloud["verify_otp"].side_effect = CozifyHubAuthError("wrong code")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "000000"})
    assert result["step_id"] == "otp" and result["errors"] == {"base": "invalid_auth"}
    assert entry.data["hub_token"] == "hub-key"  # nothing changed by a failed attempt


async def test_hub_that_answers_without_an_id(hass, cloud):
    result = await _to_hub_ip(hass)
    cloud["get_hub_info_local"].return_value = {"reachable": True, "online": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": f" {HUB_IP} "})
    assert result["errors"] == {"base": "not_a_hub"}
    cloud["get_hub_info_local"].assert_awaited_with(HUB_IP)  # the address is trimmed


async def test_hub_listed_only_by_the_older_cloud(hass, aioclient_mock, hub_api):
    """At the HTTP level: the account signs in on cloudapi.cozify.io, whose key list lacks the hub; the hub runs
    1.14.12.20, so its key is on api.cozify.fi, and the entry is made with that key."""
    new, old = "https://cloudapi.cozify.io/ui/0.2", "https://api.cozify.fi/ui/0.2"
    aioclient_mock.post(f"{new}/user/requestlogin", text="")
    aioclient_mock.post(f"{new}/user/emaillogin", text="cloud-token")
    aioclient_mock.get(f"{new}/user/hubkeys", json={"other-hub": "other-key"})
    aioclient_mock.get(f"{old}/user/hubkeys", json={HUB_ID: "hub-key"})
    aioclient_mock.get(f"{new}/hub/lan_ip", json=[])
    aioclient_mock.get(f"{old}/hub/lan_ip", status=500)
    aioclient_mock.get(f"{new}/hub/remote/hub", status=500)
    aioclient_mock.get(f"{old}/hub/remote/hub", status=500)
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"hubId": HUB_ID, "name": "Cozify HUB",
                                                          "version": HUB_VERSION})
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "pick_hub"  # both clouds' hubs are offered
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_id": HUB_ID})
    assert result["step_id"] == "hub_ip"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == entry_data(hub_version=HUB_VERSION)


# ── finding the account's hubs on the network ──

def hub_key(hub_id, hub_name=None):
    """A hub key in the cloud's shape: a JWT whose claims carry the hub's id and name (placeholder signature)."""
    import base64
    import json

    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    claims = {"hub_id": hub_id, "role": 32, **({"hub_name": hub_name} if hub_name else {})}
    return f"{part({'alg': 'HS512', 'hk': 'hk'})}.{part(claims)}.c2lnbmF0dXJl"


NEW, OLD = "https://cloudapi.cozify.io/ui/0.2", "https://api.cozify.fi/ui/0.2"


def account(aioclient_mock, keys, lan_new=(), lan_old=(), hubs=None, relay_new=None, relay_old=None):
    """The cloud at the HTTP level: sign-in on cloudapi.cozify.io, the account's keys there, candidate LAN addresses
    from both clouds, each hub's local /hub (address → its answer), and the relay's /hub/remote/hub on each cloud
    (failing unless given)."""
    aioclient_mock.get(f"{NEW}/hub/remote/hub", **(relay_new or {"status": 500}))
    aioclient_mock.get(f"{OLD}/hub/remote/hub", **(relay_old or {"status": 500}))
    aioclient_mock.post(f"{NEW}/user/requestlogin", text="")
    aioclient_mock.post(f"{NEW}/user/emaillogin", text="cloud-token")
    aioclient_mock.get(f"{NEW}/user/hubkeys", json=keys)
    aioclient_mock.get(f"{OLD}/user/hubkeys", json={})
    aioclient_mock.get(f"{NEW}/hub/lan_ip", json=list(lan_new))
    aioclient_mock.get(f"{OLD}/hub/lan_ip", json=list(lan_old))
    for address, answer in (hubs or {}).items():
        aioclient_mock.get(f"http://{address}:8893/hub", **answer)


def hub(hub_id, name="Cozify HUB"):
    return {"json": {"type": "HUB_META_DATA", "hubId": hub_id, "name": name, "version": HUB_VERSION,
                     "state": "claimed"}}


async def test_two_hubs_offered_by_name_with_the_address_found(hass, aioclient_mock, hub_api):
    keys = {OTHER_ID: hub_key(OTHER_ID, "Cabin"), HUB_ID: hub_key(HUB_ID, "Home")}  # the hub found comes first anyway
    account(aioclient_mock, keys, lan_new=[HUB_IP, None, "not-an-address", STRANGER_IP, OTHER_IP], lan_old=[HUB_IP],
            hubs={HUB_IP: hub(HUB_ID, "Home"), STRANGER_IP: hub(STRANGER_ID, "Neighbour"),
                  OTHER_IP: {"json": {"hubId": {"not": "an id"}}}})  # another service answers there
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "pick_hub"
    options = result["data_schema"].schema["hub_id"].config["options"]
    assert options == [{"value": HUB_ID, "label": f"Home – {HUB_IP}"}, {"value": OTHER_ID, "label": "Cabin"}]
    assert "eyJ" not in str(options)  # never a key
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_id": HUB_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home" and result["result"].unique_id == HUB_ID
    assert result["data"] == entry_data(hub_name="Home", hub_token=keys[HUB_ID], hub_version=HUB_VERSION)
    # the stranger's hub was asked who it is, and was not offered
    assert any(str(call[1]) == f"http://{STRANGER_IP}:8893/hub" for call in aioclient_mock.mock_calls)


async def test_hub_without_an_address_asks_for_it_and_checks_it_is_that_hub(hass, aioclient_mock, hub_api):
    keys = {HUB_ID: hub_key(HUB_ID, "Home"), OTHER_ID: hub_key(OTHER_ID, "Cabin")}
    account(aioclient_mock, keys, lan_new=[HUB_IP], hubs={HUB_IP: hub(HUB_ID, "Home"), OTHER_IP: hub(OTHER_ID)})
    result = await _to_hub_ip(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_id": OTHER_ID})
    assert result["step_id"] == "hub_ip" and result["description_placeholders"] == {"hub_name": "Cabin"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["errors"] == {"base": "wrong_hub"}  # that is the other hub of the account
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": OTHER_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["result"].unique_id == OTHER_ID
    assert result["data"]["hub_host"] == OTHER_IP


async def test_hubs_of_the_same_name_are_told_apart_by_their_id(hass, aioclient_mock):
    account(aioclient_mock, {HUB_ID: hub_key(HUB_ID), OTHER_ID: hub_key(OTHER_ID)})
    result = await _to_hub_ip(hass)
    labels = [o["label"] for o in result["data_schema"].schema["hub_id"].config["options"]]
    assert labels == [f"Cozify HUB ({HUB_ID})", f"Cozify HUB ({OTHER_ID})"]


async def test_the_only_new_hub_found_is_set_up_without_questions(hass, cloud, hub_api):
    cloud["get_lan_addresses"].return_value = [STRANGER_IP, HUB_IP]
    cloud["get_hub_info_local"].side_effect = lambda address, **kw: (
        {"reachable": True, "hubId": STRANGER_ID} if address == STRANGER_IP
        else {"reachable": True, "hubId": HUB_ID, "name": "Cozify HUB", "version": HUB_VERSION})
    result = await _to_hub_ip(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == entry_data(hub_version=HUB_VERSION)


async def test_an_address_found_is_checked_again_before_the_entry(hass, cloud):
    """The hub answered at the address during discovery, but another hub answers there when it is checked."""
    cloud["get_lan_addresses"].return_value = [HUB_IP]
    cloud["get_hub_info_local"].side_effect = [
        {"reachable": True, "hubId": HUB_ID},  # discovery
        {"reachable": True, "hubId": OTHER_ID},  # the check before the entry
    ]
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "hub_ip"


@pytest.mark.parametrize("configured", [
    {"source": config_entries.SOURCE_IGNORE},
    {"disabled_by": config_entries.ConfigEntryDisabler.USER},
    {},
])
async def test_hubs_already_set_up_are_left_out_by_their_id_only(hass, aioclient_mock, configured):
    """An entry (ignored and disabled ones too) leaves out the hub with its hub id. The other hub has the same name
    and the address the entry has, and is still offered: names and addresses do not identify a hub."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, title="Cabin",
                            data=entry_data(hub_name="Cabin", hub_host=OTHER_IP), **configured)
    entry.add_to_hass(hass)
    keys = {HUB_ID: hub_key(HUB_ID, "Cabin"), OTHER_ID: hub_key(OTHER_ID, "Cabin")}
    account(aioclient_mock, keys, lan_new=[HUB_IP], hubs={HUB_IP: hub(HUB_ID, "Cabin")})
    result = await _to_hub_ip(hass)
    if configured.get("source") == config_entries.SOURCE_IGNORE:
        # one hub left and none in use: no list; it was not found on the network, so its address is asked
        assert result["step_id"] == "hub_ip" and result["description_placeholders"] == {"hub_name": "Cabin"}
    else:  # a hub in use: the list, with the address field for that hub
        assert result["step_id"] == "pick_hub"
        options = result["data_schema"].schema["hub_id"].config["options"]
        assert [o["value"] for o in options] == [OTHER_ID]
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_id": OTHER_ID})
        assert result["step_id"] == "hub_ip"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    if configured.get("source") == config_entries.SOURCE_IGNORE:
        assert result["errors"] == {"base": "wrong_hub"}  # an ignored hub answers there, not the one chosen
    else:  # the hub set up answers there: its address changed, and its entry takes the new one
        assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
        assert entry.data["hub_host"] == HUB_IP


async def test_an_entry_of_a_hub_on_another_account_is_left_alone(hass, aioclient_mock):
    """Every hub on the account is set up; the address entered answers with a hub set up from another account."""
    mine = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    theirs = MockConfigEntry(domain=DOMAIN, unique_id=OTHER_ID,
                             data=entry_data(hub_id=OTHER_ID, hub_host="192.0.2.1"))
    mine.add_to_hass(hass)
    theirs.add_to_hass(hass)
    account(aioclient_mock, {HUB_ID: hub_key(HUB_ID)}, hubs={OTHER_IP: hub(OTHER_ID)})
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "hub_ip"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": OTHER_IP})
    assert result["errors"] == {"base": "hub_not_on_account"}
    assert theirs.data["hub_host"] == "192.0.2.1"


async def test_the_hub_list_takes_an_address_for_a_hub_set_up_already(hass, aioclient_mock):
    """New hubs are offered, and the address field beside them updates a hub set up already."""
    third = "00000000-0000-0000-0000-000000000003"
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(hub_host="192.0.2.1"))
    entry.add_to_hass(hass)
    keys = {HUB_ID: hub_key(HUB_ID), OTHER_ID: hub_key(OTHER_ID, "Cabin"), third: hub_key(third, "Shed")}
    account(aioclient_mock, keys, hubs={HUB_IP: hub(HUB_ID)})
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "pick_hub"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "pick_hub" and result["errors"] == {"base": "no_choice"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": f" {HUB_IP} "})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["hub_host"] == HUB_IP


async def test_key_missing_while_a_cloud_did_not_answer(hass, aioclient_mock):
    aioclient_mock.post(f"{NEW}/user/requestlogin", text="")
    aioclient_mock.post(f"{NEW}/user/emaillogin", text="cloud-token")
    aioclient_mock.get(f"{NEW}/user/hubkeys", json={OTHER_ID: hub_key(OTHER_ID)})
    aioclient_mock.get(f"{OLD}/user/hubkeys", status=503)
    aioclient_mock.get(f"{NEW}/hub/lan_ip", json=[])
    aioclient_mock.get(f"{OLD}/hub/lan_ip", json=[])
    aioclient_mock.get(f"http://{STRANGER_IP}:8893/hub", **hub(STRANGER_ID))
    entry = MockConfigEntry(domain=DOMAIN, unique_id=OTHER_ID, data=entry_data(hub_id=OTHER_ID))
    entry.add_to_hass(hass)
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "hub_ip"  # every hub listed is set up
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": STRANGER_IP})
    assert result["errors"] == {"base": "cloud_incomplete"}  # not "not on the account": a list was missing


async def test_hub_reachable_but_not_on_the_account(hass, cloud):
    cloud["get_all_hub_keys"].return_value = {}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    result = await _to_hub_ip(hass)
    cloud["get_hub_info_local"].return_value = {"reachable": True, "hubId": STRANGER_ID}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": STRANGER_IP})
    assert result["errors"] == {"base": "hub_not_on_account"}


async def test_something_else_answers_at_the_address(hass, aioclient_mock):
    account(aioclient_mock, {HUB_ID: hub_key(HUB_ID)}, hubs={HUB_IP: {"text": "<html>router</html>"}})
    result = await _to_hub_ip(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["errors"] == {"base": "not_a_hub"}


async def test_an_ignored_hub_entered_by_address_is_set_up(hass, cloud, hub_api):
    """Home Assistant lets a manual setup take over an ignored entry; the hub is not offered in the list, but its
    address can be entered."""
    MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, source=config_entries.SOURCE_IGNORE).add_to_hass(hass)
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "hub_ip"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["result"].unique_id == HUB_ID


async def test_no_hubs_listed_while_a_cloud_did_not_answer(hass, aioclient_mock):
    aioclient_mock.post(f"{NEW}/user/requestlogin", text="")
    aioclient_mock.post(f"{NEW}/user/emaillogin", text="cloud-token")
    aioclient_mock.get(f"{NEW}/user/hubkeys", json={})
    aioclient_mock.get(f"{OLD}/user/hubkeys", status=503)
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "otp" and result["errors"] == {"base": "cloud_incomplete"}


async def test_the_only_new_hub_is_not_added_unasked_when_a_hub_is_set_up(hass, aioclient_mock, hub_api):
    """The new hub is found, but the user may have come to update the address of the hub set up already."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(hub_host="192.0.2.1"))
    entry.add_to_hass(hass)
    keys = {HUB_ID: hub_key(HUB_ID), OTHER_ID: hub_key(OTHER_ID, "Cabin")}
    account(aioclient_mock, keys, lan_new=[HUB_IP, OTHER_IP], hubs={HUB_IP: hub(HUB_ID), OTHER_IP: hub(OTHER_ID)})
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "pick_hub"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_ip": HUB_IP})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["hub_host"] == HUB_IP


async def test_the_only_hub_is_not_added_unasked_when_a_cloud_did_not_answer(hass, aioclient_mock, hub_api):
    """The other cloud's list is missing: the hub meant may be on it, so the hub found is offered, not added."""
    aioclient_mock.post(f"{NEW}/user/requestlogin", text="")
    aioclient_mock.post(f"{NEW}/user/emaillogin", text="cloud-token")
    aioclient_mock.get(f"{NEW}/user/hubkeys", json={HUB_ID: hub_key(HUB_ID)})
    aioclient_mock.get(f"{OLD}/user/hubkeys", status=503)
    aioclient_mock.get(f"{NEW}/hub/lan_ip", json=[HUB_IP])
    aioclient_mock.get(f"{OLD}/hub/lan_ip", json=[])
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", **hub(HUB_ID))
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "pick_hub"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_id": HUB_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["result"].unique_id == HUB_ID


async def test_the_same_code_again_after_a_cloud_failure_reuses_the_session(hass, cloud, hub_api):
    """The code was accepted, then the hub list failed: sending the same code again does not sign in again."""
    cloud["get_hub_keys"].side_effect = [CozifyHubConnectionError("down"), {HUB_ID: "hub-key"}]
    result = await _to_hub_ip(hass)
    assert result["step_id"] == "otp" and result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "123456"})
    assert result["step_id"] == "hub_ip"
    cloud["verify_otp"].assert_awaited_once()


async def test_a_new_code_signs_in_again(hass, cloud):
    cloud["get_all_hub_keys"].return_value = {}
    cloud["get_hub_keys"].return_value = {}
    result = await _to_hub_ip(hass)
    assert result["errors"] == {"base": "no_hubs"}
    await hass.config_entries.flow.async_configure(result["flow_id"], {"otp": "654321"})
    assert cloud["verify_otp"].await_count == 2
