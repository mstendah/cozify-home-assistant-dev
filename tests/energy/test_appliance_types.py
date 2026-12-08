"""Appliance types, make and model: the fixed list, the optional fields, and where they are kept.

The select ``nilm_category`` keeps its eight groups (state values unchanged); the 21 types are only in the new
selects ``nilm_type`` and ``nilm_edit_type``.
"""
import json
from pathlib import Path

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.cozify import takeover as top_takeover
from custom_components.cozify.energy import appliance_types, naming, takeover
from custom_components.cozify.energy.const import DOMAIN
from custom_components.cozify.energy.naming import CATEGORIES, category_of_type, guess_type

from .test_appliance_learning import _setup
from .test_dashboard import KETTLE, _feed, _press

ROOT = Path(__file__).parents[2] / "custom_components" / "cozify"
PICK = "select.cozify_energy_event_to_name"
NAME = "text.cozify_energy_appliance_name"
CATEGORY = "select.cozify_energy_appliance_category"
TYPE = "select.cozify_energy_event_type"
MAKE = "text.cozify_energy_event_make"
MODEL = "text.cozify_energy_event_model"
OTHER = "text.cozify_energy_event_other_type"
EDIT = "select.cozify_energy_appliance_to_change"
EDIT_TYPE = "select.cozify_energy_appliance_type"
EDIT_MAKE = "text.cozify_energy_appliance_make"
EDIT_MODEL = "text.cozify_energy_appliance_model"
EDIT_OTHER = "text.cozify_energy_appliance_other_type"
NEW_NAME = "text.cozify_energy_new_appliance_name"
RENAME = "button.cozify_energy_rename_appliance"


# --- the list ---------------------------------------------------------------------------------------

def test_the_list_has_21_types_and_each_belongs_to_a_known_group():
    assert len(appliance_types.TYPES) == 21 and appliance_types.TYPE_KEYS[-1] == "other"
    assert set(appliance_types.TYPES.values()) <= set(CATEGORIES)
    assert naming.TYPE_KEYS is appliance_types.TYPE_KEYS


def test_the_catalogue_kinds_and_the_types_map_both_ways():
    assert appliance_types.TYPE_KIND[appliance_types.KIND_TYPE["washer"]] == "washer"
    assert all(t in appliance_types.TYPES for t in appliance_types.KIND_TYPE.values())


def test_every_word_list_entry_belongs_to_a_type():
    words = json.loads((ROOT / "energy" / "nilm" / "library" / "words.json").read_text(encoding="utf-8"))["types"]
    assert set(words) <= set(appliance_types.TYPE_KEYS) and all(words.values())


@pytest.mark.parametrize("name, kind", [
    ("Washing machine", "washing_machine"), ("Kitchen dishwasher", "dishwasher"), ("Sauna", "sauna_heater"),
    ("Living room TV", "tv"), ("EV charger", "ev_charger"), ("Floor heating", "floor_heating"),
    ("Tvättmaskinen", "washing_machine"), ("Kuivausrumpu", "tumble_dryer"),      # words users type: data
    ("Shed tool", "other"), ("", "other"), ("Butvarm", "other"),                  # "tv" must start a word
])
def test_a_type_is_guessed_from_the_name(name, kind):
    assert guess_type(name) == kind


def test_the_group_of_a_type():
    assert category_of_type("oven") == "kitchen" and category_of_type("freezer") == "cooling"
    assert category_of_type("other") == "other" and category_of_type(None) == "other"
    assert category_of_type("tv") == "other"
    assert category_of_type("garden sauna") == "sauna"           # a type typed in is read like a name


# --- the entities -----------------------------------------------------------------------------------

