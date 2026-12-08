"""Learning from recorded history with Home Assistant's real recorder (1.2.0)."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from ..common import MockConfigEntry, async_capture_events, async_wait_recording_done

from custom_components.cozify.energy.const import DOMAIN
from custom_components.cozify.energy.nilm_runtime import EVENT_DETECTED, EVENT_UNKNOWN

from .conftest import METER_DATA, POWER


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The recorder must be set up before hass in these tests."""
    yield


@pytest.fixture
def no_learning_setup_poll():
    """Keep the live meter from feeding the engine while the test controls history."""
    with patch("custom_components.cozify.energy.nilm_runtime.NilmRuntime.async_feed",
               autospec=True, return_value=None):
        yield


async def test_learn_from_history_finds_past_cycle(
        recorder_mock, hass, mock_meter, tmp_path, no_learning_setup_poll):
    mock_meter()
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA,
                            options={"appliance_learning": True, "update_interval": 10},
                            entry_id="hist_entry")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ents = er.async_get(hass)
    l1, l2, l3 = POWER

    # Write a past "kettle" on L1: 100 W -> 2100 W for 3 minutes -> 100 W.
    base = dt_util.utcnow() - timedelta(hours=2)
    points = [(0, 100), (300, 2100), (480, 100)]
    attrs = {"unit_of_measurement": "W", "device_class": "power"}
    for offset, value in points:
        ts = (base + timedelta(seconds=offset)).timestamp()
        hass.states.async_set(l1, str(value), attrs, timestamp=ts)
        hass.states.async_set(l2, str(100 + offset % 7), attrs, timestamp=ts)
        hass.states.async_set(l3, str(100 + offset % 5), attrs, timestamp=ts)
        await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    unknown = async_capture_events(hass, EVENT_UNKNOWN)
    detected = async_capture_events(hass, EVENT_DETECTED)
    status = ents.async_get_entity_id("sensor", DOMAIN, "hist_entry_nilm_status")
    progress = []

    def _seen(event):
        new = event.data.get("new_state")
        if new and new.attributes.get("history_running"):
            progress.append(dict(new.attributes["history_running"]))

    hass.bus.async_listen("state_changed", _seen)
    result = await hass.services.async_call(
        DOMAIN, "learn_from_history", {"days": 1}, blocking=True, return_response=True)
    await hass.async_block_till_done()
    assert result["cycles_found"] == 1
    # The status sensor shows the run while it is going, and clears it afterwards.
    assert [p["days_done"] for p in progress] == [0, 1]
    assert progress[-1]["cycles_found"] == 1 and progress[0]["days"] == 1
    after = hass.states.get(status).attributes
    assert after["history_running"] is None
    assert after["last_history"]["cycles_found"] == 1
    assert result["already_known"] == 0
    assert unknown == [] and detected == []                 # no notifications for old cycles

    again = await hass.services.async_call(
        DOMAIN, "learn_from_history", {"days": 1}, blocking=True, return_response=True)
    assert again["cycles_found"] == 0
    assert again["already_known"] == 1


async def test_todays_charging_is_read_from_history(
        recorder_mock, hass, mock_meter, tmp_path, no_learning_setup_poll):
    """1.13.2: after a restart, today's energy of a charger comes from the recorder."""
    mock_meter()
    hass.config.config_dir = str(tmp_path)
    reg = er.async_get(hass)
    charger = reg.async_get_or_create("sensor", "wallbox", "left", suggested_object_id="left_charging_power",
                                      original_device_class="power", original_name="Wallbox Left")
    attrs = {"unit_of_measurement": "kW", "device_class": "power"}
    now = dt_util.utcnow()
    start = max(dt_util.start_of_local_day(), now - timedelta(hours=3))
    # charging at 6 kW for one hour, then off
    for offset, value in [(0, "6"), (3600, "0")]:
        hass.states.async_set(charger.entity_id, value, attrs,
                              timestamp=(start + timedelta(seconds=offset + 60)).timestamp())
        await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    if (now - start).total_seconds() < 3700:
        pytest.skip("too close to midnight for a whole hour today")

    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA,
                            options={"appliance_learning": True}, entry_id="fill_entry")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data.nilm
    await rt.async_backfill_today()
    m = rt.meters.meters[charger.entity_id]
    assert m.role == "charger" and 5900 < m.wh < 6100 and m.peak == 6000
    assert rt.energy_kwh("Wallbox Left") == pytest.approx(6.0, abs=0.1)


async def test_past_days_are_filled_from_history(recorder_mock, hass, mock_meter, tmp_path, no_learning_setup_poll):
    """1.15.6: the week and month views do not start empty."""
    mock_meter()
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={"appliance_learning": True},
                            entry_id="past_entry")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data.nilm
    await rt._async_history_usage()                       # nothing recorded yet: must not fail
    assert rt.store.usage_days() <= {dt_util.now().date().isoformat()}
    rt.store.add_usage([("2026-01-01", "__total__", 30.0, None), ("2026-01-01", "Bastun", 6.0, 0.5)])
    rt.store.add_usage([("2026-01-01", "Bastun", 99.0, None)])            # stored days are left alone
    assert rt.store.usage_since("2026-01-01")["Bastun"] == (6.0, 0.5)
    rt.store.add_usage([("2026-01-02", "Bastun", 4.0, None)])             # a day without a known price
    assert rt.store.usage_since("2026-01-01")["Bastun"] == (10.0, None)    # part of the cost is not shown as all of it


