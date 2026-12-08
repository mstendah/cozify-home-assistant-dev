"""What the problem reports and the diagnostics mask: addresses and host names in messages, the configured hosts,
and the user's own names in the kept log lines. Firmware versions look like addresses and are kept."""
import json
import logging
from urllib.parse import parse_qs, urlparse

from homeassistant.const import CONF_HOST
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.cozify.const import DOMAIN, KIND, KIND_HAN
from custom_components.cozify.diagnostics import async_get_config_entry_diagnostics
from custom_components.cozify.energy import report as energy_report
from custom_components.cozify.han import report as han_report
from custom_components.cozify.problem_report import async_setup_report, known_private, log_lines, scrub, scrub_data

from .common import MockConfigEntry
from .energy.conftest import mock_meter  # noqa: F401 - the fixture
from .energy.test_appliance_learning import _setup as setup_energy
from .han.conftest import HAN_INFO, HOST, mock_han, setup_han  # noqa: F401 - the fixture
from .hub.conftest import HUB_ID, HUB_IP, entry_data, hub_api  # noqa: F401 - the fixture

NAME_HOST = "meter.example.com"
TEXT = "Home is cold. The meter at home shows zero."       # the user's own words, never changed


def test_a_connection_error_loses_its_host_name():
    assert scrub(f"Cannot connect to host {NAME_HOST}:80 ssl:default [Connect call failed]", free=True) \
        == "Cannot connect to host <host>:80 ssl:default [Connect call failed]"
    assert scrub("Cannot connect to host 192.0.2.10:80", free=True) == "Cannot connect to host <host>:80"
    assert scrub(f"GET http://{NAME_HOST}/han failed", free=True) == "GET http://<host>/han failed"
    assert scrub("meter.local did not answer", free=True) == "<host> did not answer"
    # nothing else that has dots: versions, file names, a plain word after "host"
    assert scrub("firmware 1.0.0-rc1 in report.py; the host is down", free=True) \
        == "firmware 1.0.0-rc1 in report.py; the host is down"


def test_the_configured_hosts_and_names_are_masked_by_name():
    line = f"A different Cozify HAN answers at {NAME_HOST}; Home waits for its own HAN"
    assert scrub(line, free=True, hosts={NAME_HOST}, names={"Home"}) \
        == "A different Cozify HAN answers at <host>; <name> waits for its own HAN"
    # a name is a whole word in its own case; a host is matched whatever its case
    assert scrub("Homes at home", names={"Home"}) == "Homes at home"
    assert scrub("Error fetching cozify_Home data", names={"Home"}) == "Error fetching cozify_<name> data"
    assert scrub("at METER.example.com.", free=True, hosts={NAME_HOST}) == "at <host>."


def test_versions_are_kept_and_addresses_in_other_values_are_masked():
    data = {"version": "1.0.1.17", "hub_version": "1.14.12.20", "v": "1.0.1.17", "conf_v": "1.0.1.17",
            "sw_version": "1.0.1.17", "swVersion": "1.14.12.20",
            "ip": "192.0.2.4", "message": f"no answer from 192.0.2.5 or {NAME_HOST}",
            "status": [{"fw": "1.0.1.17", "error": "Cannot connect to host meter.example.com:80"}],
            "version_note": "set by 192.0.2.6", "serial_version": "SN-A01-0000",
            "by_device": {"aa:bb:cc:dd:ee:ff": 1, "sensor.meter_power": 2, NAME_HOST: 3}}
    out = scrub_data(data, {NAME_HOST})
    for key in ("version", "hub_version", "v", "conf_v", "sw_version", "swVersion"):
        assert out[key] == data[key], key
    assert out["status"][0]["fw"] == "1.0.1.17"
    assert out["ip"] == "<ip>" and out["message"] == "no answer from <ip> or <host>"
    assert out["status"][0]["error"] == "Cannot connect to host <host>:80"
    assert out["version_note"] == "set by <ip>"                 # not a version: masked as any text
    assert out["serial_version"] == "<serial>"
    assert out["by_device"] == {"<mac>": 1, "<entity>": 2, "<host>": 3}          # keys are masked too


