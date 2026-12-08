"""Taking over the appliance learning of a Cozify HAN 1.1: the options, the database and the entities move,
and the entity ids (with their history) stay."""
import os

import pytest
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cozify import takeover as move
from custom_components.cozify.energy import takeover
from custom_components.cozify.energy.const import DOMAIN, TAKEOVER
from custom_components.cozify.energy.nilm.signatures import Cycle
from custom_components.cozify.energy.nilm.store import Store

from ..common import MockConfigEntry

HAN_ID = "han_entry_0001"
W = {"unit_of_measurement": "W", "device_class": "power"}
# What Cozify HAN 1.1 registered: its meter sensors and the learning entities ({entry id}_<suffix>)
METER_KEYS = ("pi_1", "pi_2", "pi_3", "pe_1", "pe_2", "pe_3", "r_1", "r_2", "r_3", "pi_0", "ic",
              "price_total_main", "cost_period")
LEARNING = {
    ("sensor", "nilm_status"): "sensor.cozify_han_appliance_learning_status",
    ("sensor", "nilm_unknown"): "sensor.cozify_han_unknown_appliance_events",
    ("select", "nilm_pick"): "select.cozify_han_event_to_name",
    ("button", "nilm_label"): "button.cozify_han_save_name",
    ("binary_sensor", "appliance_sauna"): "binary_sensor.cozify_han_sauna",
}
HAN_OPTIONS = {
    "appliance_learning": True, "update_interval": 10, "prefer_sse": True, "price_margin": 0.5,
    "appliance_mask_entities": ["sensor.wallbox_status"], "household_heating": "electric",
    "household_appliances": ["sauna"], "setup_done": True,
}


def _han_1_1(hass, tmp_path, options=None, entry_id=HAN_ID, title="Cozify HAN"):
    """A Cozify HAN 1.1 entry, its registry entries and its learning database, as an upgrade leaves them."""
    hass.config.config_dir = str(tmp_path)
    han = MockConfigEntry(domain="cozify_han", entry_id=entry_id, title=title, unique_id=f"uuid-{entry_id}",
                          data={"host": "192.0.2.10"}, options=HAN_OPTIONS if options is None else options)
    han.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=entry_id, name=title,
                                                 identifiers={("cozify_han", f"SN-A01-{entry_id[-4:]}")})
    reg = er.async_get(hass)
    for key in METER_KEYS:
        e = reg.async_get_or_create("sensor", "cozify_han", f"{entry_id}_{key}", config_entry=han, device_id=dev.id,
                                    suggested_object_id=f"{entry_id}_{key}")
        hass.states.async_set(e.entity_id, "100", W)
    learning = {}
    for (domain, suffix), entity_id in LEARNING.items():
        object_id = entity_id.split(".", 1)[1] if entry_id == HAN_ID else f"{entry_id}_{suffix}"
        learning[suffix] = reg.async_get_or_create(domain, "cozify_han", f"{entry_id}_{suffix}", config_entry=han,
                                                   device_id=dev.id, suggested_object_id=object_id).entity_id
        # after a restart Home Assistant shows an entity that nothing provides as restored and unavailable
        hass.states.async_set(learning[suffix], "unavailable", {"restored": True})
    db = tmp_path / ".storage" / f"cozify_han_appliances_{entry_id}.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(db)
    store.add_cycle(Cycle(1000.0, 2000.0, [2000.0, 2000.0, 2000.0]), label="Sauna", label_src="user", status="labeled")
    store.close()
    return han, learning, db


@pytest.fixture(autouse=True)
def han_without_network():
    """A Cozify HAN entry sets up as itself (the take-over first), only without a HAN on the network."""
    from custom_components.cozify import han

    async def setup(hass, entry):
        await move.async_take_over(hass, entry)
        coordinator = SimpleNamespace(data=None, last_update_success=True,
                                      async_add_listener=lambda update: (lambda: None))
        entry.runtime_data = SimpleNamespace(coordinator=coordinator)
        return True

    async def unload(hass, entry):
        return True

    with patch.object(han, "async_setup_entry", setup), patch.object(han, "async_unload_entry", unload):
        yield


