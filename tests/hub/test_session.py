"""Signing in once: the accounts other hub entries are signed in with are offered when a hub is added, and the
cloud token and hub keys are renewed before they expire (placeholder data only)."""
import base64
from datetime import timedelta
from ipaddress import ip_address
import json

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util import dt as dt_util

from custom_components.cozify.hub.api import CozifyHubAuthError, CozifyHubConnectionError, token_expiry

from ..common import MockConfigEntry, async_fire_time_changed
from .conftest import EMAIL, HUB_ID, HUB_VERSION, entry_data, hub_form

DOMAIN = "cozify"
OTHER_ID = "00000000-0000-0000-0000-000000000002"
OTHER_IP = "192.0.2.76"
OTHER_EMAIL = "other@example.com"


def jwt(days: float | None, **claims) -> str:
    """A token in the cloud's shape (placeholder signature), expiring in so many days."""
    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    if days is not None:
        claims["exp"] = int((dt_util.utcnow() + timedelta(days=days)).timestamp())
    return f"{part({'alg': 'HS512'})}.{part(claims)}.c2lnbmF0dXJl"


def test_token_expiry():
    token = jwt(28)
    assert abs(token_expiry(token) - (dt_util.utcnow() + timedelta(days=28))) < timedelta(seconds=2)
    assert token_expiry(jwt(None)) is None and token_expiry("not-a-jwt") is None and token_expiry(None) is None


# ── adding a hub with an account signed in already ──

def _entry(hass, **over):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=over.get("hub_id", HUB_ID), data=entry_data(**over))
    entry.add_to_hass(hass)
    return entry


def _other_found(cloud):
    cloud["get_hub_keys"].return_value = {HUB_ID: "hub-key", OTHER_ID: "other-key"}
    cloud["get_all_hub_keys"].return_value = {HUB_ID: "hub-key", OTHER_ID: "other-key"}
    cloud["get_lan_addresses"].return_value = [OTHER_IP]
    cloud["get_hub_info_local"].side_effect = lambda host, **kw: (
        {"reachable": True, "online": True, "hubId": OTHER_ID, "name": "Garage", "version": HUB_VERSION})


async def _unload(hass, result):
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_a_signed_in_account_adds_a_hub_without_a_code(hass, cloud, hub_api):
    token = jwt(20)
    _entry(hass, cloud_token=token)
    _other_found(cloud)
    result = await hub_form(hass)
    assert result["step_id"] == "hub_account"
    options = result["data_schema"].schema["account"].config["options"]
    assert options == [{"value": EMAIL, "label": EMAIL}]
    assert token not in str(result)  # never shown
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"account": EMAIL})
    assert result["step_id"] == "pick_hub"  # with a hub set up already the list is shown
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hub_id": OTHER_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["hub_id"] == OTHER_ID and result["data"]["hub_token"] == "other-key"
    assert (result["data"]["email"], result["data"]["cloud_token"]) == (EMAIL, token)
    cloud["get_hub_keys"].assert_awaited_with(token)
    cloud["request_otp"].assert_not_awaited()
    await _unload(hass, result)


async def test_the_newest_token_of_an_account_is_used(hass, cloud, hub_api):
    older, newer = jwt(5), jwt(25)
    _entry(hass, cloud_token=older)
    _entry(hass, hub_id=OTHER_ID, cloud_token=newer)
    cloud["get_hub_keys"].return_value = {}
    cloud["get_all_hub_keys"].return_value = {}
    result = await hub_form(hass)
    await hass.config_entries.flow.async_configure(result["flow_id"], {"account": EMAIL})
    cloud["get_hub_keys"].assert_awaited_with(newer)


async def test_a_refused_sign_in_asks_the_code_for_that_address(hass, cloud):
    _entry(hass, cloud_token=jwt(-1))
    cloud["get_hub_keys"].side_effect = CozifyHubAuthError("expired")
    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"account": EMAIL})
    assert result["step_id"] == "hub" and result["errors"] == {"base": "account_signed_out"}
    assert result["data_schema"]({})["email"] == EMAIL
    cloud["get_hub_keys"].side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL})
    assert result["step_id"] == "otp"
    cloud["request_otp"].assert_awaited_once_with(EMAIL)


async def test_another_account_signs_in_with_a_code(hass, cloud):
    _entry(hass, cloud_token=jwt(20))
    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": f" {OTHER_EMAIL} "})
    assert result["step_id"] == "otp" and result["description_placeholders"] == {"email": OTHER_EMAIL}
    cloud["request_otp"].assert_awaited_once_with(OTHER_EMAIL)


