"""Taking over the appliance learning of a Cozify HAN 1.1: the HAN entry imported from it learns by itself,
and the options, the database and the entities come along; the entity ids (with their history) stay."""
import os
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cozify import takeover as move
from custom_components.cozify.const import DOMAIN
from custom_components.cozify.energy import takeover
from custom_components.cozify.energy.learning import get
from custom_components.cozify.energy.nilm.signatures import Cycle
from custom_components.cozify.energy.nilm.store import Store

from ..common import MockConfigEntry
from .conftest import HAN_INFO, HOST

OLD_ID = "han_entry_0001"
W = {"unit_of_measurement": "W", "device_class": "power"}
METER_KEYS = ("pi_1", "pi_2", "pi_3", "pe_1", "pe_2", "pe_3", "r_1", "r_2", "r_3", "pi_0", "ic")
# What Cozify HAN 1.1 registered for the learning ({entry id}_<suffix>)
LEARNING = {
    ("sensor", "nilm_status"): "sensor.cozify_han_appliance_learning_status",
    ("sensor", "nilm_unknown"): "sensor.cozify_han_unknown_appliance_events",
    ("select", "nilm_pick"): "select.cozify_han_event_to_name",
    ("button", "nilm_label"): "button.cozify_han_save_name",
    ("binary_sensor", "appliance_sauna"): "binary_sensor.cozify_han_sauna",
}
OLD_OPTIONS = {
    "appliance_learning": True, "update_interval": 10, "prefer_sse": False, "price_margin": 0.5,
    "appliance_mask_entities": ["sensor.wallbox_status"], "household_heating": "electric",
    "household_appliances": ["sauna"], "setup_done": True,
}


def _han_1_1(hass, tmp_path, options=None):
    """A Cozify HAN 1.1 entry, its registry entries and its learning database, as an upgrade leaves them."""
    hass.config.config_dir = str(tmp_path)
    old = MockConfigEntry(domain="cozify_han", entry_id=OLD_ID, title="Cozify HAN", unique_id=HAN_INFO["uuid"],
                          data={"host": HOST}, options=OLD_OPTIONS if options is None else options)
    old.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=OLD_ID, name="Cozify HAN",
                                                 identifiers={("cozify_han", HAN_INFO["uuid"])})
    reg = er.async_get(hass)
    for key in METER_KEYS:
        reg.async_get_or_create("sensor", "cozify_han", f"{OLD_ID}_{key}", config_entry=old, device_id=dev.id)
    for (domain, suffix), entity_id in LEARNING.items():
        reg.async_get_or_create(domain, "cozify_han", f"{OLD_ID}_{suffix}", config_entry=old, device_id=dev.id,
                                suggested_object_id=entity_id.split(".", 1)[1])
        hass.states.async_set(entity_id, "unavailable", {"restored": True})
    db = tmp_path / ".storage" / f"cozify_han_appliances_{OLD_ID}.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(db)
    store.add_cycle(Cycle(1000.0, 2000.0, [2000.0, 2000.0, 2000.0]), label="Sauna", label_src="user", status="labeled")
    store.close()
    return old, db


def _imported(hass, old):
    data, options = move.import_entry(old)
    han = MockConfigEntry(domain=DOMAIN, title=old.title, unique_id=old.unique_id, data=data, options=options)
    han.add_to_hass(hass)
    return han


async def test_the_imported_han_takes_the_learning_over(hass, mock_han, tmp_path):
    mock_han()
    old, db = _han_1_1(hass, tmp_path)
    han = _imported(hass, old)
    # the learning options come with the HAN's own
    assert han.options["appliance_mask_entities"] == ["sensor.wallbox_status"]
    assert han.options["household_heating"] == "electric" and han.options["history_step"] == 10
    assert "appliance_learning" not in han.options
    assert await hass.config_entries.async_setup(han.entry_id)
    await hass.async_block_till_done()
    assert han.state is ConfigEntryState.LOADED

    # the database moved and holds what was learned
    assert not db.exists()
    learning = get(hass, han.entry_id)
    assert learning.nilm.store.path.endswith(f"cozify_appliances_{han.entry_id}.db")
    assert [tuple(r) for r in learning.nilm.store.db.execute("SELECT label FROM cycles")] == [("Sauna",)]

    # the entities moved with their ids, onto the HAN's device: history and automations stay as they were
    reg = er.async_get(hass)
    device, = dr.async_entries_for_config_entry(dr.async_get(hass), han.entry_id)
    for (domain, suffix), entity_id in LEARNING.items():
        e = reg.async_get(entity_id)
        assert e.platform == DOMAIN and e.config_entry_id == han.entry_id, entity_id
        assert e.unique_id == f"{han.entry_id}_{suffix}" and e.device_id == device.id
    status = hass.states.get("sensor.cozify_han_appliance_learning_status")
    assert status is not None and status.state != "unavailable" and "restored" not in status.attributes
    assert dr.async_entries_for_config_entry(dr.async_get(hass), OLD_ID) == []

    # a second start finds nothing more to do
    assert await hass.config_entries.async_reload(han.entry_id)
    await hass.async_block_till_done()
    assert han.state is ConfigEntryState.LOADED and get(hass, han.entry_id).nilm is not None


