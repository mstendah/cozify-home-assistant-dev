"""Contribute: the export of learned signatures as a file for a pull request. Only type, brand, model and
numbers; never the user's name for an appliance; nothing is sent and nothing needs a token."""
import json

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.cozify.const import DOMAIN
from custom_components.cozify.energy import contribute, describe, household
from custom_components.cozify.energy import library_core as core
from custom_components.cozify.energy.nilm.signatures import Cycle
from custom_components.cozify.energy.nilm.store import signature_id

from .test_appliance_learning import _setup

SECRET_NAME = "Grandma's secret sauna"


def _learn(rt, name, dp, n=6, category="sauna", dq=(0.0, 0.0, 0.0)):
    for i in range(n):
        rt.store.learn(signature_id(name), name, category, Cycle(1000.0 * i, 1000.0 * i + 600 + 60 * i, list(dp), list(dq)))
    rt.engine.refresh_personal()


async def _export(hass):
    return await hass.services.async_call(DOMAIN, "export_signatures", {}, blocking=True, return_response=True)


async def test_nothing_learned_nothing_to_contribute(hass, mock_meter, tmp_path, aioclient_mock):
    mock_meter()
    await _setup(hass, {}, tmp_path)
    with pytest.raises(ServiceValidationError) as err:
        await _export(hass)
    assert err.value.translation_key == "nothing_to_contribute"
    assert aioclient_mock.call_count == 0


async def test_the_file_has_only_type_brand_model_and_numbers(hass, mock_meter, tmp_path, aioclient_mock, hass_client):
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, "http", {})
    mock_meter()
    options = {describe.DESCRIBED: [{"name": SECRET_NAME, "brand": "Example", "model": "Example X1", "type": "sauna_heater"}]}
    entry = await _setup(hass, options, tmp_path)
    rt = entry.runtime_data.nilm
    _learn(rt, SECRET_NAME, (2300.0, 2310.0, 2290.0), dq=(10.0, 10.0, 10.0))
    got = await _export(hass)
    assert got["count"] == 1 and got["left_out"]["too_few_runs"] == 0
    item = got["contribution"]["signatures"][0]
    assert item["type"] == "sauna_heater" and item["brand"] == "Example" and item["model"] == "X1"
    assert item["phases"] == 3 and item["power_w"] == [2300, 2300, 2300] and item["n"] == 6 and item["meter"] == "phases"
    assert item["reactive_ratio"] == 0.0 and set(item) <= core.FIELDS
    assert core.validate(got["contribution"]) == [item]
    assert "Example X1" in got["preview"] and SECRET_NAME not in json.dumps(got)
    # the file the user can attach: the same data, a random name, no network, no token
    client = await hass_client()
    resp = await client.get(got["file_url"])
    text = await resp.text()
    assert resp.status == 200 and json.loads(text) == got["contribution"] and SECRET_NAME not in text
    assert got["file_name"].startswith(contribute.FILE_PREFIX) and got["file_name"].endswith(".json")
    assert aioclient_mock.call_count == 0


async def test_names_that_are_not_a_brand_are_dropped_not_shared(hass, mock_meter, tmp_path):
    mock_meter()
    options = {describe.DESCRIBED: [{"name": "Washer", "brand": "a@example.com", "model": "a@example.com wm", "type": "washing_machine"}]}
    entry = await _setup(hass, options, tmp_path)
    _learn(entry.runtime_data.nilm, "Washer", (2000.0, 0.0, 0.0), category="laundry")
    got = await _export(hass)
    item = got["contribution"]["signatures"][0]
    assert item["type"] == "washing_machine" and "brand" not in item and "model" not in item
    assert "example.com" not in json.dumps(got["contribution"])


async def test_only_what_is_confirmed_and_typed_is_exported(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {household.HAVE: ["ev", "dishwasher"], household.HEATING: "district"}, tmp_path)
    rt = entry.runtime_data.nilm
    _learn(rt, "Sauna", (2300.0, 2300.0, 2300.0))                   # not in the household answers
    _learn(rt, "Thing", (1500.0, 0.0, 0.0), category="other")         # no type can be told
    _learn(rt, "Kettle", (2000.0, 0.0, 0.0), n=3, category="kitchen")  # too few runs
    _learn(rt, "Dishwasher", (2000.0, 1500.0, 0.0), category="kitchen")  # two phases
    _learn(rt, "Oven", (0.0, 0.0, 2200.0), category="kitchen")       # one phase: fine, and it is in no household list
    _learn(rt, "Toaster", (0.0, 900.0, 0.0), category="kitchen")
    got = await _export(hass)
    types = sorted(i["type"] for i in got["contribution"]["signatures"])
    assert types == ["oven", "toaster"]
    assert got["left_out"] == {"too_few_runs": 1, "no_type": 1, "phases": 1, "not_in_household": 1, "not_shareable": 0}


async def test_a_heat_pump_home_may_share_an_air_heat_pump(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {household.HAVE: [], household.HEATING: "heat_pump"}, tmp_path)
    _learn(entry.runtime_data.nilm, "Air heat pump", (900.0, 0.0, 0.0), category="heating")
    got = await _export(hass)
    assert got["contribution"]["signatures"][0]["type"] == "air_heat_pump"


async def test_one_total_power_is_marked_as_total(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    rt = entry.runtime_data.nilm
    rt.engine.library.blind = True
    _learn(rt, "Kettle", (2000.0, 0.0, 0.0), category="kitchen")
    assert (await _export(hass))["contribution"]["signatures"][0]["meter"] == "total"


async def test_the_unshareable_row_is_counted(hass, mock_meter, tmp_path, monkeypatch):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    _learn(entry.runtime_data.nilm, "Kettle", (2000.0, 0.0, 0.0), category="kitchen")
    monkeypatch.setattr(core, "candidate", lambda *a, **k: None)
    items, left = contribute.candidates(entry.runtime_data.nilm)
    assert items == [] and left["not_shareable"] == 1


async def test_older_files_are_dropped_and_the_view_may_be_absent(hass, mock_meter, tmp_path, monkeypatch):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    _learn(entry.runtime_data.nilm, "Kettle", (2000.0, 0.0, 0.0), category="kitchen")
    for _ in range(6):
        await _export(hass)
    assert len(hass.data[DOMAIN]["reports"]) == 5
    monkeypatch.setattr("custom_components.cozify.problem_report._serve", lambda hass: False)
    assert (await _export(hass))["file_url"] == ""
