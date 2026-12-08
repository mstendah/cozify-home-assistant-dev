"""Unloading an entry stops what it started; a reload brings everything back."""
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState

from custom_components.cozify.energy.const import DOMAIN

from ..common import MockConfigEntry
from .conftest import METER_DATA

UNKNOWN = "sensor.cozify_energy_unknown_appliance_events"


async def _setup(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={}, entry_id="unload_entry")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_unload_stops_learning_and_the_readings_and_reload_restores_them(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    data = entry.runtime_data
    rt, live = data.nilm, data.live
    assert rt is not None and live is not None
    assert live._unsub

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert data.nilm is None and data.live is None and not live._unsub     # the meter is not followed any more
    assert "unload_entry" not in hass.data[DOMAIN]["learnings"]  # not a learning meter any more
    assert not _usable(rt.store.db)                              # the learning database is closed
    assert hass.states.get(UNKNOWN).state == "unavailable"

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.nilm is not None and entry.runtime_data.nilm is not rt
    assert hass.states.get(UNKNOWN).state not in ("unavailable", "unknown")


async def test_learning_keeps_running_when_the_platforms_refuse_to_unload(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    with patch.object(hass.config_entries, "async_unload_platforms", AsyncMock(return_value=False)):
        assert not await hass.config_entries.async_unload(entry.entry_id)
    assert entry.runtime_data.nilm is rt
    # the entry cannot be unloaded after a failed unload: stop what runs, so no timer is left behind
    entry.runtime_data.live.stop()
    await rt.async_stop()
    await hass.async_block_till_done()


async def test_options_reload_the_entry_but_other_updates_do_not(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    hass.config_entries.async_update_entry(entry, data={**entry.data, "note": 1})
    await hass.async_block_till_done()
    assert entry.runtime_data.nilm is rt
    hass.config_entries.async_update_entry(entry, options={"appliance_auto_hints": False})
    await hass.async_block_till_done()
    assert entry.runtime_data.nilm is not rt


def _usable(db) -> bool:
    try:
        db.execute("SELECT 1")
    except Exception:  # noqa: BLE001 - sqlite3.ProgrammingError on a closed database
        return False
    return True
