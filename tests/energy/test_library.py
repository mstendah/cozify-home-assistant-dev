"""The shared appliance library: what a file may contain, the pull (dormant until a repository is set, quiet when
offline or malformed) and how the entries reach the learning without replacing what is built in."""
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.util import dt as dt_util
from ..common import MockConfigEntry, async_fire_time_changed

from custom_components.cozify.const import DOMAIN
from custom_components.cozify.energy import library_core as core
from custom_components.cozify.energy import library_sync as sync

from .conftest import METER_DATA
from .test_appliance_learning import _setup

GOOD = {"type": "sauna_heater", "brand": "Example", "model": "X1", "phases": 3, "power_w": [2300, 2300, 2300],
        "reactive_ratio": 0.02, "duration_min": [5, 60], "n": 14, "meter": "phases"}
FILE = {"schema": 1, "signatures": [GOOD]}
URL = "https://raw.githubusercontent.com/example/library/main/" + core.LIBRARY_PATH


def _bytes(data):
    return json.dumps(data).encode()


# --- the file -------------------------------------------------------------------------------------------

def test_no_repository_is_set_in_the_code():
    assert core.LIBRARY_REPO == "" and core.library_url() is None


def test_the_url_is_made_from_the_repository(monkeypatch):
    monkeypatch.setattr(core, "LIBRARY_REPO", "example/library")
    assert core.library_url() == URL


def test_a_good_entry_is_rounded_and_sorted():
    item = {**GOOD, "power_w": [2290, 2310, 2330], "duration_min": [3, 62], "reactive_ratio": 0.0234}
    got = core.validate_item(item)
    assert got["power_w"] == [2350, 2300, 2300] and got["duration_min"] == [5, 60] and got["reactive_ratio"] == 0.02
    assert set(got) <= core.FIELDS


@pytest.mark.parametrize("change", [
    {"type": "other"}, {"type": "spaceship"}, {"type": 5}, {"phases": 2}, {"phases": True}, {"meter": "x"},
    {"meter": "total"}, {"power_w": [2300]}, {"power_w": [2300, "a", 2300]}, {"power_w": [10, 10, 10]},
    {"power_w": [99999, 1, 1]}, {"duration_min": [5]}, {"duration_min": [60, 5]}, {"duration_min": [0, 9999]},
    {"n": 4}, {"n": True}, {"n": 2.5}, {"reactive_ratio": 3}, {"reactive_ratio": "x"},
    {"brand": "https://example.com"}, {"brand": "a@example.com"}, {"brand": "SN123456"}, {"brand": "192.0.2.5"},
    {"brand": "x" * 41}, {"brand": 3}, {"brand": "12345"}, {"brand": "<b>"}, {"extra": 1},
])
def test_a_wrong_entry_is_refused(change):
    assert core.validate_item({**GOOD, **change}) is None


def test_missing_and_wrong_shapes():
    assert core.validate_item({k: v for k, v in GOOD.items() if k != "n"}) is None
    assert core.validate_item("x") is None
    assert core.validate_item({k: v for k, v in GOOD.items() if k != "brand"}) is None       # a model alone
    assert core.validate_item({k: v for k, v in GOOD.items() if k not in ("brand", "model")})["type"] == "sauna_heater"
    one = {**GOOD, "phases": 1, "power_w": [900], "meter": "total"}
    assert core.validate_item(one)["power_w"] == [900]


def test_a_file_is_taken_whole_or_not_at_all():
    assert core.validate(FILE) == [core.validate_item(GOOD)]
    assert core.validate({"schema": 1, "signatures": []}) == []
    assert core.validate({"schema": 2, "signatures": []}) is None
    assert core.validate({"schema": 1}) is None and core.validate([]) is None
    assert core.validate({"schema": 1, "signatures": [GOOD, {**GOOD, "n": 1}]}) is None
    assert core.validate({"schema": 1, "signatures": [GOOD] * (core.MAX_ENTRIES + 1)}) is None


def test_decode_is_safe():
    assert core.decode(_bytes(FILE)) == [core.validate_item(GOOD)]
    assert core.decode(b"not json") is None and core.decode(b"\xff\xfe") is None and core.decode(None) is None
    assert core.decode(b"x" * (core.MAX_BYTES + 1)) is None
    assert core.decode(b"[" * 100000) is None


def test_candidate_goes_through_the_same_check():
    got = core.candidate("sauna_heater", "Example", "X1", 3, [2300, 2300, 2300], 0.02, (300, 3600), 14, "phases")
    assert got == core.validate_item(GOOD)
    assert core.candidate("sauna_heater", None, "X1", 1, [900], None, (0, 0), 6, "total") == {
        "type": "sauna_heater", "phases": 1, "power_w": [900], "duration_min": [0, 0], "n": 6, "meter": "total"}
    assert core.candidate("sauna_heater", "Example", None, 1, [900], None, (0, 0), 6, "total")["brand"] == "Example"
    assert core.candidate("sauna_heater", "Example", "X1", 3, [2300] * 3, None, (0, 0), 2, "phases") is None
    assert "Example X1" in core.label(core.validate_item(GOOD)) and "sauna heater" in core.label(core.validate_item(GOOD))
    assert core.label({"type": "tv", "phases": 1, "power_w": [100], "n": 5}).startswith("(tv)")


