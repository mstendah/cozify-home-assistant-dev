"""Appliance learning entity names are English by default and follow the language of Home Assistant on
request (docs/ENTITY_NAMES_STANDARD.md); the entity ids are made from the English names either way."""
import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.energy.const import DOMAIN, ENTITY_NAMES, NAMES_ENGLISH, NAMES_LANGUAGE

from ..common import MockConfigEntry
from .conftest import METER_DATA
from .test_appliance_learning import _setup

UNKNOWN = "sensor.cozify_energy_unknown_appliance_events"
PICK = "select.cozify_energy_event_to_name"


def _ids(hass):
    return {e.unique_id.removeprefix("nilm_entry_"): e.entity_id for e in er.async_get(hass).entities.values()
            if e.platform == DOMAIN}


@pytest.mark.parametrize("language", ["en", "sv", "fi"])
async def test_the_default_is_english_names_and_english_ids_in_every_language(hass, mock_meter, tmp_path, language):
    hass.config.language = language
    mock_meter()
    await _setup(hass, {}, tmp_path)
    ids = _ids(hass)
    assert ids["nilm_unknown"] == UNKNOWN and ids["nilm_pick"] == PICK
    assert hass.states.get(UNKNOWN).attributes["friendly_name"] == "Cozify Energy Unknown appliance events"


async def test_the_option_gives_the_language_and_the_ids_stay(hass, mock_meter, tmp_path):
    hass.config.language = "fi"
    mock_meter()
    entry = await _setup(hass, {ENTITY_NAMES: NAMES_LANGUAGE}, tmp_path)
    ids = _ids(hass)
    assert ids["nilm_unknown"] == UNKNOWN and ids["nilm_pick"] == PICK          # from the English name
    assert hass.states.get(UNKNOWN).attributes["friendly_name"] == "Cozify Energy Tuntemattomat laitetapahtumat"

    hass.config_entries.async_update_entry(entry, options={**entry.options, ENTITY_NAMES: NAMES_ENGLISH})
    await hass.async_block_till_done()
    assert _ids(hass) == ids                                                    # flipping never changes an id
    assert hass.states.get(UNKNOWN).attributes["friendly_name"] == "Cozify Energy Unknown appliance events"


async def test_an_entry_without_the_option_is_english(hass, mock_meter, tmp_path):
    hass.config.language = "sv"
    mock_meter()
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={}, entry_id="nilm_entry")
    entry.add_to_hass(hass)
    hass.config.config_dir = str(tmp_path)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(UNKNOWN).attributes["friendly_name"] == "Cozify Energy Unknown appliance events"


async def test_a_name_the_user_gave_is_never_touched(hass, mock_meter, tmp_path):
    hass.config.language = "fi"
    mock_meter()
    entry = await _setup(hass, {ENTITY_NAMES: NAMES_LANGUAGE}, tmp_path)
    registry = er.async_get(hass)
    registry.async_update_entity(UNKNOWN, name="My own name")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    # the device name and the own name, or the own name alone where an older Home Assistant leaves the device out
    assert hass.states.get(UNKNOWN).attributes["friendly_name"] in ("Cozify Energy My own name", "My own name")


async def test_the_options_menu_offers_the_names_and_saves_the_choice(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"entity_names": NAMES_ENGLISH}, tmp_path)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "names" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "names"})
    assert result["step_id"] == "names"
    schema_default = next(iter(result["data_schema"].schema)).default()
    assert schema_default == NAMES_ENGLISH
    result = await hass.config_entries.options.async_configure(result["flow_id"], {ENTITY_NAMES: NAMES_LANGUAGE})
    assert result["type"].value == "create_entry" and result["data"][ENTITY_NAMES] == NAMES_LANGUAGE
    await hass.async_block_till_done()