async def test_han_diagnostics_keep_the_firmware_version(hass, mock_han):  # noqa: F811
    mock_han()
    entry = await setup_han(hass, {})
    out = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(out)
    assert out["device"]["status"]["version"] == "1.0.1.17" and out["device"]["config"]["v"] == "1.0.1.17"
    assert out["sensors"]["conf_v"] == "1.0.1.17"
    assert HOST not in text and "<ip>" not in text
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_hub_diagnostics_keep_the_firmware_version(hass, hub_api):  # noqa: F811
    entry = MockConfigEntry(domain=DOMAIN, data=entry_data(hub_version="1.14.12.20"), unique_id=HUB_ID)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["entry"]["data"]["hub_version"] == "1.14.12.20"
    assert HUB_IP not in json.dumps(out)


async def test_a_hub_name_in_the_coordinator_name_is_masked(hass, hub_api):  # noqa: F811
    async_setup_report(hass)          # a HAN or appliance learning keeps the warnings; a hub's are among them
    entry = MockConfigEntry(domain=DOMAIN, data=entry_data(hub_name="Home"), unique_id=HUB_ID)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    logging.getLogger("custom_components.cozify.hub.coordinator").error(
        "Error fetching cozify_Home data: Cannot connect to host %s:8893", HUB_IP)
    line = log_lines(hass)[-1]
    assert line.endswith("Error fetching cozify_<name> data: Cannot connect to host <host>:8893"), line


async def test_known_private_lists_hosts_titles_devices_and_areas(hass, mock_han):  # noqa: F811
    mock_han()
    entry = await setup_han(hass, {})
    hass.config_entries.async_update_entry(entry, title="Cozify HAN")
    MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: NAME_HOST}, title="Cozify HAN").add_to_hass(hass)
    hosts, names = known_private(hass)
    # the product's own names stay readable; the device named for its serial number is masked
    serial = f"Cozify HAN {HAN_INFO['serial']}"
    assert hosts == {HOST, NAME_HOST} and names == {serial}
    area = ar.async_get(hass).async_create("Home")
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0]
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    assert known_private(hass)[1] == {"Home", serial}             # the device's area
    dr.async_get(hass).async_update_device(device.id, area_id=None, name_by_user="SN-A01-0000")
    assert known_private(hass)[1] == {"SN-A01-0000", serial}      # the name the user gave the device
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def _warn_as_the_integration(title: str) -> None:
    """The two warnings that name an entry, as the integration logs them."""
    logging.getLogger("custom_components.cozify.han.coordinator").warning(
        "A different Cozify HAN answers at %s; %s waits for its own HAN", NAME_HOST, title)
    logging.getLogger("custom_components.cozify.energy.nilm_runtime").warning(
        "Appliance learning runs for another meter. It works for one meter at a time for now, so it stays off "
        "for %s", title)


def _check(made: dict) -> None:
    log = made["report"]["data"]["log"]
    assert any("answers at <host>; <name> waits" in line for line in log), log
    assert any("stays off for <name>" in line for line in log), log
    file_text = made["report"]["report"]["text"]
    body = parse_qs(urlparse(made["mailto"]).query)["body"][0]
    assert file_text == TEXT and f"What happened:\n{TEXT}" in body      # the user's own words, as written
    assert "Home Assistant" in body
    rest = json.dumps(made["report"]["data"], ensure_ascii=False)
    assert NAME_HOST not in rest and "Home" not in rest


async def test_the_han_report_masks_hosts_and_names_in_its_log_lines(hass, mock_han, tmp_path):  # noqa: F811
    assert await async_setup_component(hass, "http", {})
    mock_han()
    entry = await setup_han(hass, {"prefer_sse": True}, tmp_path)
    hass.config_entries.async_update_entry(entry, title="Home")
    MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: NAME_HOST}, title="Home").add_to_hass(hass)
    source = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_data_source")
    state = hass.states.get(source)
    hass.states.async_set(source, state.state, {**state.attributes,
                                                "last_error": f"Cannot connect to host {NAME_HOST}:80"})
    _warn_as_the_integration("Home")
    made = await han_report.async_build(hass, entry, "connection", "day", TEXT)
    _check(made)
    assert made["report"]["data"]["meter"]["stream"]["last_error"] == "Cannot connect to host <host>:80"
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_the_energy_report_masks_hosts_and_names_in_its_log_lines(hass, mock_meter, tmp_path):  # noqa: F811
    assert await async_setup_component(hass, "http", {})
    mock_meter()
    entry = await setup_energy(hass, {}, tmp_path)
    hass.config_entries.async_update_entry(entry, title="Home")
    MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: NAME_HOST}, title="Home").add_to_hass(hass)
    _warn_as_the_integration("Home")
    made = await energy_report.async_build(hass, entry, "other", "day", TEXT, True)
    _check(made)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
