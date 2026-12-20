"""Teaching shared between the learnings of one home."""
import sqlite3
from unittest.mock import patch

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.cozify.energy import teaching
from custom_components.cozify.energy.const import HAN_DOMAIN
from custom_components.cozify.energy.nilm.signatures import Cycle
from custom_components.cozify.energy.nilm.store import Store, signature_id

from .test_runtime_misc import _setup


def cycle(watts, n_dur=600.0):
    return Cycle(0.0, n_dur, [watts / 3] * 3, [0, 0, 0], 0.0)


def teach(store, name, watts, times=1):
    for _ in range(times):
        store.learn(signature_id(name), name, "sauna", cycle(watts))


@pytest.fixture
def stores(tmp_path):
    made = [Store(tmp_path / f"{k}.db") for k in ("a", "b", "shared")]
    yield made
    for s in made:
        s.close()


def names(store):
    return sorted((r["name"], round(r["power_w"]), r["n"]) for r in store.personal_rows())


def test_what_one_learning_taught_reaches_the_other_and_never_counts_twice(stores):
    a, b, shared = stores
    teach(a, "Sauna heater", 6900, times=3)
    assert teaching.sync(a, shared) == (False, True)
    assert teaching.sync(b, shared) == (True, False)
    assert names(b) == [("Sauna heater", 6900, 3)]
    # passing it around again changes nothing, and counts no example twice
    for s in (a, b, a, b):
        assert teaching.sync(s, shared) == (False, False)
    assert names(a) == names(b) == names(shared) == [("Sauna heater", 6900, 3)]


def test_the_version_taught_more_often_wins_and_other_power_levels_are_kept(stores):
    a, b, shared = stores
    teach(a, "Sauna heater", 6900, times=2)
    teach(b, "Sauna heater", 6900, times=5)
    teach(b, "Sauna heater", 3400, times=1)                 # one element on: a power level of its own
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    teaching.sync(a, shared)
    assert names(a) == names(b) == [("Sauna heater", 3400, 1), ("Sauna heater", 6900, 5)]


def test_wrong_guesses_and_not_the_same_answers_are_shared(stores):
    a, b, shared = stores
    a.db.execute("INSERT INTO wrong VALUES ('sig', '3:40')")
    a.db.commit()
    a.add_not_same("plug", "Kettle")
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    assert b.wrong_pairs() == {("sig", "3:40")} and b.not_same() == {("plug", "Kettle")}


def test_a_rejected_name_is_shared_and_taking_it_back_is_too(stores):
    a, b, shared = stores
    a.db.execute("INSERT INTO rejected VALUES ('Dryer')")
    a.db.commit()
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    assert b.rejected() == {"Dryer"}
    b.allow("Dryer")                                  # taken back in b
    teaching.sync(b, shared)
    teaching.sync(a, shared)
    assert a.rejected() == set() and shared.rejected() == set()
    b.db.execute("INSERT INTO rejected VALUES ('Fan')")   # rejected in b meanwhile
    b.db.commit()
    teaching.sync(b, shared)
    teaching.sync(a, shared)
    assert a.rejected() == {"Fan"}


def test_the_shared_teaching_never_takes_cycles_with_it(stores):
    a, b, shared = stores
    a.add_cycle(cycle(2000.0), label="Kettle", label_src="user", status="user")
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    assert b.count("new") == 0 and b.last_by_label() == {}


