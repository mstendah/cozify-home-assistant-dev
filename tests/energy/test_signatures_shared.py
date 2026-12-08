"""Shared signatures in the engine: after everything built in, never above it, phase independent."""
from custom_components.cozify.energy import library_core as core
from custom_components.cozify.energy.nilm import Library
from custom_components.cozify.energy.nilm.signatures import COMMUNITY_YIELD, Cycle, score

SAUNA = core.validate_item({"type": "sauna_heater", "brand": "Example", "model": "X1", "phases": 3,
                            "power_w": [2300, 2300, 2300], "duration_min": [5, 60], "n": 14, "meter": "phases"})
KETTLE = core.validate_item({"type": "kettle", "phases": 1, "power_w": [2000], "duration_min": [0, 5], "n": 8,
                             "meter": "phases"})
ODD = core.validate_item({"type": "tv", "phases": 3, "power_w": [1000, 500, 100], "duration_min": [5, 120],
                          "n": 9, "meter": "phases"})


def _lib(*items):
    lib = Library.load_seed("en")
    lib.set_community(list(items))
    return lib


def test_a_shared_signature_is_labelled_community_with_the_name_of_its_kind():
    lib = _lib(SAUNA, KETTLE)
    sigs = {s.model or s.name: s for s in lib.sigs if s.source == "community"}
    sauna, kettle = sigs["Example X1"], sigs["Kettle"] if "Kettle" in sigs else None
    assert sauna.power_w == 6900 and sauna.phases == 3 and sauna.kind == "sauna" and sauna.n == 14
    assert sauna.name == next(s.name for s in lib.sigs if s.source == "seed" and s.kind == "sauna")
    assert sauna.sorted_split and sauna.split == [1 / 3] * 3 and sauna.confidence < 0.5
    other = [s for s in lib.sigs if s.source == "community" and s.phases == 1][0]
    assert other.split is None and other.power_w == 2000 and kettle is None or kettle.kind == ""


def test_replacing_the_shared_signatures_keeps_the_rest():
    lib = _lib(SAUNA)
    seeds = [s for s in lib.sigs if s.source == "seed"]
    lib.set_community([KETTLE])
    assert [s for s in lib.sigs if s.source == "seed"] == seeds
    assert len([s for s in lib.sigs if s.source == "community"]) == 1
    lib.set_community([])
    assert not [s for s in lib.sigs if s.source == "community"]
    lib.set_community(None)


def test_the_split_is_compared_without_the_phase_names():
    lib = _lib(ODD)
    sig = next(s for s in lib.sigs if s.source == "community")
    a = Cycle(0, 600, [1000.0, 500.0, 100.0])
    b = Cycle(0, 600, [100.0, 1000.0, 500.0])        # the same appliance on other phases
    assert abs(score(sig, a) - score(sig, b)) < 1e-9
    sig.sorted_split = False
    assert score(sig, b) < score(sig, a)


def test_what_is_built_in_decides_when_it_fits():
    lib = _lib(SAUNA)
    cyc = Cycle(0, 3600, [2300.0, 2300.0, 2300.0])
    names = [(s.source, round(v, 2)) for s, v in lib.match(cyc)]
    assert names and all(src != "community" for src, v in names if v >= COMMUNITY_YIELD) \
        and ("community" not in [src for src, _ in names] or names[0][0] != "community")


def test_a_shared_signature_is_offered_when_nothing_built_in_fits():
    lib = _lib(ODD)
    lib.sigs = [s for s in lib.sigs if s.source == "community"]
    top = lib.match(Cycle(0, 600, [1000.0, 500.0, 100.0]))
    assert top and top[0][0].source == "community"
    lib2 = _lib(ODD)                 # with the starter library an odd cycle may find a weak starter first
    got = lib2.match(Cycle(0, 600, [1000.0, 500.0, 100.0]))
    assert all(not (s.source == "community" and any(o.source != "community" and v2 >= COMMUNITY_YIELD
                                                     for o, v2 in got)) for s, _ in got)


def test_the_user_can_say_a_shared_guess_was_wrong():
    lib = _lib(ODD)
    cyc = Cycle(0, 600, [1000.0, 500.0, 100.0])
    sig = next(s for s in lib.sigs if s.source == "community")
    from custom_components.cozify.energy.nilm.signatures import bucket_of
    lib.wrong = {(sig.id, bucket_of(cyc.n_phases, cyc.total_w))}
    assert sig not in [s for s, _ in lib.match(cyc)]
