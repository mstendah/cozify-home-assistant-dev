"""A Cozify HAN is named for the device, not for its address: "Cozify HAN <serial>", or "Cozify HAN" when the
HAN does not tell its serial number. Entity ids stay `cozify_han_…`."""
import pytest
from homeassistant.const import CONF_HOST
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.han.config_flow import han_title

from .conftest import HAN_INFO, HOST, han_form, mock_han, setup_han  # noqa: F401 - the fixture


def test_the_title_comes_from_the_serial_number():
    assert han_title({"serial": "SN-A01-0000"}) == "Cozify HAN SN-A01-0000"
    assert han_title({"serial": ""}) == han_title({}) == han_title(None) == "Cozify HAN"


async def test_without_a_serial_number_the_entry_is_just_cozify_han(hass, mock_han, aioclient_mock):  # noqa: F811
    mock_han()
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"http://{HOST}/han", json={k: v for k, v in HAN_INFO.items() if k != "serial"})
    result = await han_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Cozify HAN"


async def test_the_device_is_named_for_the_han_and_the_ids_stay(hass, mock_han):  # noqa: F811
    mock_han()
    entry = await setup_han(hass, {})
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0]
    assert device.name == f"Cozify HAN {HAN_INFO['serial']}"
    ids = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert "sensor.cozify_han_power_import_total" in ids or any(i.startswith("sensor.cozify_han_power") for i in ids)
    assert not any("sn_test" in i for i in ids)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize(("title", "expected"), [
    ("Cozify HAN (192.0.2.10)", "Cozify HAN SN-TEST"),           # the old default, its address now
    ("Cozify HAN (192.0.2.99)", "Cozify HAN SN-TEST"),           # an address it had before
    ("Cozify HAN (cozify-han-0000.local)", "Cozify HAN SN-TEST"),
    ("Cozify HAN (garage)", "Cozify HAN (garage)"),              # the user's own
    ("Meter room", "Meter room"),
])
async def test_an_entry_with_the_old_default_title_is_named_for_the_han(hass, mock_han, title, expected):
    from homeassistant.const import CONF_HOST

    from custom_components.cozify.const import DOMAIN

    from ..common import MockConfigEntry

    mock_han()
    entry = MockConfigEntry(domain=DOMAIN, title=title, data={"kind": "han", CONF_HOST: HOST},
                            options={"prefer_sse": False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.title == expected
