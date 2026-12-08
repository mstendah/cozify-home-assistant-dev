"""Appliance learning is experimental: a failing start must not break the entry, and every meter learns alone."""
import os
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from ..common import MockConfigEntry

from custom_components.cozify.energy.const import DOMAIN
from custom_components.cozify.energy.dashboard import meters

from .conftest import METER_DATA
from .test_appliance_learning import _setup


async def test_a_failing_learning_start_leaves_the_entry_loaded(hass, mock_meter, tmp_path):
    mock_meter()
    with patch("custom_components.cozify.energy.nilm_runtime.Store", side_effect=OSError("disk full")):
        entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.nilm is None
    assert entry.runtime_data.live is None                      # nothing reads the meter for nobody
    assert [m["learning"] for m in meters(hass)] in ([], [False])


async def test_two_meters_learn_each_in_a_database_of_its_own(hass, mock_meter, tmp_path):
    mock_meter()
    first = await _setup(hass, {}, tmp_path)
    second = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={}, entry_id="second_entry")
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    assert second.state is ConfigEntryState.LOADED
    assert first.runtime_data.nilm is not None and second.runtime_data.nilm is not None
    first_db, second_db = first.runtime_data.nilm.store.path, second.runtime_data.nilm.store.path
    assert first_db != second_db
    # the first one is the main meter, the second a group circuit
    roles = {m["entry_id"]: m["role"] for m in meters(hass)}
    assert roles == {first.entry_id: "main", "second_entry": "group"}

    # unloading one leaves the other learning
    assert await hass.config_entries.async_unload(second.entry_id)
    await hass.async_block_till_done()
    assert first.runtime_data.nilm is not None and first.runtime_data.nilm.store.path == first_db
    assert os.path.basename(first_db) != os.path.basename(second_db)