async def _import_han(hass, old):
    """The old entry imported as a Cozify HAN entry of this integration (../takeover.py), and set up: the
    meter entities move to it, the learning entities stay behind for the energy entry."""
    data, options = move.import_entry(old)
    han = MockConfigEntry(domain=DOMAIN, title=old.title, unique_id=old.unique_id, data=data, options=options)
    han.add_to_hass(hass)
    assert await hass.config_entries.async_setup(han.entry_id)
    return han


async def _take_over(hass, han_id=HAN_ID):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU and "energy" in result["menu_options"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "energy"})
    assert result["type"] is FlowResultType.MENU and "energy_takeover" in result["menu_options"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "energy_takeover"})
    assert result["step_id"] == "energy_takeover"
    return await hass.config_entries.flow.async_configure(result["flow_id"], {TAKEOVER: han_id})


async def test_taking_over_moves_options_database_and_entities_and_keeps_the_ids(hass, tmp_path):
    old, learning, han_db = _han_1_1(hass, tmp_path)
    han = await _import_han(hass, old)
    reg = er.async_get(hass)
    # the HAN entry took the meter entities; the learning entities wait for the energy entry
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{han.entry_id}_pi_1") is not None
    assert reg.async_get(learning["nilm_pick"]).platform == "cozify_han"
    result = await _take_over(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Cozify HAN"
    await hass.async_block_till_done()
    entry = result["result"]

    # the learning options came along; the HAN's own options stayed behind
    assert entry.options["appliance_mask_entities"] == ["sensor.wallbox_status"]
    assert entry.options["household_heating"] == "electric" and entry.options["setup_done"] is True
    assert entry.options["history_step"] == 10
    assert "prefer_sse" not in entry.options and "price_margin" not in entry.options
    assert entry.data == {"kind": "energy", "source": "han", "meter_entry": han.entry_id,
                          "moved_from": HAN_ID}                          # the take-over is done

    # the database moved and holds what was learned
    assert not han_db.exists()
    rt = entry.runtime_data.nilm
    assert rt.store.path.endswith(f"cozify_appliances_{entry.entry_id}.db")
    assert [tuple(r) for r in rt.store.db.execute("SELECT label FROM cycles")] == [("Sauna",)]

    # the entities moved with their ids: history and automations stay as they were
    for (domain, suffix), entity_id in LEARNING.items():
        e = reg.async_get(entity_id)
        assert e.platform == DOMAIN and e.config_entry_id == entry.entry_id, entity_id
        assert e.unique_id == f"{entry.entry_id}_{suffix}"
        assert reg.async_get_entity_id(domain, "cozify_han", f"{HAN_ID}_{suffix}") is None
    status = hass.states.get("sensor.cozify_han_appliance_learning_status")
    assert status is not None and status.state != "unavailable" and "restored" not in status.attributes
    device, = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert reg.async_get(learning["nilm_pick"]).device_id == device.id
    # the HAN entry keeps its meter and cost entities
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{han.entry_id}_cost_period") is not None
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{han.entry_id}_pi_1") is not None
    # the old HAN's device, empty now, has let go of the old entry
    assert dr.async_entries_for_config_entry(dr.async_get(hass), HAN_ID) == []

    # a HAN taken over is not offered again
    assert takeover.candidates(hass) == []
    menu = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    menu = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy"})
    assert "energy_takeover" not in menu["menu_options"]


async def test_the_imported_han_offers_the_take_over_by_itself(hass, tmp_path):
    old, learning, _db = _han_1_1(hass, tmp_path)
    han = await _import_han(hass, old)
    await hass.async_block_till_done(wait_background_tasks=True)
    flow, = [f for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
             if f["context"]["source"] == "integration_discovery"]
    assert flow["step_id"] == "learning_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.data["meter_entry"] == han.entry_id and entry.data["moved_from"] == HAN_ID
    assert er.async_get(hass).async_get(learning["nilm_pick"]).platform == DOMAIN
    # offered once: importing again (a second start) does not ask again
    move._offer_learning(hass, old, han)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not [f for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
                if f["context"]["source"] == "integration_discovery"]


async def test_the_han_must_be_imported_first(hass, tmp_path):
    _han_1_1(hass, tmp_path)
    result = await _take_over(hass)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "han_first"}


