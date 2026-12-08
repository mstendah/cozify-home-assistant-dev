"""Credential upkeep: a refused key is renewed from the cloud before the user is asked to sign in again, and
the cloud session and the hub key are renewed before they expire."""
import time
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.util import dt as dt_util

from custom_components.cozify.hub.api import CozifyHubApiError, CozifyHubAuthError, CozifyHubConnectionError
from custom_components.cozify.hub.const import HUB_KEY_RETRY_S

from ..common import MockConfigEntry, async_fire_time_changed
from .conftest import HUB_ID, entry_data, full_delta, jwt

DOMAIN = "cozify"


async def _setup(hass, **data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(**data))
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _poll(hass, seconds=3):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


def _change(hass, entry, **data):
    """The entry's data changes while the integration runs (the coordinator reads it as it goes)."""
    hass.config_entries.async_update_entry(entry, data={**entry.data, **data})


def _reauth(hass):
    return [f for f in hass.config_entries.flow.async_progress() if f["context"].get("source") == SOURCE_REAUTH]


@pytest.fixture
def api_of(monkeypatch):
    """The API object the coordinator uses, so a test can read the key it polls with."""
    from custom_components.cozify.hub import api as api_module

    made = []
    original = api_module.CozifyHubApi.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        made.append(self)

    monkeypatch.setattr(api_module.CozifyHubApi, "__init__", init)
    return made


async def test_a_refused_key_is_renewed_from_the_cloud(hass, hub_api, cloud, api_of):
    entry = await _setup(hass)
    api = api_of[0]
    cloud["get_hub_keys"].return_value = {HUB_ID: "renewed"}

    async def poll(timestamp=0):
        if api._hub_token != "renewed":
            raise CozifyHubAuthError("refused")
        return full_delta(timestamp + 1, devices={}, rooms={})

    hub_api["poll"].side_effect = poll
    await _poll(hass)
    cloud["get_hub_keys"].assert_awaited_once_with("cloud-token")
    assert api._hub_token == "renewed" and entry.data["hub_token"] == "renewed"
    assert not _reauth(hass) and entry.runtime_data.last_update_success


async def test_one_refusal_is_not_a_reason_to_sign_in_again(hass, hub_api, cloud):
    entry = await _setup(hass)
    cloud["get_hub_keys"].return_value = {HUB_ID: "hub-key"}  # the same key: the refusal was a hiccup
    refused = [True]
    answer = hub_api["poll"].side_effect

    async def poll(timestamp=0):
        if refused:
            refused.pop()
            raise CozifyHubAuthError("refused")
        return await answer(timestamp)

    hub_api["poll"].side_effect = poll
    await _poll(hass)
    assert not _reauth(hass) and entry.runtime_data.last_update_success


async def test_a_key_that_stays_refused_asks_to_sign_in_after_three_polls(hass, hub_api, cloud):
    entry = await _setup(hass)
    cloud["get_hub_keys"].side_effect = CozifyHubAuthError("session gone")
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    for i in range(3):
        await _poll(hass, 3 * (i + 1))
        assert bool(_reauth(hass)) is (i == 2)
    assert entry.runtime_data._auth_failures == 3


async def test_a_good_poll_resets_the_count_of_refusals(hass, hub_api, cloud):
    entry = await _setup(hass)
    cloud["get_hub_keys"].side_effect = CozifyHubAuthError("session gone")
    answer = hub_api["poll"].side_effect
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    await _poll(hass, 3)
    await _poll(hass, 6)
    assert entry.runtime_data._auth_failures == 2
    hub_api["poll"].side_effect = answer
    await _poll(hass, 9)
    assert entry.runtime_data._auth_failures == 0 and not _reauth(hass)


async def test_a_key_refused_at_start_asks_to_sign_in_at_once(hass, hub_api, cloud):
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.SETUP_ERROR and _reauth(hass)


async def test_a_renewed_key_is_asked_for_at_most_every_five_minutes(hass, hub_api, cloud):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    await _poll(hass, 3)
    await _poll(hass, 6)
    assert cloud["get_hub_keys"].await_count == 1  # the second refusal came within the interval
    coordinator._hub_key_fetched -= HUB_KEY_RETRY_S + 1
    await _poll(hass, 9)
    assert cloud["get_hub_keys"].await_count == 2


async def test_without_a_cloud_token_a_refusal_cannot_be_renewed(hass, hub_api, cloud):
    entry = await _setup(hass, cloud_token=None)
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    await _poll(hass)
    cloud["get_hub_keys"].assert_not_awaited()
    assert entry.runtime_data._auth_failures == 1


