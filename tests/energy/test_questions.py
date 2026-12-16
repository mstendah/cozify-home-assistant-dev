"""Questions to the user: the phone notification with answer buttons, and what the buttons do."""
import time

from homeassistant.core import ServiceCall
from homeassistant.helpers import issue_registry as ir

from custom_components.cozify.energy import questions
from custom_components.cozify.energy.const import DOMAIN
from custom_components.cozify.energy.nilm.signatures import Cycle

from .test_appliance_learning import _setup
from .test_evidence_and_household import _asked


def _phone(hass, name="mobile_app_test_phone"):
    calls: list[ServiceCall] = []

    async def handler(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("notify", name, handler)
    return calls


def test_only_a_mobile_app_service_is_a_phone():
    assert questions.phone_service({}) == ""
    assert questions.phone_service({"ask_phone": "notify.mobile_app_x"}) == "mobile_app_x"
    assert questions.phone_service({"ask_phone": "mobile_app_x"}) == "mobile_app_x"
    assert questions.phone_service({"ask_phone": "notify.smtp"}) == ""


async def test_nothing_goes_to_a_phone_unless_one_is_chosen(hass, mock_meter, tmp_path):
    calls = _phone(hass)
    await _asked(hass, mock_meter, tmp_path)
    assert calls == []


async def test_the_same_question_reaches_the_phone_and_its_buttons_answer_it(hass, mock_meter, tmp_path):
    calls = _phone(hass)
    entry, rt = await _asked(hass, mock_meter, tmp_path, {"ask_phone": "notify.mobile_app_test_phone"})
    assert len(calls) == 1
    data = calls[0].data
    assert "Kaffemaskinen" in data["title"] and "Coffee machine" in data["message"]
    actions = data["data"]["actions"]
    assert [a["title"] for a in actions] == ["Same appliance", "Different", "Not sure"]
    different = next(a["action"] for a in actions if a["title"] == "Different")
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": different})
    await hass.async_block_till_done()
    assert ("Kaffemaskinen", "Coffee machine") in rt.store.not_same()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"same_{entry.entry_id}_kaffemaskinen") is None
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": different})      # a second tap does nothing more
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": "SOMETHING_ELSE"})
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": "COZIFY_unknown_same"})
    await hass.async_block_till_done()


async def test_an_unnamed_event_goes_to_the_phone_with_its_best_guesses(hass, mock_meter, tmp_path):
    calls = _phone(hass)
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True, "ask_phone": "notify.mobile_app_test_phone"}, tmp_path)
    rt = entry.runtime_data.nilm
    cid = rt.store.add_cycle(Cycle(1000.0, 1050.0, [0.0, 1490.0, 0.0], [0.0, 0.0, 0.0], 0.0))
    payload = {"cycle_id": cid, "power_w": 1490, "duration_s": 50,
               "alternatives": [{"name": "Kettle", "score": 0.6}, {"name": "Toaster", "score": 0.5}, {"name": "Oven", "score": 0.4}]}
    questions.async_ask_name(hass, rt, payload)
    await hass.async_block_till_done()
    actions = calls[0].data["data"]["actions"]
    assert [a["title"] for a in actions] == ["Kettle", "Toaster", "Other"] and actions[2]["action"] == "URI"
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": actions[1]["action"]})
    await hass.async_block_till_done()
    assert rt.store.get_cycle(cid)[1]["label"] == "Toaster"
    # nothing to ask without a phone, an event id or a guess
    questions.async_ask_name(hass, rt, {**payload, "alternatives": []})
    questions.async_ask_name(hass, rt, {**payload, "cycle_id": 0})
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_at_most_four_questions_an_hour_and_a_failing_phone_is_quiet(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True, "ask_phone": "notify.mobile_app_missing"}, tmp_path)
    rt = entry.runtime_data.nilm
    questions.async_ask_name(hass, rt, {"cycle_id": 5, "power_w": 2000, "duration_s": 9, "alternatives": [{"name": "Kettle"}]})
    await hass.async_block_till_done()                       # no such service: logged at debug, not raised
    state = questions._state(hass)
    state["sent"][:] = [time.time()] * questions.MAX_PER_HOUR
    assert questions._allowed(hass) is False
    state["sent"][:] = [time.time() - 4000]
    assert questions._allowed(hass) is True


