"""Report a problem with a hub: the mail and the file in the shared layout, the hub ID on purpose, nothing else private."""
import json
import logging
import re
import time
from urllib.parse import parse_qs, urlparse

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cozify import problem_report
from custom_components.cozify.hub import report

from ..common import MockConfigEntry
from .conftest import HUB_ID, HUB_IP, entry_data, jwt
from .test_diagnostics import MAC, ROOM, SECRET_NAME, _devices, _setup

DOMAIN = "cozify"
OTHER_UUID = "11111111-2222-4333-8444-555555555555"
LOGGER = logging.getLogger("custom_components.cozify.hub.coordinator")


def _body(made):
    return parse_qs(urlparse(made["mailto"]).query)["body"][0]


def _file(hass):
    return list(hass.data[DOMAIN]["reports"].values())[-1]


async def _made(hass, hub_api, area="devices", text="The light does not answer.", **data):
    secret_key = jwt({"exp": time.time() + 86400 * 25})
    entry = await _setup(hass, hub_api, hub_token=secret_key, cloud_token=jwt({"exp": time.time() + 86400 * 20}),
                         hub_name=SECRET_NAME, hub_version="1.14.12.20", **data)
    c = entry.runtime_data
    c.devices["dev-light"]["state"]["owner"] = f"mail {OTHER_UUID}"
    c.rules = {"rule-1": {"config": {"name": f"{SECRET_NAME} rule", "configType": "TIMER"}, "is_on": True}}
    for n in range(7):
        LOGGER.warning("Try %s: update %s failed for %s at %s (%s) in %s", n, HUB_ID, SECRET_NAME, HUB_IP, MAC, ROOM)
    return entry, await report.async_build(hass, entry, area, "day", text), secret_key


async def test_the_report_sends_the_hub_id_and_nothing_else_private(hass, hub_api):
    entry, made, key = await _made(hass, hub_api)
    body, file_text = _body(made), _file(hass)[1]
    assert made["subject"].startswith("Cozify HUB HomeAssistant: devices (") and made["fits"]
    assert made["mailto"].startswith("mailto:support@cozify.fi?")
    assert body.splitlines()[0].endswith(f"· Hub ID {HUB_ID}")                       # on purpose
    assert "What happened:\nThe light does not answer." in body                      # the user's words, unchanged
    got = made["report"]
    assert got["schema"] == problem_report.SCHEMA and got["product"] == "hub" and got["kind"] == "problem"
    assert got["data"]["hub_id"] == HUB_ID and list(got["data"])[0] == "hub_id"
    whole = body + file_text + json.dumps(got, ensure_ascii=False)
    assert whole.count(HUB_ID) >= 3 and report.BEGIN not in body
    # take the hub ID out: nothing else private is left anywhere
    rest = whole.replace(HUB_ID, "")
    for private in (SECRET_NAME, HUB_IP, MAC, MAC.upper(), OTHER_UUID, "user@example.com", key, "cloud-token",
                    "dev-light", "dev-vu", "room-1", "scene-1", "rule-1", entry.entry_id, "wifiSsid", "NeighbourNet"):
        assert private not in rest, private
    assert not re.search(r"(?<!\w)Loft(?!\w)", rest)                                  # the short room name, whole word
    assert "[name]" in rest or "<name>" in rest
    assert re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", rest) is None


async def test_the_summary_has_the_hub_counts_by_type_unreachable_devices_and_the_newest_log_first(hass, hub_api):
    _, made, _ = await _made(hass, hub_api)
    body = _body(made)
    start = body.index("Summary of the data:")
    summary = body[start:body.index("\n\n", start)]
    assert "Hub: firmware 1.14.12.20, local, full access" in summary
    assert "Credentials: hub key 25 days left, cloud token 20 days left" in summary
    n = len(_devices())
    assert re.search(rf"Devices: {n} \(.*\d+ POWER_SOCKET", summary)
    assert re.search(r"Unreachable devices: device \d+ \(POWER_SOCKET\)", summary)
    assert "Rooms, scenes, rules: 1, 1, 1" in summary
    assert "Warnings and errors since start (7), the newest first:" in summary
    lines = [ln for ln in summary.splitlines() if "Try " in ln]
    assert [re.search(r"Try (\d)", ln).group(1) for ln in lines] == ["6", "5", "4", "3", "2"]                # newest five, newest first
    assert len(report.summary(made["report"])) < 1300                                    # about 1100 characters
    # the older two are in the details
    assert "Older warnings and errors (newest first):" in body and body.count("Try 1:") == 1 and "Try 0:" in body


