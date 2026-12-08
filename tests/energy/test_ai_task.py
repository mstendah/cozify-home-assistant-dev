"""The optional AI Task help: off by default, only the user's own words go to the standard Home Assistant AI Task,
the answer is checked, fills gaps only, and nothing that goes wrong breaks anything."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cozify.energy import ai, describe

from .test_appliance_learning import _setup


def test_clean_keeps_only_valid_values():
    assert ai.clean({"kind": "dryer", "when": "night", "minutes_min": 60, "minutes_max": 120}) == {
        "kind": "dryer", "when": "night", "minutes": [60.0, 120.0]}
    assert ai.clean({"kind": "spaceship", "when": "noon", "minutes_min": 0, "minutes_max": 99999}) == {}
    assert ai.clean({"minutes_min": 45}) == {"minutes": [45.0, 45.0]}
    assert ai.clean({"minutes_min": 90, "minutes_max": 30}) == {}
    assert ai.clean("nonsense") == {} and ai.clean(None) == {}


def test_the_words_win_and_the_ai_fills_the_gaps():
    # the word list understands "tumble dryer"; the AI says oven. The words win.
    assert describe.understand("Tumble dryer", "", {"kind": "oven"})["base"] == "dryer"
    # nothing in the words, so the AI gives the kind, the time of day and the length
    got = describe.understand("Xyzzy", "qwerty", {"kind": "kettle", "when": "day", "minutes": [2.0, 5.0]})
    assert got["base"] == "kettle" and got["hours"] == {"night": -describe.NIGHT_BONUS} and got["seconds"] == (120.0, 300.0)
    night = describe.understand("Xyzzy", "qwerty", {"when": "night"})
    assert night["hours"]["night"] == describe.NIGHT_BONUS and night["base"] is None
    # without any AI answer the result is as before
    assert describe.understand("Xyzzy", "qwerty") == {"base": None, "hours": {}, "seconds": None, "model": None}


def test_the_ai_answer_makes_a_signature_and_shows_in_the_export():
    item = {"name": "Xyzzy", "model": "", "text": "qwerty", "ai": {"kind": "kettle"}}
    assert describe.summary([item])[0]["understood_as"] == "kettle"
    assert describe.summary([item])[0]["by_ai"] is True
    assert describe.summary([{"name": "Xyzzy", "text": "qwerty"}])[0]["by_ai"] is False
    from custom_components.cozify.energy.nilm import Library
    lib = Library.load_seed("en")
    describe.apply(lib, [item])
    assert any(s.name == "Xyzzy" and s.id == "desc:xyzzy" for s in lib.sigs) and "kettle" in lib.skip


async def test_off_means_no_call():
    hass = MagicMock()
    hass.services.async_call = AsyncMock()
    assert await ai.async_understand(hass, None, "Tumble dryer", "", "runs for an hour") == {}
    assert await ai.async_understand(hass, "", "Tumble dryer", "", "runs for an hour") == {}
    assert await ai.async_understand(hass, "ai_task.x", "Tumble dryer", "", "") == {}       # nothing written
    hass.services.async_call.assert_not_called()


async def test_only_the_users_words_are_sent_and_the_answer_is_checked():
    hass = MagicMock()
    hass.services.async_call = AsyncMock(return_value={"data": {"kind": "dryer", "when": "night", "extra": "x"}})
    got = await ai.async_understand(hass, "ai_task.my_task", "Tumble dryer", "Bosch", "runs at night")
    assert got == {"kind": "dryer", "when": "night"}
    args = hass.services.async_call.call_args
    assert args.args[:2] == ("ai_task", "generate_data")
    data = args.args[2]
    assert data["entity_id"] == "ai_task.my_task" and data["task_name"] == ai.TASK_NAME
    assert "Tumble dryer" in data["instructions"] and "Bosch" in data["instructions"]
    assert set(data) == {"entity_id", "task_name", "instructions", "structure"}
    assert args.kwargs == {"blocking": True, "return_response": True}
    assert set(data["structure"]) == {"kind", "when", "minutes_min", "minutes_max"}
    assert "dryer" in data["structure"]["kind"]["selector"]["select"]["options"]


async def test_a_long_text_is_cut_before_it_is_sent():
    hass = MagicMock()
    hass.services.async_call = AsyncMock(return_value={"data": {}})
    await ai.async_understand(hass, "ai_task.x", "Z" * 500, "Q" * 500, "Y" * 5000)
    sent = hass.services.async_call.call_args.args[2]["instructions"]
    assert (sent.count("Z"), sent.count("Q"), sent.count("Y")) == (80, 80, ai.MAX_TEXT)


async def test_a_failing_service_changes_nothing():
    hass = MagicMock()
    hass.services.async_call = AsyncMock(side_effect=RuntimeError("down"))
    assert await ai.async_understand(hass, "ai_task.x", "A", "", "text") == {}
    hass.services.async_call = AsyncMock(return_value=None)
    assert await ai.async_understand(hass, "ai_task.x", "A", "", "text") == {}


def test_no_prompt_or_task_name_in_swedish_or_finnish():
    text = ai._instructions("Name", "Model", "Text") + ai.TASK_NAME + str(ai._structure())
    assert text.isascii()


# --- the options flow ---------------------------------------------------------------------------------------------

def _register(hass, answer):
    calls = []

    async def generate(call: ServiceCall):
        calls.append(call.data)
        return {"data": answer}

    hass.services.async_register("ai_task", "generate_data", generate, supports_response=SupportsResponse.ONLY)
    return calls


async def _describe(hass, entry, **fields):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "describe"})
    done = await hass.config_entries.options.async_configure(flow["flow_id"], fields)
    assert done["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_the_ai_is_off_by_default_and_a_description_stays_local(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    calls = _register(hass, {"kind": "kettle"})
    assert not entry.options.get(ai.AI_ENTITY)
    await _describe(hass, entry, appliance_name="Xyzzy", appliance_text="qwerty")
    assert calls == []
    assert entry.options["described"] == [{"name": "Xyzzy", "model": "", "text": "qwerty"}]


async def test_a_description_goes_to_the_picked_ai_task_once_and_the_answer_is_kept(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True, ai.AI_ENTITY: "ai_task.my_task"}, tmp_path)
    calls = _register(hass, {"kind": "kettle", "when": "day", "minutes_min": 2, "minutes_max": 5, "junk": 1})
    await _describe(hass, entry, appliance_name="Xyzzy", appliance_model="Acme 1", appliance_text="qwerty")
    assert len(calls) == 1 and calls[0]["entity_id"] == "ai_task.my_task"
    assert "Xyzzy" in calls[0]["instructions"] and "Acme 1" in calls[0]["instructions"]
    assert entry.options["described"] == [{"name": "Xyzzy", "model": "Acme 1", "text": "qwerty",
                                           "ai": {"kind": "kettle", "when": "day", "minutes": [2.0, 5.0]}}]
    rt = entry.runtime_data.nilm
    assert any(s.name == "Xyzzy" for s in rt.engine.library.sigs)          # the AI's kind gave it a starting signature
    await _describe(hass, entry, appliance_name="Xyzzy")                    # only the name: removed, nothing sent
    assert len(calls) == 1 and entry.options["described"] == []


async def test_an_ai_task_that_fails_does_not_break_the_description(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True, ai.AI_ENTITY: "ai_task.missing"}, tmp_path)
    await _describe(hass, entry, appliance_name="Xyzzy", appliance_text="qwerty")     # the service is not there
    assert entry.options["described"] == [{"name": "Xyzzy", "model": "", "text": "qwerty"}]


async def test_the_ai_task_is_picked_and_cleared_under_devices_that_help(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)

    async def learning(**fields):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "learning"})
        assert ai.AI_ENTITY in [str(k) for k in flow["data_schema"].schema]
        done = await hass.config_entries.options.async_configure(flow["flow_id"], fields)
        assert done["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    await learning(**{ai.AI_ENTITY: "ai_task.my_task"})
    assert entry.options[ai.AI_ENTITY] == "ai_task.my_task"
    await learning()                                                       # the field cleared: off
    assert entry.options[ai.AI_ENTITY] == ""
    assert entry.options["appliance_learning"] is True                     # the other options are kept