async def test_nothing_chosen(hass, cloud):
    _entry(hass, cloud_token=jwt(20))
    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "hub_account" and result["errors"] == {"base": "no_choice"}


async def test_cloud_down_with_a_signed_in_account(hass, cloud):
    _entry(hass, cloud_token=jwt(20))
    cloud["get_hub_keys"].side_effect = CozifyHubConnectionError("down")
    result = await hub_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"account": EMAIL})
    assert result["step_id"] == "hub_account" and result["errors"] == {"base": "cannot_connect"}


async def test_without_hub_entries_the_email_is_asked(hass, cloud):
    result = await hub_form(hass)
    assert result["step_id"] == "hub"


async def test_a_discovered_hub_offers_the_signed_in_account(hass, cloud, hub_api):
    _entry(hass, cloud_token=jwt(20))
    _other_found(cloud)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF},
        data=ZeroconfServiceInfo(ip_address=ip_address(OTHER_IP), ip_addresses=[ip_address(OTHER_IP)], port=8893,
                                 hostname="cozify-hub.local.", type="_cozify._tcp.local.",
                                 name="cozify-hub._cozify._tcp.local.", properties={"Cozify Hub": None}))
    assert result["step_id"] == "hub_discovery_account"
    assert result["description_placeholders"] == {"hub_name": "Garage", "host": OTHER_IP}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"account": EMAIL})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert (result["data"]["hub_id"], result["data"]["hub_host"]) == (OTHER_ID, OTHER_IP)
    cloud["request_otp"].assert_not_awaited()
    await _unload(hass, result)


# ── renewing the sign-in ──

