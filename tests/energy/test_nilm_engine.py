"""Tests for the appliance learning engine (no Home Assistant needed)."""
import sys
from pathlib import Path

PKG = Path(__file__).parents[2] / "custom_components" / "cozify" / "energy"
sys.path.insert(0, str(PKG))

import pytest  # noqa: E402

from nilm import NilmEngine, Store  # noqa: E402


def run(eng, segments, t0=1_700_000_000.0, step=10):
    """segments: list of (seconds, [p1,p2,p3]); returns results."""
    t, out = t0, []
    for dur, p in segments:
        for _ in range(int(dur / step)):
            out += eng.feed(t, list(p))
            t += step
    return out


@pytest.fixture
def eng(tmp_path):
    return NilmEngine(Store(tmp_path / "n.db"))


def test_single_phase_kettle_is_recognised(eng):
    res = run(eng, [(300, (200, 100, 100)), (120, (2200, 100, 100)), (300, (200, 100, 100))])
    assert len(res) == 1
    r = res[0]
    assert r.cycle.n_phases == 1
    assert 1900 < r.cycle.total_w < 2100
    assert r.label == "Vattenkokare"


def test_three_phase_sauna_is_recognised(eng):
    res = run(eng, [(300, (200, 200, 200)), (3600, (2500, 2500, 2500)), (300, (200, 200, 200))])
    assert len(res) == 1
    assert res[0].cycle.n_phases == 3
    # 1.18.0: a sauna, a charger and a water heater draw the same; power alone does not name it
    assert res[0].label is None and res[0].status == "new"
    assert "Bastuaggregat" in [s.name for s, _ in res[0].alternatives]


def test_three_phase_sauna_is_recognised_in_a_home_with_a_sauna_only(eng):
    eng.library.skip = {x.id for x in eng.library.sigs if x.kind == "ev"} | {"water_heater_3ph"}   # neither is in the household
    res = run(eng, [(300, (200, 200, 200)), (3600, (2500, 2500, 2500)), (300, (200, 200, 200))])
    assert res[0].label.startswith("Bastuaggregat")


def test_small_noise_does_not_create_events(eng):
    res = run(eng, [(600, (200, 100, 100)), (600, (230, 110, 90)), (600, (190, 95, 105))])
    assert res == []


def test_staggered_phase_steps_are_merged_into_one_event(eng):
    # three-phase load whose phases step a few seconds apart
    res = run(eng, [(300, (100, 100, 100)), (10, (2100, 100, 100)), (10, (2100, 2100, 100)),
                    (3600, (2100, 2100, 2100)), (300, (100, 100, 100))])
    assert len(res) == 1
    assert res[0].cycle.n_phases == 3


def test_unknown_cycle_is_learned_after_user_label(eng):
    seg = [(300, (200, 100, 100)), (900, (200, 100, 740)), (300, (200, 100, 100))]
    first = run(eng, seg)
    assert first and first[0].label is None            # 640 W: nothing in the seed fits
    eng.label(first[0].cycle_id, "Luftavfuktare")
    second = run(eng, seg, t0=1_700_100_000.0)
    assert second[0].label == "Luftavfuktare"
    assert second[0].score > 0.55


def test_mask_predicate_hides_known_loads(tmp_path):
    e = NilmEngine(Store(tmp_path / "m.db"), mask_pred=lambda ts, w=None: True)
    res = run(e, [(300, (200, 100, 100)), (900, (200, 100, 3700)), (300, (200, 100, 100))])
    assert res[0].label == "masked"
    assert e.store.count("new") == 0


def test_context_state_change_gives_a_hint(eng):
    """A hint device the user listed is suggested at once."""
    eng.trusted_hints = {"switch.garage_heater"}
    eng.store.add_context(1_700_000_300.0, "switch.garage_heater", "on")
    res = run(eng, [(300, (200, 100, 100)), (900, (200, 100, 740)), (300, (200, 100, 100))])
    assert res[0].label == "switch.garage_heater"


def test_ev_charger_is_masked_automatically(eng):
    eng.library.skip = {"sauna_heater", "water_heater_3ph"}        # the household has a car, no sauna
    res = run(eng, [(300, (200, 100, 100)), (7200, (2900, 2900, 2900)), (300, (200, 100, 100))])
    assert res[0].label is not None
    assert eng.store.count("masked") == 1


def test_a_three_phase_32a_charge_in_one_price_slot_is_an_ev_charge(eng):
    """Charging optimised to the spot price runs in slots of 15 minutes: one slot is enough to know it."""
    res = run(eng, [(300, (200, 200, 200)), (900, (7500, 7500, 7500)), (300, (200, 200, 200))])
    assert res[0].label is not None and "32 A" in res[0].label


def test_a_11_kw_load_is_asked_about_not_guessed_because_a_10_5_kw_sauna_looks_the_same(eng):
    res = run(eng, [(300, (200, 200, 200)), (3600, (3800, 3800, 3800)), (300, (200, 200, 200))])
    names = [s.name for s, _ in res[0].alternatives]
    assert res[0].label is None and any("16 A" in n for n in names) and any("10.5" in n for n in names)


def test_a_heater_start_split_over_two_readings_is_one_start(eng):
    # 739 -> 6160 -> 7694 W at 10 s spacing, split over the three phases: one start of about 6.9 kW
    sp = [(w / 3,) * 3 for w in (739, 739, 739, 739, 6160, 7694, 7690, 7665, 7650, 7640, 7630, 7620, 7610)]
    t, out = 1_700_000_000.0, []
    for p in sp:
        out += eng.feed(t, list(p))
        t += 10
    assert len(eng.open) == 1 and 6800 < eng.open[0].total < 7100
    assert eng.open[0].ts == 1_700_000_000.0 + 40


def test_a_dip_and_back_in_a_steady_heater_load_is_not_a_second_start(eng):
    run(eng, [(300, (240, 240, 240)), (600, (2440, 2440, 2440))])
    assert len(eng.open) == 1
    run(eng, [(10, (190, 190, 190)), (600, (2440, 2440, 2440))], t0=1_700_000_900.0)
    assert [round(e.total) for e in eng.open].count(6600) <= 1