async def test_a_han_that_still_runs_the_learning_is_refused(hass, tmp_path):
    old, _learning, han_db = _han_1_1(hass, tmp_path)
    await _import_han(hass, old)
    old.runtime_data = SimpleNamespace(nilm=object())             # Cozify HAN before 1.2.0, still learning
    result = await _take_over(hass)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "han_still_learning"}
    assert han_db.exists()
    old.runtime_data = SimpleNamespace(nilm=None)
    with patch.object(takeover, "entity_sources", return_value={LEARNING[("select", "nilm_pick")]: {}}):
        assert takeover.still_learning(hass, old) is True
    assert takeover.still_learning(hass, old) is False


async def test_a_han_without_its_meter_sensors_cannot_be_taken_over(hass, tmp_path):
    old, _learning, _db = _han_1_1(hass, tmp_path)
    han = await _import_han(hass, old)
    reg = er.async_get(hass)
    reg.async_remove(reg.async_get_entity_id("sensor", DOMAIN, f"{han.entry_id}_pi_2"))
    result = await _take_over(hass)
    assert result["errors"] == {"base": "meter_missing"}


async def test_the_list_can_change_while_the_form_is_open(hass, tmp_path):
    first, _learning, _db = _han_1_1(hass, tmp_path)
    other, _learning, _db = _han_1_1(hass, tmp_path, entry_id="han_entry_0002", title="Cozify HAN 2")
    await _import_han(hass, first)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "energy"})
    form = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "energy_takeover"})
    # meanwhile the second HAN is taken over in another window
    MockConfigEntry(domain=DOMAIN, data={"kind": "energy", "source": "han", "meter_entry": "x",
                                         TAKEOVER: other.entry_id}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {TAKEOVER: other.entry_id})
    assert result["errors"] == {"base": "nothing_to_take_over"}
    # ... and then the first one: nothing left to offer
    hass.config_entries.async_update_entry(first, options={"appliance_learning": False})
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {TAKEOVER: HAN_ID})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "nothing_to_take_over"


async def test_entities_still_in_use_wait_for_the_next_start(hass, tmp_path):
    old, _learning, _db = _han_1_1(hass, tmp_path)
    await _import_han(hass, old)
    busy = LEARNING[("sensor", "nilm_unknown")]
    # the HAN loaded one entity again after the flow had checked it
    with patch.object(takeover, "still_learning", return_value=False), \
            patch.object(takeover, "entity_sources", return_value={busy: {}}):
        result = await _take_over(hass)
        await hass.async_block_till_done()
    entry = result["result"]
    reg = er.async_get(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY             # waits instead of making a second entity
    assert reg.async_get(busy).platform == "cozify_han" and entry.data[TAKEOVER] == HAN_ID
    assert reg.async_get(LEARNING[("select", "nilm_pick")]).platform == DOMAIN
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_nilm_unknown") is None
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert reg.async_get(busy).platform == DOMAIN and TAKEOVER not in entry.data
    assert hass.states.get(busy) is not None and hass.states.get("sensor.cozify_energy_unknown_appliance_events") is None


async def test_an_entity_made_here_already_is_not_moved_over_it(hass, tmp_path):
    _han_1_1(hass, tmp_path)
    reg = er.async_get(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={"kind": "energy", "source": "han", "meter_entry": HAN_ID,
                                                 TAKEOVER: HAN_ID},
                            entry_id="energy_entry")
    entry.add_to_hass(hass)
    made = reg.async_get_or_create("sensor", DOMAIN, "energy_entry_nilm_status", config_entry=entry)
    await takeover.async_take_over(hass, entry)
    assert reg.async_get(LEARNING[("sensor", "nilm_status")]).platform == "cozify_han"     # left alone
    assert reg.async_get(made.entity_id).platform == DOMAIN
    assert TAKEOVER not in entry.data
    await takeover.async_take_over(hass, entry)                     # nothing to do any more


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


async def test_options_from_a_han_without_learning_settings(hass):
    han = MockConfigEntry(domain="cozify_han", options={"update_interval": "fast"}, minor_version=3)
    assert takeover.options_from(han) == {"entity_names": "language"}      # 1.1.1 and later: the language
    early = MockConfigEntry(domain="cozify_han", options={"update_interval": "fast"}, minor_version=1)
    assert takeover.options_from(early) == {"entity_names": "english"}     # before 1.1.1: English
    chosen = MockConfigEntry(domain="cozify_han", options={"entity_names": "english"}, minor_version=3)
    assert takeover.options_from(chosen) == {"entity_names": "english"}    # a choice of the user is kept
