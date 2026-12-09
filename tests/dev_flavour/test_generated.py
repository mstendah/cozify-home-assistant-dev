"""The dev flavour is what tools/make_dev.py makes of the base, and nothing in it meets the names of the
production integrations (cozify_han, cozify_hub, a future cozify) or the dev integrations (cozify_han_dev,
cozify_hub_dev) on the same Home Assistant."""
import importlib.util
import json
import re
from pathlib import Path

from awesomeversion import AwesomeVersion

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "custom_components" / "cozify_dev"
BASE = ROOT / "custom_components" / "cozify"


def _make_dev():
    spec = importlib.util.spec_from_file_location("make_dev", ROOT / "tools" / "make_dev.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _code() -> dict[str, str]:
    return {p.relative_to(DEV).as_posix(): p.read_text(encoding="utf-8") for p in DEV.rglob("*")
            if p.suffix in {".py", ".js", ".yaml", ".json"} and "__pycache__" not in p.parts
            and p.name != "api_spec.json"}


def test_the_committed_folder_is_what_the_script_makes(capsys):
    _make_dev().main(["--check"])
    assert "up to date" in capsys.readouterr().out


def test_the_manifest():
    manifest = json.loads((DEV / "manifest.json").read_text())
    base = json.loads((BASE / "manifest.json").read_text())
    assert (manifest["domain"], manifest["name"]) == ("cozify_dev", "Cozify (dev)")
    assert "dhcp" not in manifest and "zeroconf" not in manifest     # never takes what the others discover
    version = AwesomeVersion(manifest["version"])
    assert version.valid and version.strategy.name == "SEMVER"
    assert manifest["version"] == f"{base['version']}.dev1"
    assert version < AwesomeVersion(base["version"].split("-")[0])  # never above the next release


def test_no_production_or_dev_domain_is_used():
    from custom_components.cozify_dev import const

    assert (const.DOMAIN, const.OLD_HAN_DOMAIN, const.OLD_HUB_DOMAIN) == ("cozify_dev", "cozify_han_dev", "cozify_hub_dev")
    # a string that is one of the other domains, the event names or the static path
    other = re.compile(r"""["'](cozify|cozify_han|cozify_hub|cozify_alarm|cozify_hub_event|/cozify)["']""")
    allowed = {
        # appliance learning never takes the other Cozify integrations' sensors for loads; a manufacturer name
        "energy/nilm_runtime.py": {'"cozify_han"', '"cozify"'},
        "hub/config_flow.py": {'"cozify"'},         # a hub's host name on the network (cozify*)
        "problem_report.py": {'"cozify"'},          # names too generic to mask in a report
    }
    found = {(rel, m.group(0)) for rel, text in _code().items() for m in other.finditer(text)
             if m.group(0) not in allowed.get(rel, set())}
    assert found == set()
    # the websocket commands, the static path, the files in .storage, the events
    texts = _code()
    assert not re.search(r"(?<![\w/.-])cozify/(han|hub|energy)_dashboard", "".join(texts.values()))
    from custom_components.cozify_dev import web
    from custom_components.cozify_dev.energy import dashboard as energy_dashboard
    from custom_components.cozify_dev.han import alarms, dashboard as han_dashboard
    from custom_components.cozify_dev.hub import const as hub_const, dashboard as hub_dashboard

    assert web.URL_BASE == "/cozify_dev"
    assert {han_dashboard.WS_TYPE, hub_dashboard.WS_TYPE, energy_dashboard.WS_TYPE} == {
        "cozify_dev/han_dashboard", "cozify_dev/hub_dashboard", "cozify_dev/energy_dashboard"}
    assert (alarms.EVENT, hub_const.EVENT_HUB) == ("cozify_dev_alarm", "cozify_dev_hub_event")
    assert hub_const.SIGNAL_ALERT.startswith("cozify_dev_")
    assert "integration: cozify}" not in texts["services.yaml"]


def test_the_dashboards_define_only_their_own_types():
    types = {}
    for path in (DEV / "frontend").glob("*-strategy.js"):
        text = path.read_text(encoding="utf-8")
        assert 'const DOMAIN = "cozify_dev";' in text, path.name
        types[path.name] = re.search(r'const TYPE = "([^"]+)";', text).group(1)
        # every element it defines is named from TYPE
        for define in re.findall(r"customElements\.define\(`([^`]+)`", text):
            assert "${TYPE}" in define, define
        assert not re.search(r"""["'`]cozify-(han|hub|energy)(-dev)?["'`]""", text), path.name
        assert "__cozifyDev" in text or "__cozify" not in text
    assert types == {"cozify-han-strategy.js": "cozify-dev-han", "cozify-hub-strategy.js": "cozify-dev-hub",
                     "cozify-energy-strategy.js": "cozify-dev-energy"}


def test_storage_and_databases_have_the_dev_names(hass):
    from custom_components.cozify_dev.energy import nilm_runtime, takeover

    assert nilm_runtime.db_path(hass, "X").endswith(".storage/cozify_dev_appliances_X.db")
    assert takeover.han_db(hass, "OLD").endswith(".storage/cozify_han_dev_appliances_OLD.db")    # the dev HAN's
    assert nilm_runtime.MODEL_FILE.startswith("cozify_dev_")


def test_the_user_sees_the_dev_names():
    strings = json.loads((DEV / "strings.json").read_text())
    assert strings["config"]["step"]["user"]["title"] == "Cozify (dev)"
    assert "Cozify HAN (dev)" in strings["config"]["step"]["move"]["title"]
    for language in ("fi", "sv"):
        translated = json.loads((DEV / "translations" / f"{language}.json").read_text())
        assert translated["config"]["step"]["move"]["title"].endswith("(dev)")
    quality = (DEV / "quality_scale.yaml").read_text()
    assert re.search(r"  discovery:\n    status: exempt", quality)
