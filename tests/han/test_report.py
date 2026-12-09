"""Report a problem with a Cozify HAN: a finished mail with the data needed, sent by the user's own mail app."""
import json
from urllib.parse import parse_qs, urlparse

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component

from custom_components.cozify.han import report
from custom_components.cozify.han.const import DOMAIN

from .conftest import CONFIG, HAN_INFO, HOST
from .conftest import setup_han as _setup

# the feature is off in a build that must not offer it; its parts are still tested where it is on
on = pytest.mark.skipif(not report.PROBLEM_REPORT, reason="problem report is turned off in this build")


def _private():
    """Everything in the fake meter that says who or where the user is."""
    found = {HOST, "han_entry"}
    for src in (HAN_INFO, CONFIG):
        for key, value in src.items():
            if any(w in key.lower() for w in ("mac", "serial", "ssid", "host", "uuid")) \
                    and isinstance(value, str) and len(value) > 3:
                found.add(value)
    return found


async def test_the_report_has_what_is_needed_and_nothing_private(hass, mock_han, tmp_path):
    mock_han()
    entry = await _setup(hass, {"house_name": "Example House", "prefer_sse": False}, tmp_path)
    made = await report.async_build(hass, entry, "values", "day",
                                    "The power shows zero. Write to me at someone@example.com")
    assert made["subject"].startswith("Cozify HAN HomeAssistant: wrong values (")
    assert made["fits"] and len(made["mailto"]) <= report.MAILTO_MAX
    q = parse_qs(urlparse(made["mailto"]).query)
    assert made["mailto"].startswith("mailto:support@cozify.fi?") and q["subject"] == [made["subject"]]
    body = q["body"][0]
    assert "What happened:\nThe power shows zero" in body               # the user's words, in clear text on top
    assert report.BEGIN not in body
    got = made["report"]
    assert got["schema"] == 1 and got["product"] == "han" and got["kind"] == "problem"
    assert got["integration"]["domain"] == DOMAIN and got["report"]["area"] == "values"
    assert got["data"]["meter"] and got["data"]["meters_configured"] == 1
    assert "learning" not in got["data"]                               # the learning has a report of its own
    whole = json.dumps(made["report"], ensure_ascii=False) + body
    for secret in (*_private(), "Example House", entry.entry_id):
        assert secret not in whole, secret
    # what the user writes is theirs and stays readable on top; in the data block it is scrubbed like the rest
    assert "someone@example.com" not in json.dumps(made["report"], ensure_ascii=False)
    assert got["data"]["options"]["house_name"] == len("Example House")      # that it is set, not what it is


async def test_no_address_of_any_spelling_among_the_meter_values(hass, mock_han, tmp_path):
    """The meter calls its wired address conf_ethIp; the first real report had it."""
    mock_han()
    entry = await _setup(hass, {"prefer_sse": False}, tmp_path)
    made = await report.async_build(hass, entry, "connection", "day", "x")
    keys = [k.lower() for k in made["report"]["data"]["meter"]]
    assert keys and not [k for k in keys if k.endswith("ip") or "mac" in k or "ssid" in k or "serial" in k]


@on
async def test_the_file_has_it_all_and_the_options_reload_nothing(hass, hass_client, mock_han, tmp_path):
    mock_han()
    assert await async_setup_component(hass, "http", {})            # the web server, for the file link
    entry = await _setup(hass, {"prefer_sse": False}, tmp_path)
    client = await hass_client()
    coordinator = entry.runtime_data.coordinator
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["menu_options"] == ["general", "pricing", "alarms", "learning_menu", "dashboard", "han_report"]
    step = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "han_report"})
    assert step["type"] is FlowResultType.FORM and step["step_id"] == "han_report"
    step = await hass.config_entries.options.async_configure(step["flow_id"], {
        "report_area": "values", "report_when": "hour", "report_text": "The power shows zero"})
    assert step["step_id"] == "report_fits"
    ph = step["description_placeholders"]
    assert ph["mailto"].startswith("mailto:support@cozify.fi?subject=Cozify%20HAN%20HomeAssistant%3A%20wrong%20values")
    assert "authSig=" in ph["file"] and ph["address"] == "support@cozify.fi"
    resp = await client.get(ph["file"])
    assert resp.status == 200 and "attachment" in resp.headers["Content-Disposition"]
    text = await resp.text()
    assert text.startswith("Subject: Cozify HAN HomeAssistant: wrong values (") and '"schema": 1' in text
    assert report.decode(text)["product"] == "han"
    assert (await client.get(f"/api/{DOMAIN}/report/nope")).status == 404
    before = dict(entry.options)
    done = await hass.config_entries.options.async_configure(step["flow_id"], {})
    await hass.async_block_till_done()
    assert done["type"] is FlowResultType.CREATE_ENTRY and dict(entry.options) == before
    assert entry.runtime_data.coordinator is coordinator           # nothing was reloaded


def test_every_language_has_the_report_areas():
    from pathlib import Path

    base = Path(__file__).parents[2] / "custom_components" / "cozify"
    for name in ("strings.json", "translations/en.json", "translations/sv.json", "translations/fi.json"):
        d = json.loads((base / name).read_text(encoding="utf-8"))
        assert "'" not in json.dumps(d["options"]["step"]["han_report"], ensure_ascii=False), name
        assert set(d["selector"]["han_report_area"]["options"]) == set(report.AREAS)
        assert set(d["selector"]["report_when"]["options"]) == set(report.WHENS)


async def test_the_alarms_are_in_the_report_as_numbers_only(hass, mock_han, tmp_path):
    mock_han()
    entry = await _setup(hass, {"prefer_sse": False}, tmp_path)
    made = await report.async_build(hass, entry, "values", "day", "The alarm did not come")
    alarms = made["report"]["data"]["alarms"]
    assert alarms["fuse_level"] == "ok" and alarms["effect_level"] == "ok" and alarms["periods"] == 4
    assert all(isinstance(v, (int, float, bool, str)) or v is None for v in alarms.values())
    assert "Alarms: fuse ok" in made["body"] or "Alarms: fuse ok" in report.summary(made["report"])


async def test_a_report_without_alarms_has_none(hass, mock_han, tmp_path):
    mock_han()
    entry = await _setup(hass, {"prefer_sse": False}, tmp_path)
    entry.runtime_data.alarms = None
    made = await report.async_build(hass, entry, "values", "day", "x")
    assert made["report"]["data"]["alarms"] is None and "Alarms:" not in report.summary(made["report"])
