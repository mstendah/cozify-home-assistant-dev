"""The Cozify HUB dashboard: the websocket entity lookup and the shipped strategy."""
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cozify import web
from custom_components.cozify.hub import dashboard
from custom_components.cozify.hub.han_link import hub_device
from custom_components.cozify.hub.dashboard import _expires, _role, hubs

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, SCENES, entry_data, jwt
from .test_families import RULE, SCENE, setup
from .test_han_link import HAN_READER, _han_entry
from .test_identity import EXTRA_DEVICES

DOMAIN = "cozify"
JS = Path(dashboard.__file__).parent.parent / "frontend" / dashboard.JS_FILE


def _device(hass, dev_id):
    return hub_device(hass, hass.config_entries.async_entries(DOMAIN)[0].entry_id, dev_id)


async def test_websocket_lists_devices_by_area_with_their_roles(hass, hub_http, hass_ws_client):
    entry = await setup(hass, hub_http, EXTRA_DEVICES, rules={"rule-1": RULE}, scenes={"scene-1": SCENE})
    area = ar.async_get(hass).async_create("Living room")
    dr.async_get(hass).async_update_device(_device(hass, "dev-light").id, area_id=area.id, name_by_user="Reading lamp")

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "cozify/hub_dashboard"})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["problem_report"] is True
    hub, = msg["result"]["hubs"]
    assert hub["entry_id"] == entry.entry_id and hub["loaded"] and hub["read_only"] is False
    assert hub["hub_id"] == HUB_ID and hub["host"] == "192.0.2.75" and hub["invert_covers"] is False
    assert hub["version"] == "1.14.12.20"
    # the hub's own entities, by role
    assert set(hub["hub"]) == {"read_only", "connection"}         # the hub's own entities
    assert hub["hub"]["connection"].startswith("sensor.")
    assert hub["hub"]["read_only"].startswith("switch.")
    assert [r.split(".")[0] for r in hub["rules"]] == ["switch"]
    assert [s.split(".")[0] for s in hub["scenes"]] == ["scene"]

    by_name = {d["name"]: d for d in hub["devices"]}
    lamp = by_name["Reading lamp"]
    assert lamp["area"] == "Living room" and lamp["id"] == "dev-light"
    assert lamp["entities"]["light"].startswith("light.")        # hub_{device id} has no key: the platform names it
    assert "reachable" in lamp["entities"]
    assert by_name["Plug"]["entities"]["switch"].startswith("switch.")
    assert by_name["Plug"]["entities"]["active_power"].startswith("sensor.")
    # the keys of the unique ids are mapped to the names the strategy reads
    air, door, alarm, meter = (by_name[n]["entities"] for n in ("Air quality", "Door", "Alarm", "House meter"))
    assert air["co2"].startswith("sensor.") and "co2_ppm" not in air
    assert door["contact"].startswith("binary_sensor.") and "open" not in door
    assert alarm["siren"].startswith("binary_sensor.") and alarm["smoke"].startswith("binary_sensor.")
    assert meter["energy_today"].startswith("sensor.") and meter["active_power"].startswith("sensor.")
    assert by_name["Floor"]["entities"]["climate"].startswith("climate.")
    assert by_name["Blind"]["entities"]["cover"].startswith("cover.")
    # devices without a room last, rooms in alphabetical order
    areas = [d["area"] for d in hub["devices"]]
    assert areas == sorted(areas, key=lambda a: (a or "~").casefold())


async def test_read_only_mode_sends_the_mirrors_and_the_flag(hass, hub_http, hass_ws_client):
    await setup(hass, hub_http, rules={"rule-1": RULE}, read_only=True)
    hub, = hubs(hass)
    assert hub["read_only"] is True and hub["hub"]["read_only"].startswith("switch.")
    plug = next(d for d in hub["devices"] if d["name"] == "Plug")["entities"]
    assert plug["power"].startswith("binary_sensor.") and "switch" not in plug
    assert next(d for d in hub["devices"] if d["name"] == "Floor")["entities"]["target_temperature"].startswith("sensor.")
    assert [r.split(".")[0] for r in hub["rules"]] == ["binary_sensor"]


async def test_a_hub_that_is_not_loaded_is_listed_without_a_connection(hass, hub_http):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, title="Cozify HUB", state=ConfigEntryState.NOT_LOADED,
                            data=entry_data(hub_token=jwt({"exp": 1893456000}), cloud_token="not a token"),
                            options={"invert_covers": True})
    entry.add_to_hass(hass)
    hub, = hubs(hass)
    assert hub["loaded"] is False and hub["devices"] == [] and hub["version"] is None
    assert hub["invert_covers"] is True
    assert hub["hub_key_expires"] == 1893456000 and hub["cloud_token_expires"] is None  # not a token: no date