async def _loaded(hass, **over):
    entry = _entry(hass, **over)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def test_a_token_near_its_expiry_is_renewed_for_every_hub_of_the_account(hass, cloud, hub_api):
    other = _entry(hass, hub_id=OTHER_ID, hub_token="other-key", cloud_token="old-token")
    stranger = _entry(hass, hub_id="00000000-0000-0000-0000-000000000003", email=OTHER_EMAIL,
                      cloud_token="their-token", hub_token="their-key")
    new_token = jwt(28)
    cloud["refresh_session"].return_value = new_token
    cloud["get_all_hub_keys"].return_value = {HUB_ID: "new-hub-key", OTHER_ID: "new-other-key"}
    entry = await _loaded(hass, cloud_token=jwt(3), hub_token=jwt(20))
    assert (entry.data["cloud_token"], entry.data["hub_token"]) == (new_token, "new-hub-key")
    assert (other.data["cloud_token"], other.data["hub_token"]) == (new_token, "new-other-key")
    assert (stranger.data["cloud_token"], stranger.data["hub_token"]) == ("their-token", "their-key")
    api = entry.runtime_data.api
    assert (api._cloud_token, api._hub_token) == (new_token, "new-hub-key")  # used from now on
    assert cloud["get_all_hub_keys"].await_args.args == (new_token,)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_hub_key_near_its_expiry_renews_too(hass, cloud, hub_api):
    cloud["get_all_hub_keys"].return_value = {HUB_ID: "new-hub-key"}
    old = jwt(25)
    entry = await _loaded(hass, cloud_token=old, hub_token=jwt(6))
    cloud["refresh_session"].assert_awaited_once_with(old)
    assert entry.data["hub_token"] == "new-hub-key"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_nothing_is_renewed_far_from_expiry_or_without_one(hass, cloud, hub_api):
    entry = await _loaded(hass, cloud_token=jwt(20), hub_token=jwt(20))
    assert await hass.config_entries.async_unload(entry.entry_id)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=OTHER_ID, data=entry_data(hub_id=OTHER_ID))  # no exp at all
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    cloud["refresh_session"].assert_not_awaited()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_failed_renewal_keeps_polling_and_tries_again(hass, cloud, hub_api, freezer, caplog):
    cloud["refresh_session"].side_effect = CozifyHubConnectionError("down")
    token = jwt(3)
    entry = await _loaded(hass, cloud_token=token, hub_token=jwt(3))
    assert entry.data["cloud_token"] == token
    assert not any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())
    assert "Renewing the Cozify sign-in failed" in caplog.text and token not in caplog.text
    cloud["refresh_session"].side_effect = None
    cloud["refresh_session"].return_value = new = jwt(28)
    cloud["get_all_hub_keys"].return_value = {HUB_ID: "new-hub-key"}
    freezer.tick(timedelta(hours=12, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert cloud["refresh_session"].await_count == 2
    assert entry.data["cloud_token"] == new and entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_refused_renewal_does_not_start_reauth(hass, cloud, hub_api):
    cloud["refresh_session"].side_effect = CozifyHubAuthError("expired")
    entry = await _loaded(hass, cloud_token=jwt(-1), hub_token=jwt(-1))
    assert entry.state is ConfigEntryState.LOADED  # the hub still takes its key: keep polling
    assert not any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_refresh_session_at_the_http_level(hass, aioclient_mock):
    from custom_components.cozify.hub.api import CozifyHubAuth

    new = jwt(28)
    aioclient_mock.get("https://cloudapi.cozify.io/ui/0.2/user/refreshsession", text=f'"{new}"')
    session = aioclient_mock.create_session(hass.loop)
    try:
        assert await CozifyHubAuth(session).refresh_session("old-token") == new
        assert aioclient_mock.mock_calls[0][3]["Authorization"] == "old-token"
    finally:
        await session.close()


async def test_an_expired_hub_key_is_renewed_before_the_hub_is_asked(hass, cloud, hub_api):
    """A hub key past its expiry with a valid cloud token: renewed at setup, before the first refresh."""
    order = []
    new_token = jwt(28)

    async def renewed(token):
        order.append("renew")
        return new_token

    async def devices():
        order.append("devices")
        from .conftest import DEVICES
        return DEVICES

    cloud["refresh_session"].side_effect = renewed
    cloud["get_all_hub_keys"].return_value = {HUB_ID: "new-hub-key"}
    hub_api["get_devices"].side_effect = devices
    entry = await _loaded(hass, cloud_token=jwt(20), hub_token=jwt(-1))
    assert order[:2] == ["renew", "devices"]
    assert entry.runtime_data.api._hub_token == "new-hub-key"
    assert not any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_cloud_that_does_not_answer_does_not_hold_setup(hass, cloud, hub_api, monkeypatch):
    import asyncio

    from custom_components.cozify.hub import connection

    monkeypatch.setattr(connection, "SESSION_SETUP_TIMEOUT_S", 0.05)
    monkeypatch.setattr("custom_components.cozify.hub.SESSION_SETUP_TIMEOUT_S", 0.05)
    never = asyncio.Event()

    async def silent(token):
        await never.wait()

    cloud["refresh_session"].side_effect = silent
    token = jwt(3)
    async with asyncio.timeout(2):
        entry = await _loaded(hass, cloud_token=token, hub_token=jwt(3))
    assert entry.data["cloud_token"] == token
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_renewal_by_another_entry_during_setup_reaches_the_client(hass, cloud, hub_api):
    """Another hub of the account renewed this entry's data while it was still setting up (no client yet):
    setup takes the stored key, and so does the entry's own next check."""
    from custom_components.cozify.hub import connection

    from .conftest import DEVICES

    entry = _entry(hass, cloud_token="old-token", hub_token="old-key")

    async def devices():  # the other entry's renewal lands in the middle of this one's first refresh
        if entry.data["hub_token"] == "old-key":
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, "cloud_token": "renewed-token", "hub_token": "renewed-key"})
        return DEVICES

    hub_api["get_devices"].side_effect = devices
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    api = entry.runtime_data.api
    assert (api._cloud_token, api._hub_token) == ("renewed-token", "renewed-key")
    # and a client left behind is brought up to date by the entry's own check, which has nothing to renew
    api.set_tokens("stale-token", "stale-key")
    assert await connection.async_keep_session(hass, entry) == connection.FRESH
    assert (api._cloud_token, api._hub_token) == ("renewed-token", "renewed-key")
    assert await hass.config_entries.async_unload(entry.entry_id)


# ── renewal within the setup budget ──

def _never():
    import asyncio
    return asyncio.Event()


async def test_refresh_takes_the_first_cloud_that_answers(hass, aioclient_mock):
    """A stalled cloud does not hold the new token up: the other one's answer wins, the stalled one is cancelled."""
    import asyncio

    from custom_components.cozify.hub.api import CozifyHubAuth

    from ..common import AiohttpClientMockResponse

    never, cancelled = _never(), []

    async def stalled(method, url, data):
        try:
            await never.wait()
        except asyncio.CancelledError:
            cancelled.append(url)
            raise
        return AiohttpClientMockResponse(method, url, status=500)

    new = jwt(28)
    aioclient_mock.get("https://cloudapi.cozify.io/ui/0.2/user/refreshsession", side_effect=stalled)
    aioclient_mock.get("https://api.cozify.fi/ui/0.2/user/refreshsession", text=new)
    session = aioclient_mock.create_session(hass.loop)
    try:
        async with asyncio.timeout(1):
            assert await CozifyHubAuth(session).refresh_session("old-token") == new
    finally:
        await session.close()
    assert len(cancelled) == 1