async def test_devices_come_first_for_the_areas_about_devices_and_only_new_families_for_a_new_type(hass, hub_api):
    entry, made, _ = await _made(hass, hub_api, "devices")
    mail = _body(made)
    assert "Devices (" in mail and "mode_capabilities" in mail
    first = re.search(r"Devices \(.*\n  (.*)", mail).group(1)
    assert "SHUTTER" in first or "VENTILATION" in first or "VALVE" in first            # the new families first
    made = await report.async_build(hass, entry, "new_device", "hour", "x")
    mail = _body(made)
    listing = mail[mail.index("Devices ("):]
    assert "LIGHT" not in listing.split("Older")[0] and "mode_capabilities" in listing
    made = await report.async_build(hass, entry, "rules", "today", "x")
    assert "Devices (" not in _body(made) and "Rules: rule 1 (TIMER, on)" in _body(made)
    made = await report.async_build(hass, entry, "values", "week", "x")
    assert "Devices (" in _body(made) and "wrong values" in made["subject"]


async def test_the_file_has_everything_and_the_json_decodes_back(hass, hub_api):
    _, made, _ = await _made(hass, hub_api, "rules")
    filename, text = _file(hass)
    assert re.fullmatch(r"cozify-hub-report-\d{8}-\d{4}\.txt", filename)
    assert text.startswith(f"Subject: {made['subject']}\nTo: support@cozify.fi\n\n")
    assert "Devices (" in text                                                         # the file lists them for every area
    assert problem_report.decode(text) == made["report"] == json.loads(json.dumps(made["report"]))
    assert made["file_url"].startswith("/api/cozify/report/") or made["file_url"] == ""


async def test_a_long_report_is_cut_to_fit_a_mail_link_and_says_what_is_left_out(hass, hub_api):
    entry = await _setup(hass, hub_api)
    for n in range(120):
        entry.runtime_data.devices[f"x-{n}"] = {"name": f"N{n}", "type": "POWER_SOCKET", "room": ["room-1"],
            "capabilities": {"values": ["ON_OFF"]}, "state": {"type": "STATE_SOCKET", "isOn": True, "note": "w" * 80}}
    for n in range(40):
        LOGGER.warning("%s %s", "long line " * 20, n)
    made = await report.async_build(hass, entry, "devices", "day", "A long story. " * 40)
    assert made["fits"] and len(made["mailto"]) <= report.MAILTO_MAX
    body = _body(made)
    assert ("A long story. " * 40).strip() in body                                              # the user's words are never cut
    assert re.search(r"Not in this mail \(they are in the report file\): \d+ devices", body)
    assert "Devices (" in _file(hass)[1] and len(_file(hass)[1]) > len(body)
    # the file holds all of the devices
    assert len(made["report"]["data"]["devices"]) >= 120


async def test_each_step_of_fitting_is_tried_in_order(hass, hub_api, monkeypatch):
    entry = await _setup(hass, hub_api)
    for n in range(40):
        LOGGER.warning("a warning %s", n)
    sizes = []
    for step in report.MAIL_STEPS:
        monkeypatch.setattr(report, "MAIL_STEPS", (step,))
        made = await report.async_build(hass, entry, "devices", "day", "x")
        sizes.append(len(made["mailto"]))
    assert sizes == sorted(sizes, reverse=True)                                        # each step is smaller than the last
    assert "Not in this mail" in _body(made) and "settings, rules and scenes" in _body(made)


async def test_a_hub_that_is_not_connected_still_reports(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, title="Home hub", data=entry_data(), options={"read_only": True})
    entry.add_to_hass(hass)
    made = await report.async_build(hass, entry, "connection", "hour", "No connection")
    body = _body(made)
    assert "not connected" in body and "read-only access" in body and f"Hub ID {HUB_ID}" in body
    assert "Unreachable devices" not in body and "Devices:" not in body
    assert made["report"]["data"]["loaded"] is False and made["report"]["data"]["options"] == {"read_only": True}
    assert HUB_IP not in body and "Home hub" not in body
    no_id = MockConfigEntry(domain=DOMAIN, data={"kind": "hub"})
    no_id.add_to_hass(hass)
    assert "Hub ID unknown" in _body(await report.async_build(hass, no_id, "other", "day", "x"))


async def test_a_failed_poll_is_reported_without_the_address(hass, hub_api):
    entry = await _setup(hass, hub_api)
    c = entry.runtime_data
    c.last_update_success = False
    c.last_exception = RuntimeError(f"Cannot connect to host {HUB_IP}:8893 for {SECRET_NAME}")
    made = await report.async_build(hass, entry, "connection", "day", "x")
    body = _body(made)
    assert "last poll failed" in body and "last error: Cannot connect to host <private>:8893" in body
    assert HUB_IP not in body and SECRET_NAME not in body


