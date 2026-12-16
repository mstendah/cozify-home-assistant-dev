"""The ready-made dashboard (1.8.0): naming entities and the websocket entity lookup."""
import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.cozify.energy.const import DOMAIN
from custom_components.cozify.energy.naming import event_option

from .conftest import POWER, PRICE, TOTAL
from .test_appliance_learning import _feed, _setup

PICK = "select.cozify_energy_event_to_name"
NAME = "text.cozify_energy_appliance_name"
CATEGORY = "select.cozify_energy_appliance_category"
LABEL = "button.cozify_energy_name_event"
IGNORE = "button.cozify_energy_ignore_event"
UNKNOWN = "sensor.cozify_energy_unknown_appliance_events"
KETTLE = [(30, (200, 100, 100)), (90, (200, 100, 740)), (30, (200, 100, 100))]


async def _press(hass, entity_id):
    await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)


async def test_name_an_event_from_the_dashboard(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    assert hass.states.get(PICK).attributes["options"] == ["–"]
    assert hass.states.get(PICK).state == "–"
    assert hass.states.get(CATEGORY).state == "other"

    # Nothing picked yet: the button explains what to do instead of failing silently.
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, LABEL)
    assert err.value.translation_key == "pick_event"

    rt = await _feed(hass, entry, KETTLE)
    options = hass.states.get(PICK).attributes["options"][1:]
    assert len(options) == 1 and options[0].startswith("#")
    await hass.services.async_call("select", "select_option", {"entity_id": PICK, "option": options[0]}, blocking=True)
    assert hass.states.get(PICK).state == options[0]

    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, LABEL)
    assert err.value.translation_key == "enter_name"

    await hass.services.async_call("text", "set_value", {"entity_id": NAME, "value": " Vattenkokare "}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": CATEGORY, "option": "kitchen"}, blocking=True)
    assert hass.states.get(NAME).state == "Vattenkokare"
    await _press(hass, LABEL)
    await hass.async_block_till_done()

    assert rt.appliances() == {"Vattenkokare": "kitchen"}
    assert hass.states.get("binary_sensor.cozify_energy_vattenkokare") is not None
    assert hass.states.get(UNKNOWN).state == "0"
    assert hass.states.get(PICK).attributes["options"] == ["–"]
    assert hass.states.get(NAME).state == ""                      # ready for the next one


async def test_ignore_an_event_from_the_dashboard(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _feed(hass, entry, KETTLE)
    option = hass.states.get(PICK).attributes["options"][1]
    await hass.services.async_call("select", "select_option", {"entity_id": PICK, "option": option}, blocking=True)
    await _press(hass, IGNORE)
    await hass.async_block_till_done()
    assert rt.store.count("ignored") == 1
    assert hass.states.get(UNKNOWN).state == "0"
    assert rt.appliances() == {}


async def test_suggestion_fills_in_the_name(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = entry.runtime_data.nilm
    rt.stats = {**rt.stats, "unknown_events": [
        {"id": 7, "start": 1735682400, "end": 1735682600, "power_w": 2100, "phases": 1, "suggestion": "Torktumlare"}]}
    rt.async_pick(7)
    await hass.async_block_till_done()
    assert hass.states.get(NAME).state == "Torktumlare"
    assert hass.states.get(PICK).state == event_option(rt.stats["unknown_events"][0])
    assert hass.states.get(PICK).attributes["suggestion"] == "Torktumlare"


async def test_websocket_lists_the_entities_by_role(hass, mock_meter, tmp_path, hass_ws_client):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/energy_dashboard"})
    msg = await client.receive_json()
    assert msg["success"]
    meter = msg["result"]["meters"][0]
    assert meter["entry_id"] == entry.entry_id and meter["learning"] is True and meter["loaded"] is True
    assert meter["source"] == "entities" and meter["meter"] == {"power": POWER, "total": TOTAL, "price": PRICE}
    ents = meter["entities"]
    assert ents["nilm_pick"] == PICK and ents["nilm_label"] == LABEL
    assert ents["nilm_status"] == "sensor.cozify_energy_appliance_learning_status"
    assert meter["appliances"] == []


def _save(entry_id, **values):
    return {"type": f"{DOMAIN}/energy_settings_save", "entry_id": entry_id, "section": "household", "values": values}


async def test_the_household_questions_are_saved_from_the_dashboard(hass, mock_meter, tmp_path, hass_ws_client):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/energy_dashboard"})
    meter = (await client.receive_json())["result"]["meters"][0]
    assert meter["setup"] is False and meter["household"] == {"heating": None, "have": [], "models": {}}
    assert "district" in meter["choices"]["heating"] and "sauna" in meter["choices"]["kinds"]

    await client.send_json({"id": 2, **_save(entry.entry_id, heating="electric", have=["sauna", "ev", "sauna"],
                                             models={"sauna": "  Harvia Kivi PI70 ", "washer": "Miele", "ev": " "})})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    options = entry.options
    assert options["household_heating"] == "electric" and options["household_appliances"] == ["sauna", "ev"]
    assert options["household_models"] == {"sauna": "Harvia Kivi PI70"}      # only what the home has, trimmed

    await client.send_json({"id": 3, "type": f"{DOMAIN}/energy_dashboard"})
    meter = (await client.receive_json())["result"]["meters"][0]
    assert meter["setup"] is True and meter["household"]["have"] == ["sauna", "ev"]

    await client.send_json({"id": 4, **_save(entry.entry_id, have=[])})        # nothing: heating and models cleared
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert "household_heating" not in entry.options and entry.options["household_appliances"] == []


async def test_the_household_answers_are_checked_like_configure(hass, mock_meter, tmp_path, hass_ws_client):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    client = await hass_ws_client(hass)
    for n, values in enumerate([{"heating": "coal"}, {"have": ["toaster"]}, {"models": {"sauna": "x" * 81}}], start=1):
        await client.send_json({"id": n, **_save(entry.entry_id, **values)})
        msg = await client.receive_json()
        assert not msg["success"] and msg["error"]["code"] == "invalid_format"
    await client.send_json({"id": 9, **_save("no-such-meter", heating="district")})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "not_found"
    assert "household_heating" not in entry.options


async def test_only_an_administrator_can_save_settings_from_the_dashboard(hass, mock_meter, tmp_path, hass_ws_client,
                                                                          hass_read_only_access_token):
    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json({"id": 1, **_save(entry.entry_id, heating="district")})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unauthorized"
    assert "household_heating" not in entry.options


def test_strategy_file_is_shipped():
    from pathlib import Path

    from custom_components.cozify.energy import dashboard

    js = Path(dashboard.__file__).parent.parent / "frontend" / dashboard.JS_FILE
    text = js.read_text()
    assert 'const TYPE = "cozify-energy";' in text
    assert "`ll-strategy-dashboard-${TYPE}`" in text
    assert "window.customStrategies" in text
    for lang in ("sv:", "fi:", "en:"):
        assert lang in text


async def test_strategy_is_served_once_with_the_version(hass):
    from unittest.mock import AsyncMock, MagicMock, patch

    from custom_components.cozify.energy import dashboard

    hass.config.components.add("frontend")
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await dashboard.async_setup_dashboard(hass)
        await dashboard.async_setup_dashboard(hass)       # a second meter adds nothing
    hass.http.async_register_static_paths.assert_awaited_once()
    cfg = hass.http.async_register_static_paths.await_args.args[0][0]
    assert cfg.url_path == "/cozify" and cfg.path.endswith("frontend")
    add_js.assert_called_once()
    url = add_js.call_args.args[1]
    assert url.startswith("/cozify/cozify-energy-strategy.js?v=")


async def test_small_events_are_counted_not_listed(hass, mock_meter, tmp_path):
    """1.10.0: events under 0.3 kW are counted; the list for naming has the ones worth naming."""
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _feed(hass, entry, [(30, (200, 100, 100)), (90, (200, 100, 300)), (30, (200, 100, 100))])  # 0.2 kW
    await _feed(hass, entry, KETTLE)                                                                       # 0.64 kW
    await hass.async_add_executor_job(rt.refresh_stats)
    assert [round(e["power_w"], -1) for e in rt.stats["unknown_events"]] == [640]
    assert rt.stats["unknown_small"] == 1


async def test_category_is_guessed_from_the_name(hass, mock_meter, tmp_path):
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _feed(hass, entry, KETTLE)
    option = hass.states.get(PICK).attributes["options"][1]
    await hass.services.async_call("select", "select_option", {"entity_id": PICK, "option": option}, blocking=True)
    await hass.services.async_call("text", "set_value", {"entity_id": NAME, "value": "Vattenkokare"}, blocking=True)
    await _press(hass, LABEL)
    await hass.async_block_till_done()
    assert rt.appliances() == {"Vattenkokare": "kitchen"}
    attrs = hass.states.get("binary_sensor.cozify_energy_vattenkokare").attributes
    assert attrs["energy_today_kwh"] > 0 and attrs["currency"] == "EUR"
    assert attrs["cost_today"] == pytest.approx(attrs["energy_today_kwh"] * 8.123456 / 100, abs=0.001)


def test_purge_forgets_hints_of_devices_no_longer_followed(tmp_path):
    from custom_components.cozify.energy.nilm import Store
    from custom_components.cozify.energy.nilm.signatures import Cycle

    store = Store(str(tmp_path / "a.db"))
    store.add_assoc("1:20", {"sensor.cpu_temperature", "sensor.sauna_temperature"})
    c = Cycle(start=1000.0, end=1600.0, dp=[0.0, 0.0, 2000.0], rise_s=2.0)
    old = store.add_cycle(c, label="HomeAssistant", label_src="context")
    good = store.add_cycle(c, label="Bastun", label_src="context")
    removed, cleared = store.purge_hints({"sensor.sauna_temperature"}, {"Bastun"})
    assert (removed, cleared) == (1, 1)
    assert [e for _, e, _ in store.top_assoc()] == ["sensor.sauna_temperature"]
    labels = {r["id"]: r["label"] for r in store.db.execute("SELECT id, label FROM cycles")}
    assert labels == {old: None, good: "Bastun"}
    store.close()


SKIP = "button.cozify_energy_skip_event"


async def test_asks_about_one_event_at_a_time(hass, mock_meter, tmp_path):
    """1.12.0: the event with a suggestion is picked first; Skip moves on; naming picks the next."""
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = entry.runtime_data.nilm
    rt.stats = {**rt.stats, "unknown_events": [
        {"id": 9, "start": 1735682400, "end": 1735682600, "power_w": 900, "phases": 1, "suggestion": None},
        {"id": 8, "start": 1735680000, "end": 1735680300, "power_w": 2100, "phases": 3, "suggestion": "Torktumlare"},
        {"id": 7, "start": 1735670000, "end": 1735670300, "power_w": 700, "phases": 1, "suggestion": None}]}
    rt.async_auto_pick()
    await hass.async_block_till_done()
    assert hass.states.get(PICK).attributes["cycle_id"] == 8      # the one with a suggestion
    assert hass.states.get(NAME).state == "Torktumlare"

    await _press(hass, SKIP)
    await hass.async_block_till_done()
    assert hass.states.get(PICK).attributes["cycle_id"] == 9      # next, newest first; 8 is skipped
    await _press(hass, SKIP)
    await _press(hass, SKIP)
    await hass.async_block_till_done()
    assert hass.states.get(PICK).state == "–"                     # nothing left to ask about


def test_temperature_hints_are_named_after_the_appliance():
    from custom_components.cozify.energy.nilm_runtime import APPLIANCE_WORDS, _clean_sensor_name
    assert _clean_sensor_name("Kitchen Fridge Ruuvi Temperature") == "Kitchen Fridge"
    assert _clean_sensor_name("Sauna Ruuvi") == "Sauna"
    assert APPLIANCE_WORDS.search("Kylskåp köket") and not APPLIANCE_WORDS.search("Vardagsrummet")


async def test_recognised_sauna_counts_as_the_users_own(hass, mock_meter, tmp_path):
    """1.13.3: "Bastuaggregat" from the library is the same thing as the "Bastun" you named."""
    from custom_components.cozify.energy.nilm.signatures import Cycle
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = entry.runtime_data.nilm
    import time as _t
    now = _t.time()
    cid = rt.store.add_cycle(Cycle(now - 9000, now - 8000, [2300, 2300, 0], [0, 0, 0], 2.0))
    await hass.async_add_executor_job(rt.engine.label, cid, "Bastun", "heating")
    for i in range(5):
        rt.store.add_cycle(Cycle(now - 7000 + i * 600, now - 6700 + i * 600, [3000, 3000, 3000], [0, 0, 0], 2.0),
                           None, 0.8, "Bastuaggregat", "auto:seed", "auto")
    await hass.async_add_executor_job(rt.refresh_stats)
    assert "Bastuaggregat" not in rt.appliances() and "Bastun" in rt.appliances()
    await hass.async_add_executor_job(rt.refresh_energy)
    from homeassistant.util import dt as dt_util
    assert "Bastuaggregat" not in rt.energy_today
    if (dt_util.now() - dt_util.start_of_local_day()).total_seconds() > 3 * 3600:   # the cycles are from today
        assert rt.energy_today.get("Bastun", 0) > 0


async def test_one_tap_names_the_event(hass, mock_meter, tmp_path):
    """1.14.0: the offered names are buttons; pressing one names the event."""
    mock_meter()
    entry = await _setup(hass, {"appliance_learning": True}, tmp_path)
    rt = await _feed(hass, entry, KETTLE)
    await hass.async_add_executor_job(rt.refresh_stats)
    rt.async_auto_pick()
    await hass.async_block_till_done()
    attrs = hass.states.get(PICK).attributes
    assert attrs["cycle_id"] is not None and attrs["similar"] >= 1 and attrs["power_w"] > 500
    ev = rt.unknown_event(attrs["cycle_id"])
    ev["choices"] = ["Vattenkokare"]
    await _press(hass, "button.cozify_energy_suggested_name_1")
    await hass.async_block_till_done()
    assert "Vattenkokare" in rt.appliances() and rt.appliances()["Vattenkokare"] == "kitchen"
    with pytest.raises(HomeAssistantError):
        await _press(hass, "button.cozify_energy_suggested_name_3")


def test_names_and_errors_are_escaped_in_button_card_html():
    """Appliance and device names come from users and other integrations; button-card renders HTML."""
    import re
    from pathlib import Path

    js = (Path(__file__).parents[2] / "custom_components" / "cozify" / "frontend"
          / "cozify-energy-strategy.js").read_text(encoding="utf-8")
    assert "const escH = ${ESC_JS};" in js
    # names in panels go through nm(), which escapes the shortened name and the tooltip with escH
    assert "const nm = (n) => '<span title=\"' + escH(loc(n)) + '\">' + escH(short(loc(n))) + '</span>';" in js
    for needle in ("nm(d.name)", "nm(x.name)", "nm(r.name)", "escH(st('${s}'))"):
        assert needle in js, needle
    assert "tile.name = `[[[ return ${ESC_JS}(" in js
    assert not re.search(r"line\([^;]*, d\.name \+", js)


async def test_the_appliances_found_are_listed_and_the_lost_ones_left_out(hass, mock_meter, tmp_path):
    from homeassistant.helpers import entity_registry as er

    from custom_components.cozify.energy.dashboard import meters

    mock_meter()
    entry = await _setup(hass, {}, tmp_path)
    reg = er.async_get(hass)
    found = reg.async_get_or_create("binary_sensor", DOMAIN, "nilm_entry_appliance_sauna", config_entry=entry)
    lost = reg.async_get_or_create("binary_sensor", DOMAIN, "nilm_entry_appliance_kettle", config_entry=entry)
    reg.async_get_or_create("binary_sensor", DOMAIN, "nilm_entry_appliance_oven", config_entry=entry,
                            disabled_by=er.RegistryEntryDisabler.USER)
    reg.async_get_or_create("sensor", DOMAIN, "elsewhere_nilm_status", config_entry=entry)
    hass.states.async_set(found.entity_id, "off")
    hass.states.async_set(lost.entity_id, "unavailable")
    assert meters(hass)[0]["appliances"] == [found.entity_id]


async def test_a_hidden_meter_keeps_its_switches_in_the_hidden_list(hass, mock_meter, tmp_path):
    from homeassistant.helpers import entity_registry as er

    from custom_components.cozify.energy.dashboard import hidden_meters, meters
    from custom_components.cozify.energy.learning import SHOWN

    mock_meter()
    entry = await _setup(hass, {SHOWN: False}, tmp_path)
    reg = er.async_get(hass)
    show = reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_nilm_show_in_dashboard", config_entry=entry)
    assert meters(hass) == []
    hidden = hidden_meters(hass)
    assert [h["entry_id"] for h in hidden] == [entry.entry_id]
    assert hidden[0]["entities"]["nilm_show_in_dashboard"] == show.entity_id


def test_the_strategy_follows_the_ui_standard():
    from pathlib import Path

    from custom_components.cozify.energy import dashboard

    js = (Path(dashboard.__file__).parent.parent / "frontend" / dashboard.JS_FILE).read_text(encoding="utf-8")
    # the language is Home Assistant's: no option of our own, a stored one is ignored
    assert "opt_language" not in js and "config.language" not in js and 'name: "language"' not in js
    assert "hass.locale.language" in js
    # tabs: the paths are English, Settings is last, icons only from six tabs
    assert "if (views.length < 6) return;" in js
    for path in ("appliances", "learning", "settings"):
        assert f'path: "{path}"' in js
    assert js.index("views.push(settingsView(m, e, l, lux));") > js.index("views.push(learningView(m, e, l, lux))")


def test_the_list_of_meters_not_shown_is_not_called_hidden():
    """A meter is listed there when its learning is off too, although it is shown: the heading must fit both."""
    import re
    from pathlib import Path

    from custom_components.cozify.energy import dashboard

    js = (Path(dashboard.__file__).parent.parent / "frontend" / dashboard.JS_FILE).read_text(encoding="utf-8")
    labels = re.findall(r'set_hidden: "([^"]+)"', js)
    assert len(labels) == 3                                        # en, sv, fi
    assert not any(w in label.lower() for label in labels for w in ("hidden", "dold", "piilo"))
