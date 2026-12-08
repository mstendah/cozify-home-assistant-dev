"""Adding the HAN: by IP address or found automatically over mDNS / DHCP (1.4.0)."""
from ipaddress import ip_address

from homeassistant import config_entries
from homeassistant.const import CONF_HOST
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from ..common import MockConfigEntry

from custom_components.cozify.han.const import DOMAIN
from custom_components.cozify.const import KIND, KIND_HAN

from .conftest import han_form, HAN_INFO, HOST


def _zeroconf(host=HOST, name="Cozify-HAN-A01-0000"):
    return ZeroconfServiceInfo(
        ip_address=ip_address(host), ip_addresses=[ip_address(host)], port=80,
        hostname=f"{name}.local.", type="_cozify._tcp.local.",
        name=f"{name}._cozify._tcp.local.", properties={"vendor": "Cozify", "model": "HAN"})


def test_mdns_matchers():
    """The announcement only says what kind of device answers; who it is comes from its /han or /hub.

    A HAN by vendor and model, a hub in the HAN's style by vendor and model, and a hub of today's firmware by
    the service type alone: its only TXT record, the key "Cozify Hub", cannot be matched (HA's matcher compares
    keys exactly and never matches a key without a value)."""
    import json
    from pathlib import Path
    manifest = json.loads((Path(__file__).parents[2] / "custom_components/cozify/manifest.json").read_text())
    assert manifest["zeroconf"] == [
        {"type": "_cozify._tcp.local.", "properties": {"vendor": "cozify*", "model": "han*"}},
        {"type": "_cozify._tcp.local.", "properties": {"vendor": "cozify*", "model": "hub*"}},
        "_cozify._tcp.local."]


async def test_user_step_validates_and_sets_unique_id(hass, mock_han):
    mock_han()
    result = await han_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["options"] == {"entity_names": "english"}
    assert result["title"] == f"Cozify HAN ({HOST})"
    assert result["data"] == {KIND: KIND_HAN, CONF_HOST: HOST}
    assert result["result"].unique_id == HAN_INFO["uuid"]


async def test_user_step_cannot_connect(hass, aioclient_mock):
    aioclient_mock.get(f"http://{HOST}/han", status=500)
    result = await han_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "han_cannot_connect"}


async def test_zeroconf_discovery_asks_then_adds(hass, mock_han):
    mock_han()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf())
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"] == {"name": "Cozify-HAN-A01-0000", "host": HOST}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": " Talo "})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Talo"
    assert result["options"] == {"entity_names": "english"} and result["data"] == {KIND: KIND_HAN, CONF_HOST: HOST}


async def test_discovery_follows_changed_ip(hass, mock_han):
    mock_han()
    entry = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: "192.0.2.5"}, unique_id=HAN_INFO["serial"])
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf())
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == HOST


async def test_dhcp_discovery(hass, mock_han):
    mock_han()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_DHCP},
        data=DhcpServiceInfo(ip=HOST, hostname="cozify-han-a01-0000", macaddress="aabbccddeeff"))
    assert result["step_id"] == "discovery_confirm"
    flow = hass.config_entries.flow.async_get(result["flow_id"])
    assert flow["context"]["unique_id"] == HAN_INFO["uuid"]       # from /han, not the DHCP name or MAC


async def test_entry_from_before_discovery_is_recognised(hass, mock_han):
    """An entry made before 1.4.0 has no unique id; discovery must not offer it again."""
    mock_han()
    entry = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: HOST})
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf())
    assert result["type"] is FlowResultType.ABORT      # the uuid comes at the entry's setup, with its device


async def test_setup_gives_old_entry_a_unique_id(hass, mock_han):
    mock_han()
    entry = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: HOST})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.unique_id == HAN_INFO["uuid"]


async def test_only_option_changes_reload(hass, mock_han):
    """Setting the unique id must not reload the integration; changing options must."""
    from unittest.mock import patch

    mock_han()
    entry = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: HOST})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    with patch.object(hass.config_entries, "async_reload", return_value=True) as reload:
        hass.config_entries.async_update_entry(entry, title="renamed")
        await hass.async_block_till_done()
        assert reload.call_count == 0
        hass.config_entries.async_update_entry(entry, options={"update_interval": 10})
        await hass.async_block_till_done()
        assert reload.call_count == 1


async def test_serial_comes_from_status_when_startup_read_fails(hass, aioclient_mock, mock_han):
    """1.6.1: /han not answering at startup must not leave serial and unique id empty."""
    from unittest.mock import patch as _patch

    mock_han()
    # asyncio.sleep is patched below; keep the stream (and its retry sleeps) out of this test
    entry = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: HOST}, options={"prefer_sse": False})
    entry.add_to_hass(hass)
    real_get = None
    calls = {"n": 0}

    import aiohttp

    async def flaky_get(self, url, *a, **k):
        if str(url).endswith("/han") and calls["n"] < 3:
            calls["n"] += 1
            raise aiohttp.ClientError("busy")
        return await real_get(self, url, *a, **k)

    real_get = aiohttp.ClientSession.get
    with _patch("custom_components.cozify.han.coordinator.asyncio.sleep", return_value=None), \
            _patch.object(aiohttp.ClientSession, "get", flaky_get):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get("sensor.cozify_han_serial_number").state == HAN_INFO["serial"]
    assert entry.unique_id == HAN_INFO["uuid"]


async def test_discovered_device_that_does_not_answer_is_ignored(hass, aioclient_mock):
    aioclient_mock.get(f"http://{HOST}/han", status=503)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf())
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "han_cannot_connect"


async def test_address_that_is_not_a_han(hass, aioclient_mock):
    aioclient_mock.get(f"http://{HOST}/han", text="null")
    result = await han_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "han_cannot_connect"}


async def test_address_that_does_not_answer(hass, aioclient_mock):
    import aiohttp

    aioclient_mock.get(f"http://{HOST}/han", exc=aiohttp.ClientError("no route"))
    result = await han_form(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "han_cannot_connect"}