async def test_only_the_last_files_are_kept(hass, hub_api):
    entry = await _setup(hass, hub_api)
    for _ in range(report.FILES_KEPT + 2):
        await report.async_build(hass, entry, "other", "day", "x")
    assert len(hass.data[DOMAIN]["reports"]) == report.FILES_KEPT


def test_settings_are_counted_or_shortened_and_private_ones_only_say_they_are_set():
    out = report._options({"read_only": True, "entity_names": "english", "long": "x" * 60, "hub_host": "192.0.2.1",
                           "token_x": "", "lists": [1, 2], "nothing": None, "ratio": 1.5, "owner_name": ["a"]})
    assert out == {"read_only": True, "entity_names": "english", "long": "x" * 40, "hub_host": True,
                   "token_x": False, "lists": 2, "nothing": None, "ratio": 1.5, "owner_name": 1}


def test_times_and_credentials_in_the_report():
    assert report._iso("nope") is None and report._iso(None) is None and report._iso(1e30) is None
    assert report._iso(1_800_000_000_000).startswith("2027-")
    assert report._days_left(None) is None and report._days_left(jwt({"a": 1})) is None
    assert report._days_left(jwt({"exp": time.time() + 3 * 86400 + 60})) == 3


def test_helpers_write_values_on_one_line():
    assert report._value("word") == "word" and report._value("two words") == '"two words"' and report._value("") == '""'
    assert report._value({"a": [1, 2]}) == '{"a":[1,2]}' and report._value(True) == "true"
    assert report._short("a  b\nc" * 100, 20).endswith("…") and report._short("a b", 20) == "a b"
    assert report._what({"type": "LIGHT", "manufacturer": "Acme", "model": "L1"}) == "LIGHT, Acme L1"
    assert report._what({}) == ""


def test_the_summary_names_at_most_a_few_unreachable_devices():
    gone = [{"ref": f"device {n}", "type": "LIGHT"} for n in range(1, 10)]
    text = report.summary({"data": {"counts": {"devices": 9, "rooms": 0, "scenes": 0, "rules": 0},
                                    "device_types": {"LIGHT": 9}, "unreachable_devices": gone}})
    assert "device 6 (LIGHT), 3 more" in text and "device 7" not in text
    assert "Unreachable devices: none" in report.summary({"data": {"counts": {"devices": 2}}})
    assert "Unreachable devices" not in report.summary({"data": {"counts": {"devices": 0}}})


async def test_the_options_menu_has_a_report_and_the_send_page_changes_nothing(hass, hub_api):
    entry = await _setup(hass, hub_api, hub_token="hub-key")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU and "hub_report" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "hub_report"})
    assert result["step_id"] == "hub_report" and result["description_placeholders"] == {"address": "support@cozify.fi"}
    assert {str(k): k.default() if callable(k.default) else None for k in result["data_schema"].schema}["report_area"] == "devices"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"report_area": "devices", "report_when": "day", "report_text": "It is broken"})
    assert result["step_id"] == "report_fits"
    placeholders = result["description_placeholders"]
    assert placeholders["subject"].startswith("Cozify HUB HomeAssistant: devices (")
    assert placeholders["mailto"].startswith("mailto:support@cozify.fi?") and placeholders["address"] == "support@cozify.fi"
    before = dict(entry.options)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY and dict(entry.options) == before


async def test_without_the_report_the_options_open_at_the_settings(hass, hub_api, monkeypatch):
    monkeypatch.setattr(report, "PROBLEM_REPORT", False)
    entry = await _setup(hass, hub_api)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "hub_settings"


def test_the_report_texts_are_in_every_language_without_apostrophes():
    from pathlib import Path
    base = Path(__file__).parents[2] / "custom_components" / "cozify"
    for name in ("strings.json", "translations/en.json", "translations/sv.json", "translations/fi.json"):
        d = json.loads((base / name).read_text(encoding="utf-8"))
        assert "'" not in json.dumps(d["options"]["step"]["hub_report"], ensure_ascii=False), name
        assert {"hub_settings", "hub_report"} <= set(d["options"]["step"]["init"]["menu_options"])
        assert set(d["selector"]["hub_report_area"]["options"]) == set(report.AREAS)
        assert "{address}" in d["options"]["step"]["hub_report"]["description"]