async def test_the_han_waits_while_the_old_one_still_learns(hass, mock_han, tmp_path):
    mock_han()
    old, db = _han_1_1(hass, tmp_path)
    han = _imported(hass, old)
    old.runtime_data = SimpleNamespace(nilm=object())             # Cozify HAN before 1.2.0, still learning
    await hass.config_entries.async_setup(han.entry_id)
    await hass.async_block_till_done()
    assert han.state is ConfigEntryState.SETUP_RETRY and db.exists()
    old.runtime_data = SimpleNamespace(nilm=None)
    with patch.object(takeover, "entity_sources", return_value={LEARNING[("select", "nilm_pick")]: {}}):
        assert takeover.still_learning(hass, old) is True
    assert takeover.still_learning(hass, old) is False


async def test_an_entity_made_here_already_is_not_moved_over_it(hass, tmp_path):
    old, _db = _han_1_1(hass, tmp_path)
    reg = er.async_get(hass)
    han = MockConfigEntry(domain=DOMAIN, data={"kind": "han", "host": HOST, "moved_from": OLD_ID}, entry_id="han")
    han.add_to_hass(hass)
    made = reg.async_get_or_create("sensor", DOMAIN, "han_nilm_status", config_entry=han)
    await takeover.async_take_over(hass, han)
    assert reg.async_get(LEARNING[("sensor", "nilm_status")]).platform == "cozify_han"     # left alone
    assert reg.async_get(made.entity_id).platform == DOMAIN
    assert reg.async_get(LEARNING[("select", "nilm_pick")]).platform == DOMAIN
    await takeover.async_take_over(hass, han)                       # nothing to do any more


async def test_an_entry_not_imported_from_a_han_has_nothing_to_take_over(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    other = MockConfigEntry(domain="other", entry_id="other")
    other.add_to_hass(hass)
    for data in ({}, {"moved_from": "other"}):
        await takeover.async_take_over(hass, MockConfigEntry(domain=DOMAIN, data=data))
    # the old entry already removed: only its database is looked for
    await takeover.async_take_over(hass, MockConfigEntry(domain=DOMAIN, data={"moved_from": "gone"}))


def test_the_database_moves_once_and_never_over_another(tmp_path):
    legacy = tmp_path / "cozify_han_appliances.db"
    legacy.write_bytes(b"old")
    (tmp_path / "cozify_han_appliances.db-wal").write_bytes(b"wal")
    target = str(tmp_path / "cozify_appliances_x.db")
    assert takeover.move_db([str(tmp_path / "missing.db"), str(legacy)], target) == str(legacy)
    assert os.path.exists(target) and os.path.exists(target + "-wal") and not legacy.exists()
    legacy.write_bytes(b"another")
    assert takeover.move_db([str(legacy)], target) is None          # the target wins
    assert legacy.exists()
    assert takeover.move_db([str(tmp_path / "missing.db")], str(tmp_path / "new.db")) is None


async def test_what_is_not_the_han_s_own_or_moved_already_is_left_alone(hass, tmp_path):
    """An interrupted move runs again: an entity made here already, another integration's entity and a device
    the old integration does not identify stay where they are."""
    old, _db = _han_1_1(hass, tmp_path)
    han = MockConfigEntry(domain=DOMAIN, data={"kind": "han", "host": HOST, "moved_from": OLD_ID}, entry_id="han")
    han.add_to_hass(hass)
    reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    foreign_device = dev_reg.async_get_or_create(config_entry_id=OLD_ID, identifiers={("other", "x")})
    foreign = reg.async_get_or_create("sensor", "other", "x", config_entry=old, device_id=foreign_device.id)
    made = reg.async_get_or_create("sensor", DOMAIN, "han_pi_1", config_entry=han)
    move._async_move(hass, old, han)
    assert reg.async_get(foreign.entity_id).platform == "other"
    assert reg.async_get_entity_id("sensor", "cozify_han", f"{OLD_ID}_pi_1") is not None     # left: made here
    assert reg.async_get(made.entity_id).platform == DOMAIN
    assert reg.async_get(LEARNING[("select", "nilm_pick")]).platform == "cozify_han"     # the learning's own way


async def test_a_han_imported_by_a_release_candidate_gets_the_learning_s_settings_once(hass, mock_han, tmp_path):
    """A release candidate imported the HAN without the learning's settings: they come at the next start, once;
    what is set on the HAN already wins."""
    mock_han()
    old, _db = _han_1_1(hass, tmp_path)
    han = MockConfigEntry(domain=DOMAIN, title="Cozify HAN", unique_id=old.unique_id,
                          data={"kind": "han", "host": HOST, "moved_from": OLD_ID},
                          options={"update_interval": 10, "prefer_sse": False, "household_heating": "heat_pump"})
    han.add_to_hass(hass)
    assert await hass.config_entries.async_setup(han.entry_id)
    await hass.async_block_till_done()
    assert han.options["appliance_mask_entities"] == ["sensor.wallbox_status"]
    assert han.options["household_appliances"] == ["sauna"] and han.options["history_step"] == 10
    assert han.options["household_heating"] == "heat_pump"           # the HAN's own answer stays
    assert han.data[takeover.LEARNING_OPTIONS_TAKEN] is True
    # once: a setting changed later is not overwritten at the next start
    hass.config_entries.async_update_entry(han, options={**han.options, "household_appliances": []})
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(han.entry_id)
    await hass.async_block_till_done()
    assert han.options["household_appliances"] == []
