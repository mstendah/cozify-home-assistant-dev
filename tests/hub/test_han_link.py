"""A HAN behind the hub that a Cozify HAN entry also shows is one device, and the hub's per-phase
meter readings for the meters it does show itself."""
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.cozify.hub.han_link import han_serial, hub_device

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, entry_data

DOMAIN = "cozify"
pytestmark = pytest.mark.usefixtures("han_offline")
SERIAL = "SN-A01-0000"  # placeholder
HAN_UUID = "00000000-0000-0000-0000-0000000000aa"

HAN_READER = {"name": f"Cozify HAN ({SERIAL})", "type": "HAN_READER", "manufacturer": "Cozify",
              "model": f"HAN {SERIAL}",
              "capabilities": {"values": ["MEASURE_POWER", "PHASE_P", "RSSI"]},
              "state": {"type": "STATE_POWER_METER", "activePower": 1500, "totalPower": 12345.6,
                        "phaseP": [500, 400, 600], "rssi": -60, "reachable": True}}
METER_3EM = {"name": "3EM", "type": "POWER_METER", "manufacturer": "Shelly", "model": "3EM-63",
             "capabilities": {"values": ["MEASURE_POWER", "PHASE_P", "PHASE_I", "PHASE_U"]},
             "state": {"type": "STATE_POWER_METER", "activePower": 900, "phaseP": [100, 300, 500],
                       "phaseI": [0.5, 1.3, 2.2], "phaseU": [230.1, 229.8, 231.0], "reachable": True}}


@pytest.fixture
def meters(hub_api):
    hub_api["get_devices"].return_value = {**DEVICES, "dev-han": HAN_READER, "dev-3em": METER_3EM}
    return hub_api


def _han_entry(hass, *, disabled=False):
    """A Cozify HAN entry and its device for the same reader."""
    han = MockConfigEntry(domain=DOMAIN, unique_id=HAN_UUID, data={"kind": "han", "host": "192.0.2.80"},
                          disabled_by=ConfigEntryDisabler.USER if disabled else None)
    han.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=han.entry_id, identifiers={(DOMAIN, HAN_UUID)}, name="Cozify HAN",
        manufacturer="Cozify", model="HAN Reader", serial_number=SERIAL)
    return han, device


async def _setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _own(hass, entry):
    return hub_device(hass, entry.entry_id, "dev-han")


