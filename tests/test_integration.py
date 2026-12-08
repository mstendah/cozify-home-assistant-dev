"""The integration's own layer: an entry is set up, reconfigured and diagnosed by its kind, and the device
registry helpers work on both shapes of DeviceEntry (one config entry from Home Assistant 2026.12 on)."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cozify import common
from custom_components.cozify.config_flow import CozifyConfigFlow
from custom_components.cozify.const import DOMAIN
from custom_components.cozify.diagnostics import async_get_config_entry_diagnostics

from .common import MockConfigEntry
from .energy.conftest import METER_DATA, mock_meter  # noqa: F401 - the fixture
from .han.conftest import HAN_INFO, HOST, mock_han, setup_han  # noqa: F401 - the fixture
from .hub.conftest import EMAIL, HUB_ID, HUB_IP, entry_data, hub_api  # noqa: F401 - the fixture


async def test_an_entry_of_an_unknown_kind_or_a_newer_release_is_not_set_up(hass):
    unknown = MockConfigEntry(domain=DOMAIN, data={"kind": "thermostat"})
    unknown.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(unknown.entry_id)
    assert unknown.state is ConfigEntryState.SETUP_ERROR
    newer = MockConfigEntry(domain=DOMAIN, data=entry_data(), version=2)
    newer.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(newer.entry_id)
    assert newer.state is ConfigEntryState.MIGRATION_ERROR


async def _reconfigure(hass, entry):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id})


async def test_a_cozify_han_takes_a_new_address_only_from_itself(hass, mock_han, aioclient_mock):  # noqa: F811
    mock_han()
    entry = await setup_han(hass, {})
    result = await _reconfigure(hass, entry)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "han_reconfigure"

    new = "192.0.2.11"
    aioclient_mock.get(f"http://{new}/han", status=500)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": new})
    assert result["errors"] == {"base": "han_cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"http://{new}/han", json={"name": "Cozify HAN"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": new})
    assert result["errors"] == {"base": "no_identity"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"http://{new}/han", json={**HAN_INFO, "uuid": "00000000-0000-0000-0000-0000000000b2"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": new})
    assert result["errors"] == {"base": "another_han"}

    mock_han()
    aioclient_mock.get(f"http://{new}/han", json=HAN_INFO)
    with patch("custom_components.cozify.han.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": new})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert entry.data["host"] == new and entry.data["kind"] == "han"


async def test_a_cozify_hub_is_reconfigured_by_adding_it_again(hass, hub_api):  # noqa: F811
    entry = MockConfigEntry(domain=DOMAIN, data=entry_data(), unique_id=HUB_ID)
    entry.add_to_hass(hass)
    result = await _reconfigure(hass, entry)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "hub_reconfigure"


async def test_the_old_entry_gone_while_the_form_is_open(hass):
    old = MockConfigEntry(domain="cozify_han", title="Cozify HAN", data={"host": HOST}, unique_id=HAN_INFO["uuid"])
    old.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "move"})
    assert result["step_id"] == "move"
    MockConfigEntry(domain="cozify_hub", title="Cozify HUB", data={}, unique_id=HUB_ID).add_to_hass(hass)
    await hass.config_entries.async_remove(old.entry_id)      # another one is left to move
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"old_entry": old.entry_id})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "nothing_to_move"}


async def test_whether_an_old_integration_is_still_installed(hass):
    flow = CozifyConfigFlow()
    flow.hass = hass
    assert await flow._installed(DOMAIN)
    assert not await flow._installed("cozify_han")      # not in this test installation


async def test_diagnostics_of_a_hub_leave_out_the_account_and_the_keys(hass, hub_api):  # noqa: F811
    entry = MockConfigEntry(domain=DOMAIN, data=entry_data(), unique_id=HUB_ID, title="Home hub")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    out = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(out)
    assert out["entry"]["kind"] == "hub" and out["devices"] and out["last_update_success"] is True
    assert out["entry"]["moved_from_old_integration"] is False
    for value in (EMAIL, HUB_ID, HUB_IP, "cloud-token", "hub-key", "Home hub"):
        assert value not in text, value


async def test_diagnostics_of_appliance_learning_tell_how_its_meter_is_read(hass, mock_meter, tmp_path):  # noqa: F811
    mock_meter()
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={"house_name": "Example House"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["entry"]["kind"] == "energy" and out["entry"]["source"] == "entities"
    assert out["learning"] is not None and "Example House" not in json.dumps(out)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_diagnostics_of_a_cozify_han_are_its_own(hass, mock_han):  # noqa: F811
    mock_han()
    entry = await setup_han(hass, {})
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["device"]["status"] and HOST not in json.dumps(out)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def test_the_device_registry_helpers_on_both_shapes():
    reg = MagicMock()
    one = SimpleNamespace(id="d1", config_entry_id="e1")                 # Home Assistant 2026.12 on
    assert common.device_entry_ids(one) == {"e1"}
    assert common.device_entry_ids(SimpleNamespace(id="d0", config_entry_id=None)) == set()
    assert common.release_device(reg, one, "e2") is one and not reg.async_remove_device.called
    assert common.release_device(reg, one, "e1") is None
    reg.async_remove_device.assert_called_once_with("d1")
    many = SimpleNamespace(id="d2", config_entries={"e1", "e2"})         # before 2026.12
    assert common.device_entry_ids(many) == {"e1", "e2"}
    common.release_device(reg, many, "e1")
    reg.async_update_device.assert_called_once_with("d2", remove_config_entry_id="e1")
    assert common.device_kwargs({"name": "Cozify HAN"}) == {"name": "Cozify HAN"}
    assert common.device_kwargs(SimpleNamespace(as_dict=lambda: {"name": "x"})) == {"name": "x"}


async def test_an_old_learning_entry_of_a_cozify_han_is_removed_with_a_notice(hass, mock_han, tmp_path):  # noqa: F811
    """A release candidate's appliance learning entry of a Cozify HAN: the HAN learns by itself now, so the old
    entry is removed and a notice says so; the HAN's learning reloads with the HAN entry."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.cozify.energy.const import METER_ENTRY, SOURCE, SOURCE_HAN
    from custom_components.cozify.energy.learning import get

    hass.config.config_dir = str(tmp_path)
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False})
    old = MockConfigEntry(domain=DOMAIN, title="Cozify HAN", data={"kind": "energy", SOURCE: SOURCE_HAN,
                                                                   METER_ENTRY: han.entry_id})
    old.add_to_hass(hass)
    await hass.config_entries.async_setup(old.entry_id)
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(old.entry_id) is None
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"learning_moved_{old.entry_id}") is not None

    before = get(hass, han.entry_id)
    assert before is not None and before.nilm is not None
    assert await hass.config_entries.async_reload(han.entry_id)
    await hass.async_block_till_done()
    after = get(hass, han.entry_id)
    assert after is not before and after.nilm is not None
    assert await hass.config_entries.async_unload(han.entry_id)
    await hass.async_block_till_done()
    assert get(hass, han.entry_id) is None
