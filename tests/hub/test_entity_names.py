"""Entity names: English by default, the language of Home Assistant on request, ids always English.

The reference is ``fixtures/entity_baseline.json``: every entity the hub made before names became translations,
with its entity id and name. docs/ENTITY_NAMES_STANDARD.md is the rule these tests hold the integration to.
"""
import json

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.hub.entity import EntityNamesMixin

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, entry_data
from .test_families import RULE, call
from .test_identity import BASELINE, EXTRA_DEVICES, SCENES, _snapshot

DOMAIN = "cozify"


async def make(hass, hub_http, language="en", **options):
    hass.config.language = language
    hub_http.answers["devices"] = {**DEVICES, **EXTRA_DEVICES}
    hub_http.answers["scenes"] = SCENES
    hub_http.answers["rules"] = {"rule-1": RULE}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), title="Cozify HUB", options=options)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def names(hass, entry):
    snap = _snapshot(hass, entry)["entities"]
    return {uid: (e["entity_id"], e["friendly_name"]) for uid, e in snap.items()}


@pytest.mark.parametrize("language", ["en", "sv", "fi"])
async def test_the_default_is_english_names_and_english_ids_in_every_language(hass, hub_http, language):
    entry = await make(hass, hub_http, language)
    base = json.loads(BASELINE.read_text())["entities"]
    got = names(hass, entry)
    for uid, expected in base.items():
        assert got[uid] == (expected["entity_id"], expected["friendly_name"]), (language, uid)


@pytest.mark.parametrize("language", ["sv", "fi"])
async def test_the_option_gives_the_language_and_the_ids_stay(hass, hub_http, language):
    entry = await make(hass, hub_http, language, entity_names="language")
    base = json.loads(BASELINE.read_text())["entities"]
    got = names(hass, entry)
    assert {uid: got[uid][0] for uid in base} == {uid: e["entity_id"] for uid, e in base.items()}  # ids: English
    english = {uid: e["friendly_name"] for uid, e in base.items()}
    changed = {uid for uid in base if got[uid][1] != english[uid]}
    assert {"hub_dev-multi_temperature", "hub_dev-multi_humidity", "hub_dev-multi_motion",
            "hub_dev-plug_active_power", "hub_dev-door_open"} <= changed
    assert not [uid for uid in base if uid.startswith("hub_scene_") and got[uid][1] != english[uid]]  # the hub's text
    expected = {"sv": ("Temperatur", "Luftfuktighet", "Rörelse"), "fi": ("Lämpötila", "Kosteus", "Liike")}[language]
    state = hass.states
    ids = {uid: eid for uid, (eid, _) in got.items()}
    assert tuple(state.get(ids[f"hub_dev-multi_{k}"]).attributes["friendly_name"].removeprefix("Hall sensor ")
                 for k in ("temperature", "humidity", "motion")) == expected


async def test_the_option_without_a_translation_for_the_language_falls_back_to_english(hass, hub_http):
    entry = await make(hass, hub_http, "de", entity_names="language")
    base = json.loads(BASELINE.read_text())["entities"]
    got = names(hass, entry)
    assert all(got[uid] == (e["entity_id"], e["friendly_name"]) for uid, e in base.items())


async def test_a_name_the_user_gave_is_never_touched(hass, hub_http):
    entry = await make(hass, hub_http, "sv", entity_names="language")
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, "hub_dev-multi_temperature")
    registry.async_update_entity(entity_id, name="My own name")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    # device + own name, or the own name alone where an older Home Assistant leaves the device out
    assert hass.states.get(entity_id).attributes["friendly_name"] in ("Hall sensor My own name", "My own name")
    assert registry.async_get(entity_id).entity_id == entity_id


async def test_rule_names_have_a_translated_prefix_and_the_users_own_text(hass, hub_http):
    entry = await make(hass, hub_http, "sv", entity_names="language")
    got = names(hass, entry)
    entity_id = got[f"hub_{HUB_ID}_rule_rule-1"][0]
    assert entity_id.endswith("rule_night_light") and got[f"hub_{HUB_ID}_rule_rule-1"][1].endswith("Regel: Night light")


async def test_changing_the_option_renames_and_keeps_the_ids(hass, hub_http):
    entry = await make(hass, hub_http, "sv")
    before = names(hass, entry)
    hass.config_entries.async_update_entry(entry, options={"entity_names": "language"})
    await hass.async_block_till_done()
    after = names(hass, entry)
    assert {uid: v[0] for uid, v in after.items()} == {uid: v[0] for uid, v in before.items()}
    assert after["hub_dev-multi_temperature"][1] != before["hub_dev-multi_temperature"][1]
    hass.config_entries.async_update_entry(entry, options={"entity_names": "english"})
    await hass.async_block_till_done()
    assert names(hass, entry) == before


async def test_every_translated_name_has_a_text_in_all_languages(hass, hub_http):
    """No entity of the fixture hub is named by its key: a missing text would show the key's fallback."""
    entry = await make(hass, hub_http, "fi", entity_names="language")
    keys = [e.translation_key for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
            if e.translation_key]
    assert len(keys) > 40
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if entity.translation_key:
            assert hass.states.get(entity.entity_id).attributes["friendly_name"], entity.entity_id


def test_the_private_member_the_mixin_overrides_exists_in_this_core():
    """The mixin overrides ``_name_internal``; if a release of Home Assistant renames it, this fails first (CI runs
    the six releases). The platform's English translations are checked by the tests above: with Home Assistant in
    Swedish they would show Swedish names by default if the core did not have them."""
    from homeassistant.helpers.entity import Entity

    assert callable(getattr(Entity, "_name_internal", None))


def test_a_core_without_the_english_translations_keeps_the_language_names():
    class Platform:
        domain = "sensor"

    class Plain(EntityNamesMixin):
        platform_data = Platform()

    assert Plain()._english() is None
    assert EntityNamesMixin()._english() is None  # no platform at all


async def test_an_entry_from_before_the_option_keeps_following_the_language(hass, hub_api):
    """Entries of 1.0.0-rc1 (minor version 1) have no stored setting and followed the language: they still do."""
    from custom_components.cozify.const import ENTITY_NAMES, NAMES_LANGUAGE
    from custom_components.cozify.const import DOMAIN
    from ..common import MockConfigEntry
    from .conftest import HUB_ID, entry_data
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), minor_version=1)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.minor_version == 2 and entry.options[ENTITY_NAMES] == NAMES_LANGUAGE