def test_a_database_of_another_integration_is_read_without_changing_it(tmp_path):
    old = tmp_path / "old.db"
    db = sqlite3.connect(old)         # an older schema: no rise, no split, no wrong or not_same table
    db.executescript("CREATE TABLE personal (id TEXT PRIMARY KEY, name TEXT, category TEXT, phases INTEGER,"
                     " power_w REAL, power_var REAL, dur_min REAL, dur_max REAL, n INTEGER);"
                     "INSERT INTO personal VALUES ('p1','Sauna heater','sauna',3,6900,0,60,3600,7);"
                     "CREATE TABLE rejected (name TEXT PRIMARY KEY); INSERT INTO rejected VALUES ('Fan');")
    db.commit()
    db.close()
    before = old.read_bytes()
    data = teaching.read_database(str(old))
    assert old.read_bytes() == before
    assert data["wrong"] == [] and data["rejected"] == ["Fan"] and data["personal"][0]["n"] == 7
    shared = Store(tmp_path / "shared.db")
    assert teaching.adopt(shared, data) is True and teaching.adopt(shared, data) is False
    assert names(shared) == [("Sauna heater", 6900, 7)] and shared.rejected() == {"Fan"}
    shared.close()
    assert teaching.read_database(str(tmp_path / "missing.db"))["personal"] == []


def test_a_home_is_the_meter_identity_and_homes_never_meet(tmp_path):
    from types import SimpleNamespace
    han = SimpleNamespace(host=SimpleNamespace(unique_id="uuid-1", data={"kind": "han"}))
    hub = SimpleNamespace(host=SimpleNamespace(unique_id="hub-1", data={"kind": "hub"}), device_id="dev-3em")
    other = SimpleNamespace(host=SimpleNamespace(unique_id="x", data={"kind": "energy"}))
    assert teaching.home_key(han) == "uuid-1" and teaching.home_key(hub) == "hub-1_dev-3em"
    assert teaching.home_key(other) is None and teaching.home_key(SimpleNamespace()) is None
    hub.device_id = None
    assert teaching.home_key(hub) is None