async def test_the_new_entities_exist_and_the_category_select_is_unchanged(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    reg = er.async_get(hass)
    for key, entity_id in (("nilm_type", TYPE), ("nilm_make", MAKE), ("nilm_model", MODEL),
                           ("nilm_type_custom", OTHER), ("nilm_edit_type", EDIT_TYPE), ("nilm_edit_make", EDIT_MAKE),
                           ("nilm_edit_model", EDIT_MODEL), ("nilm_edit_type_custom", EDIT_OTHER)):
        assert reg.async_get(entity_id).unique_id == f"{entry.entry_id}_{key}"
    assert hass.states.get(CATEGORY).attributes["options"] == CATEGORIES            # the eight groups
    assert hass.states.get(TYPE).attributes["options"] == appliance_types.TYPE_KEYS
    assert hass.states.get(TYPE).state == "other"
    assert hass.states.get(EDIT_TYPE).state == "unavailable" and hass.states.get(EDIT_MAKE).state == "unavailable"
    assert hass.states.get(MAKE).state == ""


async def _pick_event(hass, entry):
    rt = await _feed(hass, entry, KETTLE)
    option = hass.states.get(PICK).attributes["options"][1]
    await hass.services.async_call("select", "select_option", {"entity_id": PICK, "option": option}, blocking=True)
    return rt


async def _set(hass, entity_id, value):
    domain = entity_id.split(".")[0]
    key = "value" if domain == "text" else "option"
    await hass.services.async_call(domain, "set_value" if domain == "text" else "select_option",
                                   {"entity_id": entity_id, key: value}, blocking=True)


async def test_name_an_event_with_type_make_and_model(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _pick_event(hass, entry)
    await _set(hass, NAME, "Corner oven")
    await _set(hass, TYPE, "oven")
    await _set(hass, MAKE, " Acme ")
    await _set(hass, MODEL, "X-1")
    assert hass.states.get(MAKE).state == "Acme" and hass.states.get(CATEGORY).state == "other"
    await _press(hass, "button.cozify_energy_name_event")
    await hass.async_block_till_done()
    assert rt.appliances() == {"Corner oven": "kitchen"}              # the type decides the group
    assert entry.options["described"] == [{"name": "Corner oven", "model": "Acme X-1", "text": "", "brand": "Acme",
                                           "type": "oven"}]
    assert rt.details_of("Corner oven") == {"make": "Acme", "model": "X-1", "type": "oven"}
    assert (hass.states.get(TYPE).state, hass.states.get(MAKE).state, hass.states.get(NAME).state) == ("other", "", "")


async def test_a_type_typed_in_is_read_like_a_name_and_kept_as_written(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _pick_event(hass, entry)
    await _set(hass, NAME, "Cabin heater")
    await _set(hass, TYPE, "other")
    await _set(hass, OTHER, "garden sauna")
    assert hass.states.get(OTHER).state == "garden sauna"
    await _press(hass, "button.cozify_energy_name_event")
    await hass.async_block_till_done()
    assert rt.appliances() == {"Cabin heater": "sauna"}
    assert entry.options["described"][0]["type"] == "garden sauna"
    await _set(hass, OTHER, "")                                       # emptied: back to other
    assert hass.states.get(TYPE).state == "other"


async def test_without_type_make_or_model_nothing_is_stored_and_the_category_stays_as_chosen(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _pick_event(hass, entry)
    await _set(hass, NAME, "Shed tool")
    await _set(hass, CATEGORY, "heating")
    await _press(hass, "button.cozify_energy_name_event")
    await hass.async_block_till_done()
    assert rt.appliances() == {"Shed tool": "heating"} and "described" not in entry.options


async def test_the_type_is_suggested_from_the_suggestion_and_from_a_one_tap_name(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = entry.runtime_data.nilm
    rt.stats = {**rt.stats, "unknown_events": [
        {"id": 7, "start": 1735682400, "end": 1735682600, "power_w": 2100, "phases": 1, "suggestion": "Dishwasher",
         "choices": ["Washing machine"]}]}
    rt.async_pick(7)
    await hass.async_block_till_done()
    assert hass.states.get(TYPE).state == "dishwasher"
    rt.async_set_naming(type="other")
    from unittest.mock import patch
    with patch.object(rt, "async_label_picked", return_value="Washing machine"):
        await rt.async_choose(0)
    assert rt.naming["type"] == "washing_machine"


# --- the appliance picked for a change ----------------------------------------------------------------

async def _named(hass, entry, name="Corner oven"):
    rt = await _pick_event(hass, entry)
    await _set(hass, NAME, name)
    await _press(hass, "button.cozify_energy_name_event")
    await hass.async_block_till_done()
    return rt


async def test_picking_an_appliance_fills_in_what_is_known_and_save_keeps_it(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _named(hass, entry)
    await _set(hass, EDIT, "Corner oven")
    assert (hass.states.get(EDIT_TYPE).state, hass.states.get(NEW_NAME).state) == ("oven", "Corner oven")  # guessed
    assert hass.states.get(EDIT_MAKE).state == ""
    await _set(hass, EDIT_TYPE, "microwave_oven")
    await _set(hass, EDIT_MAKE, "Acme")
    await _set(hass, EDIT_MODEL, "M-2")
    await _set(hass, NEW_NAME, "Counter microwave")
    await _press(hass, RENAME)
    await hass.async_block_till_done()
    assert rt.appliances() == {"Counter microwave": "kitchen"}
    assert entry.options["described"] == [{"name": "Counter microwave", "model": "Acme M-2", "text": "", "brand": "Acme",
                                           "type": "microwave_oven"}]
    assert rt.editing == rt._blank_edit()
    await _set(hass, EDIT, "Counter microwave")                         # the saved details come back
    assert (hass.states.get(EDIT_MAKE).state, hass.states.get(EDIT_MODEL).state) == ("Acme", "M-2")


async def test_the_group_follows_a_new_type_only_for_an_appliance_you_named(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _named(hass, entry, "Spare freezer box")
    assert rt.appliances()["Spare freezer box"] == "cooling"
    await _set(hass, EDIT, "Spare freezer box")
    await _set(hass, EDIT_TYPE, "sauna_heater")
    await _press(hass, RENAME)
    await hass.async_block_till_done()
    assert rt.appliances() == {"Spare freezer box": "sauna"}
    await _set(hass, EDIT, "Spare freezer box")
    await _set(hass, EDIT_TYPE, "other")
    await _set(hass, EDIT_OTHER, "kiln")
    await _press(hass, RENAME)
    await hass.async_block_till_done()
    assert entry.options["described"][0]["type"] == "kiln"


async def test_saving_without_changes_keeps_the_options_clean(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _named(hass, entry, "Shed tool")
    await _set(hass, EDIT, "Shed tool")
    await _press(hass, RENAME)
    await hass.async_block_till_done()
    assert "described" not in entry.options and rt.appliances() == {"Shed tool": "other"}
    rt.async_pick_edit(None)
    assert rt.editing == rt._blank_edit()
    rt.async_pick_edit("Nothing like this")
    assert rt.editing["name"] is None


async def test_details_are_removed_when_everything_is_emptied(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = entry.runtime_data.nilm
    await rt.async_save_details("Oven", "Acme", "Z", kind="oven")
    assert entry.options["described"][0]["model"] == "Acme Z"
    await rt.async_save_details("Oven", "", "", kind="other")
    assert entry.options["described"] == []
    await rt.async_save_details("Oven", "", "")                         # nothing to keep: nothing made
    assert entry.options["described"] == []
    await rt.async_save_details("Oven", "Acme", "Z", kind="oven")
    await rt.async_save_details("Stove", "Acme", "Z", old="Oven", kind="oven")      # renamed with its details
    assert [d["name"] for d in entry.options["described"]] == ["Stove"]


# --- where the details come from -----------------------------------------------------------------------

async def test_details_come_from_the_description_the_catalogue_or_the_household(hass, mock_meter, tmp_path):
    mock_meter()
    options = {"appliance_learning": True, "described": [
        {"name": "Washer", "model": "Miele WMH 121 WPS", "text": ""},                  # make and model in one field
        {"name": "Cellar freezer", "brand": "Acme", "model": "Acme F-9", "type": "freezer", "text": ""},
        {"name": "Hall light", "model": "", "text": "nothing known"},
    ], "household_models": {"oven": "Acme O-5", "dishwasher": "Acme D-1"}}
    entry = await _setup(hass, options, tmp_path)
    rt = entry.runtime_data.nilm
    rt.appliances = lambda: {"Washer": "laundry", "Cellar freezer": "cooling", "Hall light": "other",
                             "Oven": "kitchen", "Dishwasher": "kitchen", "Second oven": "kitchen", "Fridge": "cooling"}
    assert rt.details_of("Washer") == {"make": "Miele", "model": "WMH 121 WPS", "type": "washing_machine"}
    assert rt.details_of("Cellar freezer") == {"make": "Acme", "model": "F-9", "type": "freezer"}   # make removed
    assert rt.details_of("Hall light") == {"make": "", "model": "", "type": None}
    assert rt.details_of("Dishwasher") == {"make": "", "model": "Acme D-1", "type": "dishwasher"}   # from the household
    assert rt.details_of("Oven")["model"] == "" and rt.details_of("Second oven")["model"] == ""    # two ovens: no guess
    rt.appliances = lambda: {"Oven": "kitchen", "Fridge": "cooling"}
    assert rt.details_of("Oven") == {"make": "", "model": "Acme O-5", "type": "oven"}                 # the only one
    assert rt.details_of("Fridge") == {"make": "", "model": "", "type": None}


async def test_a_description_of_the_same_kind_is_borrowed_only_when_it_is_the_only_one(hass, mock_meter, tmp_path):
    mock_meter()
    options = {"appliance_learning": True, "described": [
        {"name": "Washing machine", "brand": "Acme", "model": "Acme W-3", "type": "washing_machine", "text": ""}]}
    entry = await _setup(hass, options, tmp_path)
    rt = entry.runtime_data.nilm
    rt.appliances = lambda: {"Laundry machine": "laundry"}
    rt.appliances = lambda: {"Washer in the cellar": "laundry"}
    assert rt.details_of("Washer in the cellar") == {"make": "Acme", "model": "W-3", "type": "washing_machine"}
    rt.appliances = lambda: {"Washer in the cellar": "laundry", "Washer upstairs": "laundry"}
    assert rt.details_of("Washer in the cellar")["make"] == ""          # two of a kind: nothing is guessed


# --- an appliance seen in its own temperature -----------------------------------------------------------

async def test_a_fridge_seen_in_its_temperature_can_be_renamed_but_not_onto_another_name(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = entry.runtime_data.nilm
    rt.thermal = {"Fridge": {"entity": "sensor.fridge_temp", "power_w": 40, "kwh": 0.2, "cost": None, "pattern": None,
                             "running": False, "runs_today": 3, "day": 0}}
    await rt.hass.async_add_executor_job(rt.store.add_usage, [("2020-01-01", "Other box", 1.0, None)])
    rt.appliances = lambda: {"Fridge": "cooling", "Other box": "cooling"}
    with pytest.raises(ServiceValidationError) as err:
        await rt.async_rename("Fridge", "Other box")
    assert err.value.translation_key == "name_taken"
    rt.appliances = lambda: {n: "cooling" for n in (*rt.thermal, "Other box")}
    await rt.async_rename("Fridge", "Kitchen fridge")
    assert list(rt.thermal) == ["Kitchen fridge"] and rt._meter_names["sensor.fridge_temp"] == "Kitchen fridge"
    await rt.async_rename("Kitchen fridge", "Kitchen fridge")          # the same name is no clash
    assert rt.store.meter_names() == {"sensor.fridge_temp": "Kitchen fridge"}


# --- ids and take-over ---------------------------------------------------------------------------------

NEW_ENERGY_KEYS = ("nilm_type", "nilm_make", "nilm_model", "nilm_type_custom", "nilm_edit_type", "nilm_edit_make",
                   "nilm_edit_model", "nilm_edit_type_custom")


def test_the_new_keys_are_learning_keys_and_the_han_keys_are_not(hass):
    """A Cozify HAN 1.1 learning take-over moves the keys that start with a learning prefix and no other: the new
    appliance keys must be among them, and none of the HAN's own keys may be. The HAN entry also holds its
    learning's entities (energy/learning.py): those are the learning keys, moved with the learning."""
    assert takeover.LEARNING_PREFIXES == top_takeover.HAN_LEARNING_PREFIXES == ("nilm_", "appliance_")
    assert all(key.startswith(takeover.LEARNING_PREFIXES) for key in NEW_ENERGY_KEYS)
    han_keys = json.loads((Path(__file__).parents[1] / "han" / "fixtures" / "entity_baseline.json").read_text())["entities"]
    old = type("E", (), {"entry_id": "OLD"})()
    new = type("E", (), {"entry_id": "NEW"})()
    own = [key for key in han_keys if not key.startswith(takeover.LEARNING_PREFIXES)]
    assert own and set(NEW_ENERGY_KEYS) <= set(han_keys) - set(own)     # made by the HAN's learning
    for key in own:
        assert top_takeover.han_unique_id(old, new, f"OLD_{key}") == f"NEW_{key}", key
    for key in NEW_ENERGY_KEYS:
        assert top_takeover.han_unique_id(old, new, f"OLD_{key}") is None, key


async def test_every_entity_key_the_learning_makes_is_a_learning_key(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    await _named(hass, entry, "Kitchen oven")
    keys = {e.unique_id[len(entry.entry_id) + 1:] for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id)}
    assert set(NEW_ENERGY_KEYS) <= keys and "appliance_kitchen_oven" in keys
    assert all(k.startswith(takeover.LEARNING_PREFIXES) for k in keys), keys
    assert DOMAIN == "cozify"
