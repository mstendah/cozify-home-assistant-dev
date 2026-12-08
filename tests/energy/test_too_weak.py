"""A thin personal signature or a very short blip is left for the user to name (the rule `too_weak`).

The one-total-power support (`Library.blind`) is kept: the rule works the same on a meter that shows one total.
"""
from types import SimpleNamespace

import pytest

from custom_components.cozify.energy.nilm import NilmEngine, Store
from custom_components.cozify.energy.nilm import engine as engine_mod
from custom_components.cozify.energy.nilm.engine import ONE_EXAMPLE_SCORE, SHORT_EXAMPLES, SHORT_S
from custom_components.cozify.energy.nilm.signatures import Cycle

too_weak = NilmEngine.too_weak


def _sig(n):
    return SimpleNamespace(n=n)


def _cyc(duration):
    return SimpleNamespace(duration=duration)


def test_the_limits():
    assert (SHORT_S, SHORT_EXAMPLES, ONE_EXAMPLE_SCORE) == (15.0, 3, 0.65)


@pytest.mark.parametrize("n, duration, score, weak", [
    (1, 10.0, 0.95, True),             # a blip from one example
    (2, 10.0, 0.95, True),             # ... from two
    (3, 10.0, 0.95, False),            # ... from three: enough
    (3, 14.9, 0.30, False),            # a blip needs the examples, not the score
    (1, SHORT_S, 0.95, False),         # a cycle of exactly 15 s is not a blip
    (1, 60.0, 0.64, True),             # one example and a borderline fit
    (1, 60.0, 0.65, False),            # one example and a clear fit
    (0, 60.0, 0.80, False),            # no count known: a clear fit
    (0, 60.0, 0.40, True),
    (2, 60.0, 0.40, False),            # two examples are not thin
    (1, None, 0.70, False),            # an open cycle has no duration: only the score counts
    (1, None, 0.50, True),
])
def test_when_a_guess_is_too_weak(n, duration, score, weak):
    assert too_weak(_sig(n), score, _cyc(duration)) is weak


def test_a_signature_without_a_count_counts_as_none():
    assert too_weak(SimpleNamespace(), 0.9, _cyc(5.0)) is True


def _cycle(store, t, watts, dur):
    return store.add_cycle(Cycle(t, t + dur, [watts, 0, 0], [0, 0, 0], 2.0))


@pytest.mark.parametrize("blind", [False, True])
def test_short_blips_are_named_only_after_three_examples(blind):
    store = Store(":memory:")
    engine = NilmEngine(store)
    engine.library.blind = blind
    blips = [_cycle(store, 100 * i, 1800, 8) for i in range(5)]       # eight seconds each
    engine.label(blips[0], "Kettle", "kitchen")
    status = lambda cid: store.get_cycle(cid)[1]["status"]            # noqa: E731
    assert [status(c) for c in blips[1:]] == ["new"] * 4              # one example: left to the user
    engine.label(blips[1], "Kettle", "kitchen")
    assert status(blips[2]) == "new"                                  # two examples: still left
    engine.label(blips[2], "Kettle", "kitchen")
    assert [status(c) for c in blips[3:]] == ["auto", "auto"]         # three: the rest are named
    assert store.get_cycle(blips[4])[1]["label"] == "Kettle"


@pytest.mark.parametrize("blind", [False, True])
def test_a_longer_cycle_from_one_example_is_named_when_the_fit_is_clear(blind):
    store = Store(":memory:")
    engine = NilmEngine(store)
    engine.library.blind = blind
    cycles = [_cycle(store, 1000 * i, 2290, 600) for i in range(4)]
    engine.label(cycles[0], "Heater", "heating")
    assert all(store.get_cycle(c)[1]["label"] == "Heater" for c in cycles[1:])


def test_a_borderline_fit_from_one_example_is_left_alone(monkeypatch):
    store = Store(":memory:")
    engine = NilmEngine(store)
    seen = []
    real = NilmEngine.too_weak
    monkeypatch.setattr(engine_mod.NilmEngine, "too_weak", staticmethod(lambda s, sc, c: seen.append((s.n, sc)) or True))
    cycles = [_cycle(store, 1000 * i, 2290, 600) for i in range(3)]
    engine.label(cycles[0], "Heater", "heating")
    assert seen and all(n == 1 for n, _ in seen)
    assert [store.get_cycle(c)[1]["status"] for c in cycles[1:]] == ["new", "new"]
    assert real(_sig(1), 0.6, _cyc(60.0)) is True


def test_the_one_total_power_guards_are_still_there():
    """`blind` reaches the partial-heater rule and the name check, which the rule must not have replaced."""
    from custom_components.cozify.energy.nilm.signatures import Signature, name_fits

    store = Store(":memory:")
    engine = NilmEngine(store)
    heater = Signature("sauna_3ph", "Sauna", "sauna", 3, 6000.0, 0.2, source="personal", n=3, elements=True)
    engine.library.sigs.append(heater)
    engine.last_end["Sauna"] = 50.0
    pulse = Cycle(100.0, 160.0, [2000.0, 2000.0, 0.0])                     # two of the three elements
    assert engine._partial(pulse, False) is heater
    engine.library.blind = True
    assert engine._partial(pulse, False) is None                           # one total: the elements cannot be seen
    seed = Signature("fridge", "Fridge", "cooling", 1, 100.0, 0.3, source="seed")
    assert name_fits([seed], "Fridge", 3, 6000.0) is False
    assert name_fits([seed], "Fridge", 3, 6000.0, True) is False           # a fridge is not 6 kW, phases or not
    assert name_fits([seed], "Fridge", 3, 100.0, True) is True             # only the power counts when blind
    assert name_fits([seed], "Fridge", 3, 100.0) is False