async def test_a_learning_in_a_home_shares_with_the_production_teaching(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    # production's database, as the Cozify HAN 1.x kept it
    prod = Store(tmp_path / ".storage" / f"{HAN_DOMAIN}_appliances_han1.db")
    teach(prod, "Sauna heater", 6900, times=4)
    prod.close()
    with patch.object(teaching, "home_key", return_value="uuid-1"), \
            patch.object(teaching, "production_databases",
                         return_value=[str(tmp_path / ".storage" / f"{HAN_DOMAIN}_appliances_han1.db")]):
        first = await rt.async_share_teaching()
        assert first["imported"] and first["changed_here"]
        assert [s.name for s in rt.engine.library.sigs if s.source == "personal"] == ["Sauna heater"]
        # taught here later: shared, and a reading of production again adds nothing
        await hass.async_add_executor_job(teach, rt.store, "Jura", 1400, 2)
        second = await rt.async_share_teaching(import_production=True)
        assert second["changed_shared"] and not second["imported"]
        listed = await hass.async_add_executor_job(
            lambda: [r["name"] for r in _shared(hass, "uuid-1").personal_rows()])
        assert sorted(listed) == ["Jura", "Sauna heater"]


def _shared(hass, key):
    return Store(teaching.shared_path(hass, key))


async def test_a_signal_from_another_learning_of_the_home_makes_this_one_look(hass, mock_meter, tmp_path):
    from homeassistant.helpers.dispatcher import async_dispatcher_send
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    seen = []

    async def share(announce=True, import_production=False):
        seen.append(announce)
        return {"changed_here": True}

    refreshed = []

    async def changed(share=True):
        refreshed.append(share)

    with patch.object(teaching, "home_key", return_value="uuid-1"):
        rt._unsub.clear()
        rt._watch_teaching()
        with patch.object(rt, "async_share_teaching", share), patch.object(rt, "async_appliances_changed", changed):
            async_dispatcher_send(hass, teaching.SIGNAL, "uuid-1", id(rt))       # its own: ignored
            async_dispatcher_send(hass, teaching.SIGNAL, "other-home", 1)        # another home: ignored
            async_dispatcher_send(hass, teaching.SIGNAL, "uuid-1", 1)
            await hass.async_block_till_done()
    assert seen == [False] and refreshed == [False]      # it refreshes, and does not announce back
    with patch.object(teaching, "home_key", return_value=None):
        before = len(rt._unsub)
        rt._watch_teaching()
        assert len(rt._unsub) == before


async def test_labelling_shares_what_was_taught_and_never_fails_for_it(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    with patch.object(rt, "async_share_teaching", side_effect=OSError("disk full")):
        await rt.async_appliances_changed()
    assert entry.state.value == "loaded"


async def test_the_import_action_reads_production_again(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    with patch.object(entry.runtime_data.nilm.__class__, "async_share_teaching",
                      return_value={"shared": True}) as share:
        result = await hass.services.async_call("cozify", "import_teaching", {}, blocking=True,
                                                return_response=True)
    assert result == {"shared": True} and share.await_args.kwargs == {"import_production": True}


async def test_a_learning_without_a_home_shares_nothing(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    assert await entry.runtime_data.nilm.async_share_teaching() == {"shared": False}


def test_teaching_is_added_to_the_production_database_after_a_backup_and_nothing_is_deleted(tmp_path):
    path = tmp_path / "prod.db"
    db = sqlite3.connect(path)          # the older schema, with a signature of its own and a rejected name
    db.executescript("CREATE TABLE personal (id TEXT PRIMARY KEY, name TEXT, category TEXT, phases INTEGER,"
                     " power_w REAL, power_var REAL, dur_min REAL, dur_max REAL, n INTEGER);"
                     "INSERT INTO personal VALUES ('k','Kettle','kitchen',1,2000,0,60,200,9);"
                     "INSERT INTO personal VALUES ('s','Sauna heater','sauna',3,6900,0,60,3600,2);"
                     "CREATE TABLE rejected (name TEXT PRIMARY KEY); INSERT INTO rejected VALUES ('Own');")
    db.commit()
    db.close()
    data = {"personal": [{"id": "s2", "name": "Sauna heater", "category": "sauna", "phases": 3, "power_w": 6900,
                          "power_var": 0, "dur_min": 60, "dur_max": 3600, "n": 6, "rise": 1.0},
                         {"id": "j", "name": "Jura", "category": "kitchen", "phases": 1, "power_w": 1400,
                          "power_var": 0, "dur_min": 30, "dur_max": 90, "n": 3, "rise": 0.0},
                         {"id": "kk", "name": "Kettle", "category": "kitchen", "phases": 1, "power_w": 2000,
                          "n": 1}],
            "wrong": [["sig", "3:40"]], "not_same": [], "rejected": ["Fan"]}
    done = teaching.write_database(str(path), data)
    assert done["personal"] == 2 and done["other"] == 1 and done["backup"].startswith(str(path))
    assert sqlite3.connect(done["backup"]).execute("SELECT COUNT(*) FROM personal").fetchone() == (2,)
    rows = sqlite3.connect(path).execute("SELECT name, power_w, n FROM personal ORDER BY name").fetchall()
    assert rows == [("Jura", 1400.0, 3), ("Kettle", 2000.0, 9), ("Sauna heater", 6900.0, 6)]
    assert sorted(r[0] for r in sqlite3.connect(path).execute("SELECT name FROM rejected")) == ["Fan", "Own"]
    assert teaching.write_database(str(tmp_path / "none.db"), data)["backup"] is None
    again = teaching.write_database(str(path), data)
    assert again["personal"] == 0 and again["other"] == 0


async def test_the_production_action_adds_the_shared_teaching_to_its_database(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    prod = tmp_path / ".storage" / f"{HAN_DOMAIN}_appliances_han1.db"
    Store(prod).close()
    await hass.async_add_executor_job(teach, rt.store, "Jura", 1400, 2)
    with patch.object(teaching, "home_key", return_value="uuid-1"), \
            patch.object(teaching, "production_databases", return_value=[str(prod)]):
        result = await hass.services.async_call("cozify", "teach_production", {}, blocking=True,
                                                return_response=True)
    assert result["production"][0]["personal"] == 1
    assert sqlite3.connect(prod).execute("SELECT name FROM personal").fetchall() == [("Jura",)]
    with patch.object(teaching, "home_key", return_value=None):
        assert await rt.async_teach_production() == {"shared": False}


def test_a_rename_reaches_the_others_and_the_old_name_does_not_come_back(stores):
    a, b, shared = stores
    teach(a, "Heater", 6900, times=3)
    cid = b.add_cycle(cycle(6900.0), label="Heater", label_src="user", status="labelled")
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    # renamed in a, as the runtime does it (its own signatures are rebuilt from its events; none here)
    a.teaching_do("rename", "Heater", "Sauna heater")
    a.teaching_note("rename", "Heater", "Sauna heater")
    assert teaching.sync(a, shared) == (False, True)
    assert teaching.sync(b, shared)[0] is True
    assert names(a) == names(b) == names(shared) == [("Sauna heater", 6900, 3)]
    assert b.get_cycle(cid)[1]["label"] == "Sauna heater"           # b's own events follow the new name
    for s in (a, b, a):
        assert teaching.sync(s, shared) == (False, False)


def test_a_removal_reaches_the_others_and_teaching_it_again_later_counts(stores):
    a, b, shared = stores
    teach(a, "Fan", 300, times=2)
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    a.forget_label("Fan")
    a.teaching_do("forget", "Fan")
    a.teaching_note("forget", "Fan")
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    assert names(a) == names(b) == names(shared) == [] and b.rejected() == {"Fan"}
    b.allow("Fan")
    teach(b, "Fan", 300, times=1)                   # taught again: it is back everywhere
    teaching.sync(b, shared)
    teaching.sync(a, shared)
    assert names(a) == [("Fan", 300, 1)] and a.rejected() == set()


def test_a_rename_onto_an_existing_name_keeps_one_signature_per_power_level_and_a_new_group_is_shared(stores):
    a, b, shared = stores
    teach(a, "Heater", 6900, times=2)
    teach(a, "Sauna heater", 6800, times=5)
    teach(a, "Sauna heater", 3400, times=1)
    a.teaching_do("rename", "Heater", "Sauna heater")
    assert names(a) == [("Sauna heater", 3400, 1), ("Sauna heater", 6800, 5)]
    a.teaching_do("category", "Sauna heater", "heating")
    a.teaching_note("category", "Sauna heater", "heating")
    teach(b, "Sauna heater", 6800, times=9)
    teaching.sync(b, shared)
    teaching.sync(a, shared)
    teaching.sync(b, shared)
    assert {r["category"] for r in b.personal_rows()} == {"heating"}
    a.teaching_do("rename", "x", None)              # nothing to do with: nothing happens
    assert len(a.personal_rows()) == 2


async def test_a_rename_a_removal_and_a_new_group_in_the_dashboard_are_noted_for_the_others(hass, mock_meter, tmp_path):
    import time
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    now = time.time()
    cid = rt.store.add_cycle(Cycle(now - 600, now - 300, [0.0, 0.0, 900.0], [0, 0, 0], 0.0))
    await hass.async_add_executor_job(rt.engine.label, cid, "Heater", "heating")
    await rt.async_appliances_changed()
    await rt.async_rename("Heater", "Garage heater")
    await hass.async_add_executor_job(rt._set_category, "Garage heater", "other")
    await rt.async_forget("Garage heater")
    assert rt.store.teaching_pending() == [("rename", "Heater", "Garage heater"), ("category", "Garage heater", "other"),
                                           ("forget", "Garage heater", None)]


async def test_the_production_databases_are_those_of_the_same_home(hass):
    from ..common import MockConfigEntry
    MockConfigEntry(domain="cozify_han", unique_id="uuid-1", entry_id="p1").add_to_hass(hass)
    MockConfigEntry(domain="cozify_han", unique_id="uuid-2", entry_id="p2").add_to_hass(hass)
    assert teaching.production_databases(hass, "uuid-1") == [hass.config.path(".storage/cozify_han_appliances_p1.db")]


async def test_the_status_action_lists_what_each_holds_and_changes_nothing(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    assert await rt.async_teaching_status() == {"shared": False}
    prod = tmp_path / ".storage" / "cozify_han_appliances_p1.db"
    store = Store(prod)
    teach(store, "Sauna heater", 6900, times=4)
    store.close()
    before = prod.read_bytes()
    broken = tmp_path / ".storage" / "broken.db"
    broken.mkdir()
    await hass.async_add_executor_job(teach, rt.store, "Jura", 1400, 2)
    with patch.object(teaching, "home_key", return_value="uuid-1"), \
            patch.object(teaching, "production_databases", return_value=[str(prod), str(broken)]):
        first = await hass.services.async_call("cozify", "teaching_status", {}, blocking=True, return_response=True)
        assert first["shared_file"] is None and first["here"][0]["name"] == "Jura"
        assert first["production"][0]["appliances"] == [
            {"name": "Sauna heater", "phases": 3, "power_w": 6900, "times_taught": 4}]
        assert "error" in first["production"][1]
        await rt.async_share_teaching()
        second = await rt.async_teaching_status()
    assert [r["name"] for r in second["shared_file"]["appliances"]] == ["Jura", "Sauna heater"]
    assert prod.read_bytes() == before


def test_the_survey_counts_the_teaching_in_every_appliance_database(tmp_path):
    a = Store(tmp_path / "cozify_appliances_one.db")
    teach(a, "Sauna heater", 6900, times=2)
    teach(a, "Sauna heater", 3400, times=1)
    a.add_cycle(cycle(2000.0), label="Kettle", label_src="user", status="labelled")
    a.close()
    old = sqlite3.connect(tmp_path / "other_appliances.db")          # left behind, with another layout
    old.executescript("CREATE TABLE personal (id TEXT PRIMARY KEY, name TEXT);")
    old.close()
    (tmp_path / "broken_appliances_x.db").write_bytes(b"not a database")
    (tmp_path / "unrelated.db").write_bytes(b"")
    got = {r["database"]: r for r in teaching.survey(str(tmp_path))}
    assert set(got) == {"cozify_appliances_one.db", "other_appliances.db", "broken_appliances_x.db"}
    one = got["cozify_appliances_one.db"]
    assert (one["signatures"], one["names"], one["events"], one["events_named_by_user"]) == (2, 1, 1, 1)
    assert got["other_appliances.db"]["signatures"] == 0 and "not readable" in got["other_appliances.db"]["events"]
    assert "not readable" in str(got["broken_appliances_x.db"].get("signatures", "")) or "error" in got["broken_appliances_x.db"]


async def test_a_taught_name_the_list_does_not_show_can_be_removed_by_name(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, tmp_path)
    rt = entry.runtime_data.nilm
    other = Store(tmp_path / "other.db")
    teach(other, "Garage charger", 10500, times=1)
    await hass.async_add_executor_job(teach, rt.store, "Sauna heater", 6900, 2)
    with patch.object(teaching, "home_key", return_value="uuid-1"), \
            patch.object(teaching, "production_databases", return_value=[]):
        shared = Store(teaching.shared_path(hass, "uuid-1"))
        teaching.sync(other, shared)
        await rt.async_share_teaching()
        assert ("Garage charger", 10500, 1) in names(rt.store)
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call("cozify", "forget_teaching", {"name": "Nothing"}, blocking=True,
                                           return_response=True)
        got = await hass.services.async_call("cozify", "forget_teaching", {"name": "Garage charger"}, blocking=True,
                                             return_response=True)
        assert got == {"removed": "Garage charger", "signatures": 1}
        assert names(rt.store) == [("Sauna heater", 6900, 2)]
        # the entry that taught it loses it too, and it does not come back
        teaching.sync(other, shared)
        await rt.async_share_teaching()
        assert names(other) == names(shared) == names(rt.store) == [("Sauna heater", 6900, 2)]
        assert "Garage charger" in other.rejected()
        shared.close()
    other.close()