async def test_history_of_the_main_meter_leaves_the_group_circuits_loads_to_them(
        recorder_mock, hass, mock_meter, tmp_path, no_learning_setup_poll):
    """A kettle behind a group circuit shows on the main meter too: in history, as live, it is subtracted from
    the main meter and learned by the group circuit's own meter."""
    mock_meter()
    hass.config.config_dir = str(tmp_path)
    group_power = ["sensor.group_l1", "sensor.group_l2", "sensor.group_l3"]
    attrs = {"unit_of_measurement": "W", "device_class": "power"}
    l1, l2, l3 = POWER
    base = dt_util.utcnow() - timedelta(hours=2)
    for offset, kettle in [(0, 0), (300, 2000), (480, 0)]:
        ts = (base + timedelta(seconds=offset)).timestamp()
        hass.states.async_set(l1, str(100 + kettle), attrs, timestamp=ts)
        hass.states.async_set(l2, str(100 + offset % 7), attrs, timestamp=ts)
        hass.states.async_set(l3, str(100 + offset % 5), attrs, timestamp=ts)
        hass.states.async_set(group_power[0], str(kettle), attrs, timestamp=ts)
        hass.states.async_set(group_power[1], "0", attrs, timestamp=ts)
        hass.states.async_set(group_power[2], "0", attrs, timestamp=ts)
        await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    main = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={"update_interval": 10}, entry_id="main_entry")
    group = MockConfigEntry(domain=DOMAIN, data={"kind": "energy", "source": "entities", "power": group_power},
                            options={"update_interval": 10}, entry_id="group_entry")
    for entry in (main, group):
        entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(main.entry_id)
    await hass.async_block_till_done()
    assert main.runtime_data.nilm.history_groups() == [{"power": group_power, "export": []}]

    on_main = await hass.services.async_call(DOMAIN, "learn_from_history", {"days": 1}, blocking=True,
                                             return_response=True)
    on_group = await hass.services.async_call(DOMAIN, "learn_from_history", {"days": 1, "entry_id": "group_entry"},
                                              blocking=True, return_response=True)
    assert on_main["cycles_found"] == 0          # left to the group circuit
    assert on_group["cycles_found"] == 1


def test_a_group_circuit_not_known_at_a_moment_is_not_subtracted_then():
    from collections import Counter
    from types import SimpleNamespace

    from custom_components.cozify.energy.nilm_runtime import NilmRuntime, subtract

    assert subtract([1000.0, 900.0, 800.0], [[100.0, 200.0, 300.0]]) == [900.0, 700.0, 500.0]
    assert subtract([1000.0], [[100.0, 200.0, 300.0]]) == [400.0]
    fed = []
    engine = SimpleNamespace(feed=lambda ts, p, q: fed.append((ts, p)) or [], skipped=0)
    states = {"m1": [{"state": "1000", "last_changed": 0.0}], "m2": [{"state": "100", "last_changed": 0.0}],
              "m3": [{"state": "100", "last_changed": 0.0}],
              "g1": [{"state": "0.2", "last_changed": 20.0}], "g2": [{"state": "0", "last_changed": 20.0}],
              "g3": [{"state": "0", "last_changed": 20.0}]}
    summary = Counter()
    rt = SimpleNamespace(_points=NilmRuntime._points)
    NilmRuntime._replay_chunk(rt, engine, states, ["m1", "m2", "m3"], [], [], 0.0, 40.0, 10.0, summary,
                              [{"power": ["g1", "g2", "g3"], "export": []}], {"g1": 1000.0, "g2": 1000.0, "g3": 1000.0})
    assert summary["without_group"] == 2         # 0 s and 10 s: the group circuit not known yet
    assert fed == [(0.0, [1000.0, 100.0, 100.0]), (10.0, [1000.0, 100.0, 100.0]),  # learned anyway
                   (20.0, [800.0, 100.0, 100.0]), (30.0, [800.0, 100.0, 100.0])]   # its kW read as W


def test_a_group_circuit_s_export_is_subtracted_from_its_history_too():
    """A group circuit with solar panels: its net power (import less export) is subtracted, as live."""
    from collections import Counter
    from types import SimpleNamespace

    from custom_components.cozify.energy.nilm_runtime import NilmRuntime

    fed = []
    engine = SimpleNamespace(feed=lambda ts, p, q: fed.append(p) or [], skipped=0)
    point = lambda v: [{"state": v, "last_changed": 0.0}]   # noqa: E731
    states = {"m1": point("1000"), "m2": point("100"), "m3": point("100"),
              "g1": point("300"), "g2": point("0"), "g3": point("0"),
              "e1": point("100"), "e2": point("0"), "e3": point("0")}
    NilmRuntime._replay_chunk(SimpleNamespace(_points=NilmRuntime._points), engine, states, ["m1", "m2", "m3"],
                              [], [], 0.0, 10.0, 10.0, Counter(),
                              [{"power": ["g1", "g2", "g3"], "export": ["e1", "e2", "e3"]}], {})
    assert fed == [[800.0, 100.0, 100.0]]