@pytest.mark.parametrize("answer", [{}, {"other-hub": "key"}, "not a dict"])
async def test_a_cloud_that_has_no_key_for_this_hub_renews_nothing(hass, hub_api, cloud, answer):
    entry = await _setup(hass)
    cloud["get_hub_keys"].return_value = answer
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    await _poll(hass)
    assert entry.runtime_data._auth_failures == 1 and entry.data["hub_token"] == "hub-key"


async def test_a_cloud_that_does_not_answer_renews_nothing(hass, hub_api, cloud):
    entry = await _setup(hass)
    cloud["get_hub_keys"].side_effect = CozifyHubConnectionError("down")
    hub_api["poll"].side_effect = CozifyHubAuthError("refused")
    await _poll(hass)
    assert entry.runtime_data._auth_failures == 1


async def test_the_cloud_session_is_renewed_before_it_expires_and_the_hub_key_with_it(hass, hub_api, cloud, api_of):
    entry = await _setup(hass, connection_mode="cloud", hub_host=None, cloud_token="plain-token")
    _change(hass, entry, cloud_token=jwt({"exp": time.time() + 3600}))
    cloud["get_hub_keys"].return_value = {HUB_ID: "hub-key-3"}
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.refresh_session",
               AsyncMock(return_value="new-cloud-token")) as refresh:
        await _poll(hass, 6)  # through the cloud the hub is polled every five seconds
    refresh.assert_awaited_once()
    cloud["get_hub_keys"].assert_awaited_with("new-cloud-token")
    assert entry.data["cloud_token"] == "new-cloud-token" and entry.data["hub_token"] == "hub-key-3"
    assert api_of[0]._cloud_token == "new-cloud-token" and api_of[0]._hub_token == "hub-key-3"


async def test_a_session_with_plenty_of_time_left_is_not_renewed(hass, hub_api, cloud):
    entry = await _setup(hass)
    _change(hass, entry, cloud_token=jwt({"exp": time.time() + 28 * 86400}))
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.refresh_session", AsyncMock()) as refresh:
        await _poll(hass)
    refresh.assert_not_awaited()


@pytest.mark.parametrize("error", [CozifyHubApiError("odd"), CozifyHubConnectionError("down")])
async def test_a_failed_renewal_is_tried_again_later(hass, hub_api, cloud, error):
    entry = await _setup(hass)
    expiring = jwt({"exp": time.time() + 3600})
    _change(hass, entry, cloud_token=expiring)
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.refresh_session", AsyncMock(side_effect=error)) as refresh:
        await _poll(hass, 3)
        await _poll(hass, 6)
    assert refresh.await_count == 2  # on every poll until it works
    assert entry.runtime_data.last_update_success and entry.data["cloud_token"] == expiring and not _reauth(hass)


async def test_an_expired_session_does_not_matter_while_the_hub_is_read_locally(hass, hub_api, cloud):
    entry = await _setup(hass)
    _change(hass, entry, cloud_token=jwt({"exp": time.time() - 10}))
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.refresh_session",
               AsyncMock(side_effect=CozifyHubAuthError("expired"))):
        await _poll(hass)
    assert entry.runtime_data.last_update_success and not _reauth(hass)


async def test_an_expired_session_asks_to_sign_in_when_the_hub_is_read_through_the_cloud(hass, hub_api, cloud):
    entry = await _setup(hass, connection_mode="cloud", hub_host=None)
    _change(hass, entry, cloud_token=jwt({"exp": time.time() - 10}))
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.refresh_session",
               AsyncMock(side_effect=CozifyHubAuthError("expired"))):
        await _poll(hass, 6)
    assert _reauth(hass)


async def test_the_hub_key_is_renewed_before_it_expires(hass, hub_api, cloud, api_of):
    entry = await _setup(hass)
    fresh = jwt({"exp": time.time() + 28 * 86400})
    _change(hass, entry, hub_token=jwt({"exp": time.time() + 13 * 86400}),
            cloud_token=jwt({"exp": time.time() + 28 * 86400}))
    cloud["get_hub_keys"].return_value = {HUB_ID: fresh}
    await _poll(hass, 3)
    await _poll(hass, 6)  # renewed once, not on every poll
    cloud["get_hub_keys"].assert_awaited_once()
    assert entry.data["hub_token"] == fresh and api_of[0]._hub_token == fresh


async def test_a_hub_key_with_time_left_is_left_alone(hass, hub_api, cloud):
    entry = await _setup(hass)
    _change(hass, entry, hub_token=jwt({"exp": time.time() + 28 * 86400}))
    await _poll(hass)
    cloud["get_hub_keys"].assert_not_awaited()
