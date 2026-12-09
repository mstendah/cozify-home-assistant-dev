"""Polling the hub: losing it and getting it back, availability, and commands the hub does not take."""
import logging
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import update_coordinator
from homeassistant.util import dt as dt_util

from custom_components.cozify.hub.api import (
    CozifyHubApiError,
    CozifyHubAuthError,
    CozifyHubConnectionError,
)

from ..common import MockConfigEntry, async_fire_time_changed
from .conftest import DEVICES, HUB_ID, entry_data

DOMAIN = "cozify"
LOGGER = "custom_components.cozify.hub"
# Home Assistant 2026.12 and later log an unreachable device at info; before that, once at error.
HAS_UNREACHABLE = hasattr(update_coordinator, "UpdateFailedUnreachable")


@pytest.fixture
async def entry(hass, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def ids(hass, entry):
    return {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


async def poll(hass, times=1):
    """Let the 10-second polling interval pass."""
    for _ in range(times):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
        await hass.async_block_till_done(wait_background_tasks=True)


def _hub_records(caplog):
    return [r for r in caplog.records if r.name.startswith(LOGGER)]


async def test_hub_lost_and_back_is_logged_once_each(hass, hub_api, entry, ids, caplog):
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    caplog.clear()
    hub_api["get_devices"].side_effect = CozifyHubConnectionError("Timeout: GET devices")
    polls = hub_api["get_devices"].await_count
    await poll(hass, 3)
    assert hub_api["get_devices"].await_count == polls + 3
    assert hass.states.get(ids["hub_dev-plug"]).state == "unavailable"
    assert hass.states.get(ids["hub_dev-multi_temperature"]).state == "unavailable"
    lost = [r for r in _hub_records(caplog) if r.levelno >= logging.INFO]
    assert len(lost) == 1, [r.getMessage() for r in lost]  # three failed polls, one line
    assert "not answering" in lost[0].getMessage()
    assert lost[0].levelno == (logging.INFO if HAS_UNREACHABLE else logging.ERROR)

    caplog.clear()
    hub_api["get_devices"].side_effect = None
    await poll(hass, 2)
    assert hass.states.get(ids["hub_dev-plug"]).state == "off"
    back = [r for r in _hub_records(caplog) if r.levelno >= logging.INFO]
    assert [(r.levelno, "recovered" in r.getMessage()) for r in back] == [(logging.INFO, True)]


async def test_an_unexpected_answer_is_a_failed_poll_not_a_crash(hass, hub_api, entry, ids, caplog):
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    caplog.clear()
    hub_api["get_devices"].return_value = "<html>not the device list</html>"  # the poll's devices are not objects
    await poll(hass, 3)
    assert hass.states.get(ids["hub_dev-plug"]).state == "unavailable"
    failures = [r for r in _hub_records(caplog) if r.levelno >= logging.INFO]
    assert len(failures) == 1 and "unexpected answer" in failures[0].getMessage()
    assert not any(r.exc_info for r in failures)  # no traceback for every poll


async def test_other_api_error_is_a_failed_poll(hass, hub_api, entry, ids):
    hub_api["get_devices"].side_effect = CozifyHubApiError("odd")
    await poll(hass)
    assert hass.states.get(ids["hub_dev-plug"]).state == "unavailable"


async def test_hub_not_answering_at_start_retries_setup(hass, hub_api):
    hub_api["get_devices"].side_effect = CozifyHubConnectionError("down")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_key_refused_while_running_starts_reauthentication_after_three_polls(hass, hub_api, cloud, entry):
    hub_api["get_devices"].side_effect = CozifyHubAuthError("refused")
    await poll(hass, 2)
    assert hass.config_entries.flow.async_progress() == []  # one or two refusals may be a hiccup
    await poll(hass)
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert flows[0]["context"]["entry_id"] == entry.entry_id


async def test_device_unreachable_or_gone_is_unavailable(hass, hub_api, entry, ids):
    assert hass.states.get(ids["hub_dev-away"]).state == "unavailable"  # the hub reports it unreachable
    devices = {k: v for k, v in DEVICES.items() if k != "dev-plug"}
    hub_api["get_devices"].return_value = devices
    await poll(hass)
    assert hass.states.get(ids["hub_dev-plug"]).state == "unavailable"  # removed from the hub
    assert hass.states.get(ids["hub_dev-light"]).state == "on"


async def test_scene_follows_the_hub(hass, hub_api):
    hub_api["get_scenes"].return_value = {"scene-1": {"id": "scene-1", "name": "Evening"}}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    scene = er.async_get(hass).async_get_entity_id("scene", DOMAIN, "hub_scene_scene-1")
    assert hass.states.get(scene).state != "unavailable"
    hub_api["get_devices"].side_effect = CozifyHubConnectionError("down")
    await poll(hass)
    assert hass.states.get(scene).state == "unavailable"


@pytest.mark.parametrize("error", [CozifyHubConnectionError("down"), CozifyHubAuthError("refused")])
async def test_a_command_the_hub_does_not_take_fails_the_action(hass, hub_api, entry, ids, error):
    hub_api["turn_on"].side_effect = error
    polls = hub_api["get_devices"].await_count
    with pytest.raises(HomeAssistantError, match="Cozify HUB"):
        await hass.services.async_call("switch", "turn_on", {"entity_id": ids["hub_dev-plug"]}, blocking=True)
    assert hub_api["get_devices"].await_count == polls  # nothing to read back


async def test_a_device_of_another_integration_that_holds_the_hubs_mac_does_not_stop_the_setup(hass, hub_api):
    from homeassistant.helpers import device_registry as dr
    hub_id = "8312d664-09fb-11eb-bbf7-f8dc7a000000"
    other = MockConfigEntry(domain="other", data={})
    other.add_to_hass(hass)
    held = dr.async_get(hass).async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("other", "x")},
        connections={(dr.CONNECTION_NETWORK_MAC, "f8:dc:7a:00:00:00")})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=hub_id, data=entry_data(hub_id=hub_id))
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert dr.async_get(hass).async_get(held.id).connections == {(dr.CONNECTION_NETWORK_MAC, "f8:dc:7a:00:00:00")}


async def test_scenes_and_rules_are_not_removed_when_the_hub_lists_no_devices_of_theirs(hass, hub_api, entry):
    """The hub's own entities (scenes, rules, alarms) are never judged by the cleanup of an older release's entities."""
    from homeassistant.helpers import device_registry as dr
    ent = er.async_get(hass)
    hub_device = next(d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
                      if any(i[1].startswith("hub_") and i[1].count("_") == 1 for i in d.identifiers))
    made = ent.async_get_or_create("scene", DOMAIN, "hub_scene_left_over", config_entry=entry, device_id=hub_device.id)
    from custom_components.cozify.hub import _remove_entities_no_longer_made
    _remove_entities_no_longer_made(hass, entry, entry.runtime_data)
    assert ent.async_get(made.entity_id) is not None
