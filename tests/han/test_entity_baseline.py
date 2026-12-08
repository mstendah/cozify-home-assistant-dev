"""Existing Cozify HAN entities keep their unique ids, entity ids and names (English).

Same idea as tests/hub/test_identity.py: ``fixtures/entity_baseline.json`` records what a release made; every
later release must still make all of it, unchanged. New entities may be added; none may change or go.

To record the file again after a deliberate addition (never to hide a change): ``COZIFY_RECORD_BASELINE=1
pytest tests/han/test_entity_baseline.py``; the diff must show only added lines.
"""
import json
import os
from pathlib import Path

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.cozify.han.const import DOMAIN, ENTITY_NAMES, NAMES_ENGLISH, NAMES_LANGUAGE

from .conftest import setup_han

BASELINE = Path(__file__).parent / "fixtures" / "entity_baseline.json"


def snapshot(hass, entry) -> dict:
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    entities = {}
    for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        state = hass.states.get(e.entity_id)
        entities[e.unique_id.removeprefix(f"{entry.entry_id}_")] = {
            "platform": e.domain,
            "entity_id": e.entity_id,
            "original_name": e.original_name,
            "friendly_name": state.attributes.get("friendly_name") if state else None,
            "device_class": e.original_device_class,
            "entity_category": e.entity_category.value if e.entity_category else None,
            "unit": e.unit_of_measurement,
        }
    devices = {}
    for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        devices[sorted(i for _, i in d.identifiers)[0]] = {"name": d.name, "manufacturer": d.manufacturer,
                                                            "model": d.model}
    return {"entities": dict(sorted(entities.items())), "devices": devices}


@pytest.fixture
async def made(hass, mock_han):
    mock_han()
    hass.config.language = "en"
    return await setup_han(hass, {})


def test_the_baseline_covers_the_platforms_of_the_han():
    base = json.loads(BASELINE.read_text())
    assert {e["platform"] for e in base["entities"].values()} >= {"sensor", "binary_sensor", "select", "number", "switch"}
    assert len(base["entities"]) > 20


async def test_every_recorded_entity_is_still_made_unchanged(hass, made):
    now = snapshot(hass, made)
    if os.environ.get("COZIFY_RECORD_BASELINE"):
        BASELINE.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
    base = json.loads(BASELINE.read_text())
    assert not sorted(set(base["entities"]) - set(now["entities"])), "entities removed"
    changed = {k: (v, now["entities"][k]) for k, v in base["entities"].items() if v != now["entities"][k]}
    assert not changed, changed


@pytest.mark.parametrize("language", ["sv", "fi"])
@pytest.mark.parametrize("names", [NAMES_ENGLISH, NAMES_LANGUAGE])
async def test_the_ids_are_the_same_in_every_language_and_mode(hass, mock_han, language, names):
    mock_han()
    hass.config.language = language
    entry = await setup_han(hass, {ENTITY_NAMES: names})
    base = json.loads(BASELINE.read_text())["entities"]
    now = snapshot(hass, entry)["entities"]
    assert {k: now[k]["entity_id"] for k in base} == {k: v["entity_id"] for k, v in base.items()}


async def test_a_reload_keeps_every_entity(hass, made):
    before = snapshot(hass, made)
    assert await hass.config_entries.async_reload(made.entry_id)
    await hass.async_block_till_done()
    assert snapshot(hass, made) == before
