"""Entity names are English (the default) or follow Home Assistant's language, per the entity_names option.

An entry Cozify HAN made before 1.1.1 is imported with the English names it had in 1.0.14, one made from
1.1.1 on with the language it followed; an entry made here has English names unless the user chooses the
language (docs/ENTITY_NAMES_STANDARD.md). Entity ids are the same either way.
"""
import json
from pathlib import Path

from homeassistant.const import CONF_HOST
from homeassistant.helpers import entity_registry as er
from ..common import MockConfigEntry

from custom_components.cozify.han.const import DOMAIN, ENTITY_NAMES, NAMES_ENGLISH, NAMES_LANGUAGE
from custom_components.cozify import takeover
from custom_components.cozify.han.names import local as local_name
from custom_components.cozify.const import KIND, KIND_HAN, OLD_HAN_DOMAIN

from .conftest import HOST


def _power(hass, entry):
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_pi_0")
    return entity_id, hass.states.get(entity_id).attributes["friendly_name"]


async def _start(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_an_entry_from_before_1_1_1_keeps_english_names(hass, mock_han):
    """Cozify HAN 1.0.14 named its entities in English: an entry it made is imported with English names."""
    mock_han()
    hass.config.language = "fi"
    old = MockConfigEntry(domain=OLD_HAN_DOMAIN, data={CONF_HOST: HOST}, entry_id="old", version=1, minor_version=1)
    data, options = takeover.import_entry(old)
    assert options[ENTITY_NAMES] == NAMES_ENGLISH
    entry = MockConfigEntry(domain=DOMAIN, data=data, options=options, entry_id="new")   # the old one is gone
    await _start(hass, entry)
    entity_id, name = _power(hass, entry)
    assert name == "Cozify HAN SN-TEST Power Import Total" and entity_id.startswith("sensor.cozify_han_")


async def test_a_new_entry_has_english_names_in_every_language_and_the_option_switches_them(hass, mock_han):
    mock_han()
    hass.config.language = "fi"
    entry = MockConfigEntry(domain=DOMAIN, data={KIND: KIND_HAN, CONF_HOST: HOST}, entry_id="new")
    await _start(hass, entry)
    entity_id, name = _power(hass, entry)
    assert (entity_id, name) == ("sensor.cozify_han_power_import_total", "Cozify HAN SN-TEST Power Import Total")

    hass.config_entries.async_update_entry(entry, options={**entry.options, ENTITY_NAMES: NAMES_LANGUAGE})
    await hass.async_block_till_done()
    got_id, name = _power(hass, entry)
    assert got_id == entity_id and name.endswith("Tuontiteho yhteensä")        # the name follows, the id does not

    hass.config_entries.async_update_entry(entry, options={**entry.options, ENTITY_NAMES: NAMES_ENGLISH})
    await hass.async_block_till_done()
    assert _power(hass, entry) == (entity_id, "Cozify HAN SN-TEST Power Import Total")


async def test_an_entry_imported_from_1_1_1_or_later_keeps_the_language_it_followed(hass, mock_han):
    mock_han()
    hass.config.language = "sv"
    old = MockConfigEntry(domain=OLD_HAN_DOMAIN, data={CONF_HOST: HOST}, entry_id="later", version=1, minor_version=3)
    data, options = takeover.import_entry(old)
    assert options[ENTITY_NAMES] == NAMES_LANGUAGE
    entry = MockConfigEntry(domain=DOMAIN, data=data, options=options, entry_id="new")
    await _start(hass, entry)
    assert _power(hass, entry)[1].endswith("Total") is False


async def test_the_names_of_the_settings_and_alarm_entities_are_translated_to_both_languages():
    names = json.loads((Path(__file__).parents[2] / "custom_components/cozify/han/entity_names.json").read_text())
    assert set(names["sv"]) == set(names["fi"]) and len(names["sv"]) >= 110
    for english in ("Update Interval", "Price Margin", "Electricity Tax", "Fuse Overload", "Live Stream",
                    "Advanced Dashboard", "Appliance Type", "Shared Library"):
        assert english in names["sv"] and english in names["fi"], english
    assert local_name("Cozify HAN Live Stream", "sv") == "Cozify HAN Direktström"
    assert local_name("Cozify HAN Live Stream", "fi-FI") == "Cozify HAN Suora virta"
    assert local_name("Cozify HAN Live Stream", "de") == "Cozify HAN Live Stream"


async def test_an_explicit_choice_survives_the_import(hass, mock_han):
    mock_han()
    hass.config.language = "sv"
    old = MockConfigEntry(domain=OLD_HAN_DOMAIN, data={CONF_HOST: HOST}, entry_id="chosen", version=1, minor_version=1,
                          options={ENTITY_NAMES: NAMES_LANGUAGE})
    data, options = takeover.import_entry(old)
    assert options[ENTITY_NAMES] == NAMES_LANGUAGE
    other = MockConfigEntry(domain=OLD_HAN_DOMAIN, data={CONF_HOST: HOST}, version=1, minor_version=1,
                            options={ENTITY_NAMES: NAMES_LANGUAGE})
    assert takeover.import_entry(other)[1][ENTITY_NAMES] == NAMES_LANGUAGE
    entry = MockConfigEntry(domain=DOMAIN, data=data, options=options, entry_id="new")
    await _start(hass, entry)
    assert not _power(hass, entry)[1].endswith("Total")
