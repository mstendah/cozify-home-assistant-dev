"""The ready-made Cozify HAN dashboard: the strategy and the websocket entity lookup."""
from pathlib import Path

from custom_components.cozify.han.const import DOMAIN

from .conftest import setup_han


async def test_websocket_lists_the_entities_by_role(hass, mock_han, tmp_path, hass_ws_client):
    mock_han()
    entry = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/han_dashboard"})
    msg = await client.receive_json()
    assert msg["success"]
    meter, = msg["result"]["meters"]
    assert meter["entry_id"] == entry.entry_id and meter["sse"] is False and meter["loaded"] is True
    ents = meter["entities"]
    assert hass.states.get(ents["pi_0"]) is not None            # power import total
    assert "data_source" not in ents                               # only with the live stream
    assert not [key for key in ents if key.startswith(("nilm_", "appliance_"))]   # the learning has its own


def test_the_strategy_leaves_the_appliances_to_the_learning_dashboard():
    js = (Path(__file__).parents[2] / "custom_components" / "cozify" / "frontend"
          / "cozify-han-strategy.js").read_text(encoding="utf-8")
    assert 'const DOMAIN = "cozify";' in js and "/han_dashboard" in js
    assert "nilm_" not in js and "appliancesView" not in js


def test_strategy_file_is_shipped():
    from pathlib import Path

    from custom_components.cozify.han import dashboard

    js = Path(dashboard.__file__).parent.parent / "frontend" / dashboard.JS_FILE
    text = js.read_text()
    assert 'const TYPE = "cozify-han";' in text
    assert "`ll-strategy-dashboard-${TYPE}`" in text
    assert "window.customStrategies" in text
    for lang in ("sv:", "fi:", "en:"):
        assert lang in text


async def test_strategy_is_served_once_with_the_version(hass):
    from unittest.mock import AsyncMock, MagicMock, patch

    from custom_components.cozify.han import dashboard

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
    assert url.startswith("/cozify/cozify-han-strategy.js?v=")


def test_names_and_errors_are_escaped_in_button_card_html():
    """Errors and values come from the HAN and other integrations; button-card renders HTML."""
    import re
    from pathlib import Path

    js = (Path(__file__).parents[2] / "custom_components" / "cozify" / "frontend"
          / "cozify-han-strategy.js").read_text(encoding="utf-8")
    assert "const escH = ${ESC_JS};" in js
    for needle in ("escH(err)", "escH(at(E.data_source, 'last_error')", "escH(v ?? '–')", "line(GREY, label, escH(v))"):
        assert needle in js, needle
    assert not re.search(r"line\([^;]*, d\.name \+", js)


def _js():
    return (Path(__file__).parents[2] / "custom_components" / "cozify" / "frontend"
            / "cozify-han-strategy.js").read_text(encoding="utf-8")


def test_the_strategy_follows_the_ui_standard():
    js = _js()
    # the language is Home Assistant's: no option of our own, a stored one is ignored
    assert "opt_language" not in js and "config.language" not in js and 'name: "language"' not in js
    assert "hass.locale.language" in js
    # tabs: the paths are English, Settings is last, icons only from six tabs
    assert "if (views.length < 6) return;" in js
    for path in ("overview", "cost", "technology", "diagnostics", "settings"):
        assert f'path: "{path}"' in js
    assert js.index("views.push(settingsView(m, e, l, lux));") > js.index("views.push(techView(m, e, l, lux)")


async def test_the_settings_entities_and_alarms_are_in_the_lookup(hass, mock_han, tmp_path, hass_ws_client):
    mock_han()
    entry = await setup_han(hass, {"dashboard_advanced": True}, tmp_path)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/han_dashboard"})
    meter, = (await client.receive_json())["result"]["meters"]
    assert meter["advanced"] is True and meter["sse"] is True
    ents = meter["entities"]
    for key in ("alarm_fuse", "alarm_effect", "setting_alarm_warn_pct", "setting_alarm_effect_limit_w",
                "setting_dashboard_advanced", "setting_prefer_sse", "setting_update_interval", "setting_price_margin",
                "setting_electricity_tax", "setting_fee_energy_month", "setting_fee_transfer_month"):
        assert key in ents, key                   # hidden in the device view, not disabled: the dashboard finds them
    hass.config_entries.async_update_entry(entry, options={})
    await hass.async_block_till_done()
    await client.send_json({"id": 2, "type": f"{DOMAIN}/han_dashboard"})
    assert (await client.receive_json())["result"]["meters"][0]["advanced"] is False