async def test_refresh_refused_everywhere_is_an_auth_error(hass, aioclient_mock):
    import pytest

    from custom_components.cozify.hub.api import CozifyHubAuth

    aioclient_mock.get("https://cloudapi.cozify.io/ui/0.2/user/refreshsession", status=401)
    aioclient_mock.get("https://api.cozify.fi/ui/0.2/user/refreshsession", status=500)
    session = aioclient_mock.create_session(hass.loop)
    try:
        with pytest.raises(CozifyHubAuthError):
            await CozifyHubAuth(session).refresh_session("old-token")
    finally:
        await session.close()


async def test_hub_keys_stop_once_the_hubs_wanted_have_theirs(hass, aioclient_mock):
    import asyncio

    from custom_components.cozify.hub.api import CozifyHubAuth

    from ..common import AiohttpClientMockResponse

    never = _never()

    async def stalled(method, url, data):
        await never.wait()
        return AiohttpClientMockResponse(method, url, status=500)

    aioclient_mock.get("https://cloudapi.cozify.io/ui/0.2/user/hubkeys", side_effect=stalled)
    aioclient_mock.get("https://api.cozify.fi/ui/0.2/user/hubkeys", json={HUB_ID: "new-key"})
    session = aioclient_mock.create_session(hass.loop)
    keys = {}
    try:
        async with asyncio.timeout(1):
            await CozifyHubAuth(session).get_all_hub_keys("token", into=keys, wanted={HUB_ID})
    finally:
        await session.close()
    assert keys == {HUB_ID: "new-key"}


async def test_setup_keeps_what_was_renewed_before_its_deadline(hass, cloud, hub_api, monkeypatch):
    """The new token came, and one cloud's keys, but not the other cloud's: both are kept, and setup goes on with
    the renewed key."""
    import asyncio

    monkeypatch.setattr("custom_components.cozify.hub.SESSION_SETUP_TIMEOUT_S", 0.1)
    new_token = jwt(28)
    cloud["refresh_session"].return_value = new_token

    async def partly(token, into=None, wanted=None):
        into[HUB_ID] = "new-hub-key"  # one cloud answered
        await _never().wait()  # the other never does

    cloud["get_all_hub_keys"].side_effect = partly
    async with asyncio.timeout(2):
        entry = await _loaded(hass, cloud_token=jwt(3), hub_token=jwt(-1))
    assert (entry.data["cloud_token"], entry.data["hub_token"]) == (new_token, "new-hub-key")
    assert entry.runtime_data.api._hub_token == "new-hub-key"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_expired_key_not_renewed_in_time_retries_setup_without_reauth(hass, cloud, hub_api, monkeypatch):
    import asyncio

    monkeypatch.setattr("custom_components.cozify.hub.SESSION_SETUP_TIMEOUT_S", 0.05)

    async def silent(token):
        await _never().wait()

    cloud["refresh_session"].side_effect = silent
    entry = _entry(hass, cloud_token=jwt(20), hub_token=jwt(-1))
    async with asyncio.timeout(2):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    hub_api["get_devices"].assert_not_awaited()  # the hub was not asked with the dead key
    assert not any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_an_expired_key_with_the_cloud_down_retries_setup(hass, cloud, hub_api):
    cloud["refresh_session"].side_effect = CozifyHubConnectionError("down")
    entry = _entry(hass, cloud_token=jwt(20), hub_token=jwt(-1))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    hub_api["get_devices"].assert_not_awaited()


async def test_a_valid_key_with_the_cloud_down_sets_up(hass, cloud, hub_api, monkeypatch):
    """Only an expired key holds setup: a key still valid is used while the cloud is away."""
    monkeypatch.setattr("custom_components.cozify.hub.SESSION_SETUP_TIMEOUT_S", 0.05)

    async def silent(token):
        await _never().wait()

    cloud["refresh_session"].side_effect = silent
    entry = await _loaded(hass, cloud_token=jwt(3), hub_token=jwt(3))
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_the_setup_budget_fits_both_steps():
    from custom_components.cozify.hub import connection

    # the new token, then the keys: each from every cloud at once, one timeout each
    assert 2 * connection.SESSION_SETUP_CLOUD_TIMEOUT.total < connection.SESSION_SETUP_TIMEOUT_S