def test_the_shipped_file_is_valid_and_empty_for_now():
    assert sync.shipped_entries() == []
    with patch.object(sync.LIB_DIR.__class__, "read_bytes", side_effect=OSError):
        assert sync.shipped_entries() == []


# --- the pull -------------------------------------------------------------------------------------------

@pytest.fixture
def repo(monkeypatch):
    monkeypatch.setattr(core, "LIBRARY_REPO", "example/library")


async def test_dormant_without_a_repository_nothing_is_requested(hass, aioclient_mock):
    entry = await _setup(hass, {sync.SHARED_LIBRARY: True})
    lib = sync.current(hass)
    assert await lib.async_pull() == "dormant"
    assert aioclient_mock.call_count == 0 and lib._unsub == []
    assert lib.status()["state"] == "dormant" and lib.status()["configured"] is False
    assert entry is not None


async def test_off_unless_the_user_switched_it_on(hass, aioclient_mock, repo):
    await _setup(hass, {})
    lib = sync.current(hass)
    assert await lib.async_pull() == "off"
    assert aioclient_mock.call_count == 0
    assert lib.status()["state"] == "waiting"


async def test_pull_keeps_checks_and_applies(hass, aioclient_mock, repo):
    aioclient_mock.get(URL, content=_bytes(FILE), headers={"ETag": "abc"})
    entry = await _setup(hass, {sync.SHARED_LIBRARY: True})
    lib = sync.current(hass)
    assert lib._unsub                                   # a pull is scheduled
    assert await lib.async_pull() == "updated"
    assert lib.entries == lib.pulled == [core.validate_item(GOOD)] and lib.data["etag"] == "abc"
    sigs = [s for s in entry.runtime_data.nilm.engine.library.sigs if s.source == "community"]
    assert len(sigs) == 1 and sigs[0].power_w == 6900 and sigs[0].model == "Example X1"
    assert lib.status()["entries"] == 1 and lib.status()["pulled"] == 1 and lib.status()["checked"]
    # the second time the server says nothing changed
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, status=304)
    assert await lib.async_pull() == "current" and aioclient_mock.mock_calls[0][3]["If-None-Match"] == "abc"
    # a later start finds the kept copy, validated again
    stored = {"signatures": [core.validate_item(GOOD)], "etag": "abc"}
    with patch.object(lib._store, "async_load", return_value=stored):
        again = sync.SharedLibrary(hass)
        again._store = lib._store
        await again.async_load()
    assert again.entries == [core.validate_item(GOOD)]


@pytest.mark.parametrize("kind", ["404", "500", "malformed", "wrong", "huge", "offline"])
async def test_a_bad_or_missing_file_leaves_things_as_they_were(hass, aioclient_mock, repo, kind):
    entry = await _setup(hass, {sync.SHARED_LIBRARY: True})
    lib = sync.current(hass)
    lib.pulled = lib.entries = kept = [core.validate_item(GOOD)]
    if kind == "404":
        aioclient_mock.get(URL, status=404)
    elif kind == "500":
        aioclient_mock.get(URL, status=500)
    elif kind == "malformed":
        aioclient_mock.get(URL, content=b"{not json")
    elif kind == "wrong":
        aioclient_mock.get(URL, content=_bytes({"schema": 1, "signatures": [{**GOOD, "type": "x"}]}))
    elif kind == "huge":
        aioclient_mock.get(URL, content=b"x" * (core.MAX_BYTES + 5))
    else:
        aioclient_mock.get(URL, exc=TimeoutError)
    state = await lib.async_pull()
    assert state == {"404": "not_published", "500": "offline", "malformed": "rejected", "wrong": "rejected",
                     "huge": "offline", "offline": "offline"}[kind]
    assert lib.pulled == kept and entry.state.name == "LOADED"


async def test_turning_it_off_goes_back_to_the_shipped_file(hass, aioclient_mock, repo):
    aioclient_mock.get(URL, content=_bytes(FILE))
    entry = await _setup(hass, {sync.SHARED_LIBRARY: True})
    lib = sync.current(hass)
    await lib.async_pull()
    assert lib.entries
    hass.config_entries.async_update_entry(entry, options={sync.SHARED_LIBRARY: False})
    await hass.async_block_till_done()
    lib = sync.current(hass)
    assert lib.entries == []                                # the pulled copy is not used
    assert not [s for s in entry.runtime_data.nilm.engine.library.sigs if s.source == "community"]


async def test_the_timer_pulls_and_unload_stops_it(hass, aioclient_mock, repo):
    aioclient_mock.get(URL, content=_bytes(FILE))
    first = await _setup(hass, {sync.SHARED_LIBRARY: True})
    lib = sync.current(hass)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=26))
    await hass.async_block_till_done()
    assert lib.pulled
    second = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={}, entry_id="second", disabled_by=None)
    second.add_to_hass(hass)
    await hass.config_entries.async_unload(first.entry_id)
    await hass.async_block_till_done()
    assert sync.current(hass) is None and lib._unsub == []
    sync.release_library(hass, "nothing")               # nothing to release: quiet
    assert sync.community_entries(hass) == []