def _ids(hass, entry):
    return {e.unique_id: e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


def test_the_serial_number_is_read_from_the_model_or_the_name():
    assert han_serial({"model": "HAN sn-a01-0000"}) == SERIAL
    assert han_serial({"model": "HAN", "name": f"Cozify HAN ({SERIAL})"}) == SERIAL
    assert han_serial({"model": "HAN", "name": "Cozify HAN (han-683C)"}) is None


async def test_per_phase_power_current_and_voltage(hass, meters):
    entry = await _setup(hass)
    ids = _ids(hass, entry)
    for key, value in (("phase_power_1", "100"), ("phase_power_3", "500"), ("phase_current_2", "1.3"),
                       ("phase_voltage_3", "231.0")):
        assert hass.states.get(ids[f"hub_dev-3em_{key}"].entity_id).state == value
    assert hass.states.get(ids["hub_dev-3em_phase_power_1"].entity_id).attributes["unit_of_measurement"] == "W"
    assert hass.states.get(ids["hub_dev-3em_phase_current_1"].entity_id).attributes["unit_of_measurement"] == "A"
    assert hass.states.get(ids["hub_dev-3em_phase_voltage_1"].entity_id).attributes["unit_of_measurement"] == "V"
    assert "hub_dev-3em_phase_current_1" in ids and "hub_dev-han_phase_current_1" not in ids  # only what the hub reports


async def test_a_reader_only_behind_the_hub_is_a_device_of_its_own(hass, meters):
    entry = await _setup(hass)
    ids = _ids(hass, entry)
    assert {"hub_dev-han_active_power", "hub_dev-han_total_power", "hub_dev-han_phase_power_2", "hub_dev-han_rssi"} <= set(ids)
    device = dr.async_get(hass).async_get(ids["hub_dev-han_active_power"].device_id)
    assert device.identifiers == {(DOMAIN, "hub_dev-han")}
    assert not ids["hub_dev-han_rssi"].hidden_by


async def test_a_reader_the_han_integration_shows_gets_only_hidden_status_entities(hass, meters):
    _, han_device = _han_entry(hass)
    entry = await _setup(hass)
    ids = _ids(hass, entry)
    assert {k for k in ids if k.startswith("hub_dev-han_")} == {"hub_dev-han_rssi"}  # no second set of measurements
    rssi = ids["hub_dev-han_rssi"]
    assert rssi.device_id == han_device.id  # on the HAN integration's device
    assert rssi.hidden_by is er.RegistryEntryHider.INTEGRATION
    assert _own(hass, entry) is None
    assert "hub_dev-3em_active_power" in ids  # other meters are untouched


async def test_a_disabled_han_entry_does_not_count(hass, meters):
    _han_entry(hass, disabled=True)
    entry = await _setup(hass)
    assert "hub_dev-han_active_power" in _ids(hass, entry)


async def test_the_hubs_own_device_goes_when_the_han_integration_is_added_later(hass, meters):
    entry = await _setup(hass)
    assert _own(hass, entry) is not None
    _, han_device = _han_entry(hass)  # the registry event reloads the hub
    await hass.async_block_till_done()
    ids = _ids(hass, entry)
    learning = {k for k in ids if k.startswith(("hub_dev-han_nilm_", "hub_dev-han_appliance_"))}
    assert {k for k in ids if k.startswith("hub_dev-han_")} - learning == {"hub_dev-han_rssi"}
    # the reader's learning is kept, off the device, for its Cozify HAN entry to take over (energy/takeover.py)
    assert learning and all(ids[k].device_id is None for k in learning)
    assert ids["hub_dev-han_rssi"].device_id == han_device.id
    assert ids["hub_dev-han_rssi"].hidden_by is er.RegistryEntryHider.INTEGRATION  # it was visible before the link
    assert _own(hass, entry) is None


async def test_the_reader_gets_its_own_device_again_when_the_han_integration_goes(hass, meters):
    han, han_device = _han_entry(hass)
    entry = await _setup(hass)
    await hass.config_entries.async_remove(han.entry_id)
    await hass.async_block_till_done()
    ids = _ids(hass, entry)
    assert "hub_dev-han_active_power" in ids
    own = _own(hass, entry)
    assert own is not None and ids["hub_dev-han_active_power"].device_id == own.id
    assert ids["hub_dev-han_rssi"].hidden_by is None  # shown again


async def test_a_users_own_hiding_is_kept(hass, meters):
    han, _ = _han_entry(hass)
    entry = await _setup(hass)
    rssi = _ids(hass, entry)["hub_dev-han_rssi"]
    er.async_get(hass).async_update_entity(rssi.entity_id, hidden_by=er.RegistryEntryHider.USER)
    await hass.config_entries.async_remove(han.entry_id)
    await hass.async_block_till_done()
    assert _ids(hass, entry)["hub_dev-han_rssi"].hidden_by is er.RegistryEntryHider.USER


async def test_a_users_show_survives_a_reload(hass, meters):
    _han_entry(hass)
    entry = await _setup(hass)
    rssi = _ids(hass, entry)["hub_dev-han_rssi"]
    er.async_get(hass).async_update_entity(rssi.entity_id, hidden_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _ids(hass, entry)["hub_dev-han_rssi"].hidden_by is None


async def test_a_reported_uuid_decides_over_the_serial(hass, hub_api):
    other = {**HAN_READER, "uuid": "00000000-0000-0000-0000-0000000000bb"}  # same serial in the name, other uuid
    hub_api["get_devices"].return_value = {**DEVICES, "dev-han": other}
    _han_entry(hass)
    entry = await _setup(hass)
    assert "hub_dev-han_active_power" in _ids(hass, entry)


async def test_a_burst_of_registry_events_reloads_once(hass, meters):
    entry = await _setup(hass)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        _han_entry(hass)
        dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "x")})
        await hass.async_block_till_done()
    assert reload.call_count == 1


async def test_a_reader_without_a_serial_links_by_uuid(hass, hub_api):
    reader = {**HAN_READER, "name": "Cozify HAN", "model": "HAN", "uuid": HAN_UUID}
    hub_api["get_devices"].return_value = {**DEVICES, "dev-han": reader}
    _, han_device = _han_entry(hass)
    entry = await _setup(hass)
    ids = _ids(hass, entry)
    assert {k for k in ids if k.startswith("hub_dev-han_")} == {"hub_dev-han_rssi"}
    assert ids["hub_dev-han_rssi"].device_id == han_device.id