def test_expiry_and_roles():
    assert _expires(None) is None and _expires(jwt({"exp": 100.9})) == 100
    assert _role("", "light") == "light" and _role("", "cover") == "cover"
    assert _role("co2_ppm", "sensor") == "co2" and _role("open", "binary_sensor") == "contact"
    assert _role("power", "sensor") == "active_power" and _role("power", "binary_sensor") == "power"
    assert _role("phase_power_1", "sensor") == "phase_power_1"


async def test_other_kinds_are_not_listed_and_a_han_behind_the_hub_is_skipped(hass, hub_http, hass_ws_client,
                                                                         han_offline):
    _han_entry(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id="appliances", data={"kind": "energy"})
    other.add_to_hass(hass)
    entry = await setup(hass, hub_http, {"dev-han": HAN_READER})
    hub, = hubs(hass)                                    # one hub: the HAN and the learning entries are other kinds
    assert hub["entry_id"] == entry.entry_id
    reg = er.async_get(hass)
    assert reg.async_get_entity_id("sensor", DOMAIN, "hub_dev-han_rssi")          # the hub's status entity ...
    assert "dev-han" not in {d["id"] for d in hub["devices"]}                      # ... sits on the HAN's own device


async def test_disabled_entities_and_orphans_are_left_out(hass, hub_http):
    entry = await setup(hass, hub_http)
    reg = er.async_get(hass)
    humidity = reg.async_get_entity_id("sensor", DOMAIN, "hub_dev-multi_humidity")
    reg.async_update_entity(humidity, disabled_by=er.RegistryEntryDisabler.USER)
    # a registry entry that no device has (or of another integration) is not a hub device's entity
    reg.async_get_or_create("sensor", DOMAIN, "hub_nobody_x", config_entry=entry, suggested_object_id="nobody")
    reg.async_get_or_create("sensor", DOMAIN, "something_else", config_entry=entry, suggested_object_id="else")
    reg.async_get_or_create("sensor", DOMAIN, "hub_dev-multi_a_stranger", config_entry=entry,
                            device_id=_device(hass, "dev-light").id, suggested_object_id="stranger")
    hub, = hubs(hass)
    multi = next(d for d in hub["devices"] if d["id"] == "dev-multi")["entities"]
    assert "humidity" not in multi and "temperature" in multi
    assert all(d["id"] != "nobody" for d in hub["devices"])
    assert "a_stranger" not in next(d for d in hub["devices"] if d["id"] == "dev-light")["entities"]


async def test_the_strategy_is_served_once_with_a_hash_of_the_file(hass):
    hass.config.components.add("frontend")
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await dashboard.async_setup_dashboard(hass)
        await dashboard.async_setup_dashboard(hass)        # a second hub adds nothing
        await web.async_serve(hass, "cozify-han-strategy.js")  # the other dashboards share the one static path
    hass.http.async_register_static_paths.assert_awaited_once()
    urls = [c.args[1] for c in add_js.call_args_list]
    assert re.fullmatch(r"/cozify/cozify-hub-strategy\.js\?v=.+-[0-9a-f]{10}", urls[0]) and len(urls) == 2


def test_the_hash_follows_the_file(tmp_path):
    f = tmp_path / "x.js"
    f.write_text("a")
    first = web._file_hash(f)
    f.write_text("b")
    assert first != web._file_hash(f) and len(first) == 10 and web._file_hash(tmp_path / "missing.js") == "0"


def test_the_strategy_follows_the_ui_standard():
    js = JS.read_text(encoding="utf-8")
    assert 'const TYPE = "cozify-hub";' in js and 'const DOMAIN = "cozify";' in js
    assert 'documentationURL: "https://github.com/cozify/cozify-home-assistant"' in js
    assert "`ll-strategy-dashboard-${TYPE}`" in js and "window.customStrategies" in js
    # the language is Home Assistant's: no option of our own, the browser's language is only the last resort
    assert "opt_language" not in js and "config.language" not in js
    assert "hass.locale.language" in js
    # tabs: the paths are English, icons only from six tabs
    assert "if (views.length < 6) return;" in js
    for path in ("home", "sensors", "rules", "technology", "diagnostics", "settings"):
        assert f'path: "{path}"' in js
    # nothing of the development copy
    assert not re.search(r"Hub \(dev\)|cozify_hub_dev|cozify-hub-dev|beta", js, re.IGNORECASE)