async def test_an_answer_for_a_meter_that_is_gone_is_not_applied(hass):
    assert await questions.async_answer(hass, {"kind": "same", "entry_id": "gone", "device": "a", "appliance": "b"},
                                        "same") is False


async def test_a_busy_hour_sends_no_more_and_old_questions_are_forgotten(hass, mock_meter, tmp_path):
    calls = _phone(hass)
    entry, rt = await _asked(hass, mock_meter, tmp_path, {"ask_phone": "notify.mobile_app_test_phone"})
    state = questions._state(hass)
    state["sent"][:] = [time.time()] * questions.MAX_PER_HOUR
    before = len(calls)
    await questions._phone_same(hass, "mobile_app_test_phone", entry.entry_id, "a", "b", {"device": "a", "appliance": "b", "when": "", "last": ""})
    await questions._phone_name(hass, "mobile_app_test_phone", entry.entry_id, {"cycle_id": 1, "power_w": 1000}, ["Kettle"])
    assert len(calls) == before
    state["sent"].clear()
    for i in range(60):
        questions._token(hass, {"kind": "same", "n": i})
    assert len(state["pending"]) <= 51


async def test_a_wrong_button_or_a_failing_answer_does_nothing_harmful(hass, mock_meter, tmp_path, caplog):
    entry, rt = await _asked(hass, mock_meter, tmp_path)
    same = {"kind": "same", "entry_id": entry.entry_id, "device": "Kaffemaskinen", "appliance": "Coffee machine"}
    assert await questions.async_answer(hass, same, "nonsense") is False
    assert await questions.async_answer(hass, {"kind": "name", "entry_id": entry.entry_id, "cycle_id": 1, "names": ["A"]}, "7") is False
    token = questions._token(hass, {"kind": "name", "entry_id": entry.entry_id, "cycle_id": 999999, "names": ["A"]})
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": f"COZIFY_{token}_0"})      # the event is gone
    await hass.async_block_till_done()
    assert "could not be applied" in caplog.text and token in questions._state(hass)["pending"]


async def test_the_repair_answers_same_and_not_sure(hass, mock_meter, tmp_path):
    from custom_components.cozify.repairs import async_create_fix_flow
    entry, rt = await _asked(hass, mock_meter, tmp_path)
    data = {"entry_id": entry.entry_id, "device": "Kaffemaskinen", "appliance": "Coffee machine"}
    flow = await async_create_fix_flow(hass, "same", data)
    flow.hass = hass
    assert (await flow.async_step_not_sure())["type"] == "create_entry"
    flow = await async_create_fix_flow(hass, "same", data)
    flow.hass = hass
    assert (await flow.async_step_same())["type"] == "create_entry"
    assert "Coffee machine" in rt.metered_appliances()


async def test_the_not_sure_button_has_an_underscore_of_its_own_and_still_works(hass, mock_meter, tmp_path):
    calls = _phone(hass)
    entry, rt = await _asked(hass, mock_meter, tmp_path, {"ask_phone": "notify.mobile_app_test_phone"})
    not_sure = next(a["action"] for a in calls[0].data["data"]["actions"] if a["title"] == "Not sure")
    assert not_sure.endswith("_not_sure")
    hass.bus.async_fire(questions.ACTION_EVENT, {"action": not_sure})
    await hass.async_block_till_done()
    assert not rt._same.get(("Kaffemaskinen", "Coffee machine")) and not rt.store.not_same()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"same_{entry.entry_id}_kaffemaskinen") is None
