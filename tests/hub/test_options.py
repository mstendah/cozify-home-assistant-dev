"""The options of a Cozify HUB: address, read-only mode, entity names, curtain direction; and what reloads."""
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cozify.config_flow import CozifyConfigFlow

from ..common import MockConfigEntry
from .conftest import HUB_ID, HUB_VERSION, entry_data
from .test_families import CURTAIN, setup

DOMAIN = "cozify"
OTHER_IP = "192.0.2.76"


def answer(**over):
    return AsyncMock(return_value={"reachable": True, "online": True, "hubId": HUB_ID, "version": HUB_VERSION, **over})


async def open_form(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU and result["menu_options"] == ["hub_settings", "hub_report"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "hub_settings"})
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "hub_settings")
    return result


def fields(result):
    return {str(k): k.default() for k in result["data_schema"].schema}


async def test_a_hub_has_options(hass, hub_http):
    entry = await setup(hass, hub_http)
    assert CozifyConfigFlow.async_supports_options_flow(entry)
    result = await open_form(hass, entry)
    assert fields(result) == {"hub_host": "192.0.2.75", "read_only": False, "entity_names": "english",
                              "invert_covers": False}  # the fixture hub has a shutter with a position


async def test_the_form_shows_the_curtain_option_only_when_there_are_curtains(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-curtain": CURTAIN})
    assert "invert_covers" in fields(await open_form(hass, entry))
    other = MockConfigEntry(domain=DOMAIN, unique_id="x", data=entry_data(hub_id="x"), state=ConfigEntryState.NOT_LOADED)
    other.add_to_hass(hass)
    assert "invert_covers" not in fields(await open_form(hass, other))  # not loaded: nothing known of its devices
    hub_http.answers["devices"] = {k: v for k, v in hub_http.answers["devices"].items() if k != "dev-curtain"}


async def test_the_form_keeps_the_curtain_option_that_is_set(hass, hub_http):
    entry = await setup(hass, hub_http, invert_covers=True)  # no curtains now, but the option is there to turn off
    assert fields(await open_form(hass, entry))["invert_covers"] is True


async def test_saving_changes_the_options_and_reloads_once(hass, hub_http):
    entry = await setup(hass, hub_http, {"dev-curtain": CURTAIN})
    reloads = []
    original = hass.config_entries.async_reload

    async def counting(entry_id):
        reloads.append(entry_id)
        return await original(entry_id)

    with patch.object(hass.config_entries, "async_reload", counting):
        result = await open_form(hass, entry)
        done = await hass.config_entries.options.async_configure(result["flow_id"], {
            "hub_host": "192.0.2.75", "read_only": True, "entity_names": "language", "invert_covers": True})
        await hass.async_block_till_done()
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert dict(entry.options) == {"read_only": True, "entity_names": "language", "invert_covers": True}
    assert reloads == [entry.entry_id] and entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.api.read_only


async def test_a_new_address_is_checked_and_saved_in_the_entry(hass, hub_http, aioclient_mock):
    from .conftest import HubHttp

    HubHttp(aioclient_mock, base=f"http://{OTHER_IP}:8893/cc/1.14")  # the hub answers at its new address too
    entry = await setup(hass, hub_http)
    result = await open_form(hass, entry)
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.get_hub_info_local", answer()) as check:
        done = await hass.config_entries.options.async_configure(result["flow_id"], {
            "hub_host": f" {OTHER_IP} ", "read_only": False, "entity_names": "english"})
        await hass.async_block_till_done()
    check.assert_awaited_once_with(OTHER_IP)
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data["hub_host"] == OTHER_IP and entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(("info", "error"), [
    ({"reachable": False}, "hub_not_found"), ({"hubId": ""}, "not_a_hub"),
    ({"hubId": "00000000-0000-0000-0000-0000000000ff"}, "wrong_hub")])
async def test_an_address_that_is_not_this_hub_is_refused_and_nothing_is_saved(hass, hub_http, info, error):
    entry = await setup(hass, hub_http)
    result = await open_form(hass, entry)
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.get_hub_info_local", answer(**info)):
        again = await hass.config_entries.options.async_configure(result["flow_id"], {
            "hub_host": OTHER_IP, "read_only": True, "entity_names": "english"})
    assert (again["type"], again["errors"]) == (FlowResultType.FORM, {"base": error})
    assert entry.data["hub_host"] == "192.0.2.75" and "read_only" not in entry.options


async def test_the_address_is_not_asked_for_a_hub_reached_through_the_cloud(hass, hub_http):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="cloud-hub", data=entry_data(
        hub_id="cloud-hub", connection_mode="cloud", hub_host=None), state=ConfigEntryState.NOT_LOADED)
    entry.add_to_hass(hass)
    result = await open_form(hass, entry)
    assert "hub_host" not in fields(result)
    done = await hass.config_entries.options.async_configure(result["flow_id"], {
        "read_only": False, "entity_names": "english"})
    assert done["type"] is FlowResultType.CREATE_ENTRY and dict(entry.options) == {
        "read_only": False, "entity_names": "english"}


async def test_the_address_unchanged_is_not_asked_of_the_hub(hass, hub_http):
    entry = await setup(hass, hub_http)
    result = await open_form(hass, entry)
    with patch("custom_components.cozify.hub.api.CozifyHubAuth.get_hub_info_local", answer()) as check:
        await hass.config_entries.options.async_configure(result["flow_id"], {
            "hub_host": "192.0.2.75", "read_only": False, "entity_names": "english"})
    check.assert_not_awaited()


async def test_a_refreshed_key_or_version_does_not_reload_the_entry(hass, hub_http):
    entry = await setup(hass, hub_http)
    coordinator = entry.runtime_data
    hass.config_entries.async_update_entry(entry, data={**entry.data, "hub_token": "new-key", "hub_version": "1.14.99"})
    await hass.async_block_till_done()
    assert entry.runtime_data is coordinator  # not set up again
    hass.config_entries.async_update_entry(entry, options={**entry.options, "entity_names": "language"})
    await hass.async_block_till_done()
    assert entry.runtime_data is not coordinator
