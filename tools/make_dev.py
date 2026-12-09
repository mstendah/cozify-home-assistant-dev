#!/usr/bin/env python3
"""Build the dev flavour of the integration, custom_components/cozify_dev, from custom_components/cozify.

The dev flavour is the same integration under another domain (cozify_dev, "Cozify (dev)"), so that it runs on
one Home Assistant beside the production Cozify HAN and Cozify HUB integrations (cozify_han, cozify_hub) and the
owner's dev integrations (cozify_han_dev, cozify_hub_dev), and its "Move from" step takes over the DEV
integrations' entries instead of the production ones. It exists only on the fork's branch dev-build and is
never part of a pull request to Cozify: the code Cozify gets stays free of it.

    python tools/make_dev.py            write custom_components/cozify_dev (replaced as a whole)
    python tools/make_dev.py --check    fail when the committed custom_components/cozify_dev is not what
                                        the base would give (run after changing the base)
    python tools/make_dev.py --suite    also write build/dev-suite: the base tests, rewritten for cozify_dev,
                                        and the dashboard template runners; run them with
                                        cd build/dev-suite && python -m pytest -q -p no:cacheprovider tests
                                        and node tests/js/run-*-templates.mjs
    python tools/make_dev.py --zip      also write build/cozify_dev.zip (the folder's content, for a manual install)

What changes (every replacement must match, or the script stops: a changed base is noticed, not skipped):
  * domain cozify -> cozify_dev, name "Cozify (dev)", version <base>.dev1 (below the next release)
  * the integrations moved from: cozify_han_dev and cozify_hub_dev; their unique id, device identifier and
    entry data mappings are in dev_takeover.py (tools/dev_flavour/), wired into takeover.py
  * no DHCP or zeroconf matchers: the dev flavour never picks up a device the other integrations discover
  * everything derived from the domain follows it: websocket commands (cozify_dev/han_dashboard ...), the
    static path /cozify_dev, storage and database files (.storage/cozify_dev_*), repair issues, the actions
  * the dashboard strategies are custom:cozify-dev-han, custom:cozify-dev-hub, custom:cozify-dev-energy
    (cozify-han-dev and cozify-hub-dev are the dev integrations' own types)
  * bus events cozify_dev_alarm and cozify_dev_hub_event, the signal cozify_dev_hub_alert_*
  * new entities never take an entity id another integration has: device names end in "(dev)" and the
    entity ids the integration chooses start with cozify_dev_ (dev.py); moved entities keep theirs
"""
from __future__ import annotations

import argparse
import filecmp
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "custom_components" / "cozify"
DEV = ROOT / "custom_components" / "cozify_dev"
TEMPLATES = ROOT / "tools" / "dev_flavour"
BUILD = ROOT / "build"
DOMAIN = "cozify_dev"
NAME = "Cozify (dev)"
DEV_HAN, DEV_HUB = "cozify_han_dev", "cozify_hub_dev"
REPO = "https://github.com/mstendah/cozify-home-assistant-dev"
TEXT = {".py", ".js", ".json", ".yaml", ".yml", ".md", ".txt"}
SKIP = {"__pycache__"}

# Everywhere in the package (Python, JavaScript, docs): the dashboard strategy types. A name followed by "-"
# or a word character is something else (cozify-han-strategy.js, the HAN's host name cozify-han-*).
STRATEGY = (re.compile(r"(?<![\w-])cozify-(han|hub|energy)(?![\w-])"), r"cozify-dev-\1")

# ... and the websocket commands where comments name them (the code makes them from DOMAIN)
WEBSOCKET = (re.compile(r"(?<![\w/.-])cozify/(han|hub|energy)_dashboard"), rf"{DOMAIN}/\1_dashboard")

# file -> [(old, new, count)]: exact replacements; count is how often old must occur
PATCHES: dict[str, list[tuple[str, str, int]]] = {
    "const.py": [
        ('DOMAIN = "cozify"\n', f'DOMAIN = "{DOMAIN}"\n', 1),
        ('NAME = "Cozify"\n', f'NAME = "{NAME}"\n', 1),
        ('OLD_HAN_DOMAIN = "cozify_han"\n', f'OLD_HAN_DOMAIN = "{DEV_HAN}"\n', 1),
        ('OLD_HUB_DOMAIN = "cozify_hub"\n', f'OLD_HUB_DOMAIN = "{DEV_HUB}"\n', 1),
    ],
    "config_flow.py": [
        ('OLD_NAMES = {"cozify_han": "Cozify HAN", "cozify_hub": "Cozify HUB"}',
         f'OLD_NAMES = {{"{DEV_HAN}": "Cozify HAN (dev)", "{DEV_HUB}": "Cozify Hub (dev)"}}', 1),
    ],
    "web.py": [("frontend/ folder at /cozify.", f"frontend/ folder at /{DOMAIN}.", 1)],
    "han/alarms.py": [('EVENT = "cozify_alarm"', f'EVENT = "{DOMAIN}_alarm"', 1)],
    "hub/const.py": [
        ('EVENT_HUB = "cozify_hub_event"', f'EVENT_HUB = "{DOMAIN}_hub_event"', 1),
        ('SIGNAL_ALERT = "cozify_hub_alert_{}_{}"', f'SIGNAL_ALERT = "{DOMAIN}_hub_alert_{{}}_{{}}"', 1),
    ],
    "hub/advisor.py": [
        ("cozify.deploy_custom_rule", f"{DOMAIN}.deploy_custom_rule", 1),
        ("cozify_hub_event", f"{DOMAIN}_hub_event", 1),
        ("cozify.run_scene", f"{DOMAIN}.run_scene", 1),
    ],
    "energy/nilm_runtime.py": [
        ('"group", "cozify_han", "cozify_energy",', f'"group", "cozify_han", "cozify_energy", "{DEV_HAN}", "cozify",', 1),
    ],
    "services.yaml": [("integration: cozify}", f"integration: {DOMAIN}}}", 10)],
    # names and entity ids of new entities (dev.py)
    "han/entity.py": [
        ("from .names import PREFIX as NAME_PREFIX, local as local_name\n",
         "from .names import PREFIX as NAME_PREFIX, local as local_name\nfrom .. import dev as _dev\n", 1),
        ("entity.entity_id = f\"{domain}.{slugify(f'{NAME_PREFIX}{object_id}')}\"",
         "entity.entity_id = _dev.entity_id(f\"{domain}.{slugify(f'{NAME_PREFIX}{object_id}')}\")", 1),
        ('"name": han_title(self._device_info_data),', '"name": _dev.name(han_title(self._device_info_data)),', 1),
    ],
    "energy/learning.py": [
        ("from ..common import entries\n", "from .. import dev as _dev\nfrom ..common import entries\n", 1),
        ("entity.entity_id = f\"{platform}.{slugify(f'{learning.object_prefix} {object_id}')}\"",
         "entity.entity_id = _dev.entity_id(f\"{platform}.{slugify(f'{learning.object_prefix} {object_id}')}\")", 1),
    ],
    "energy/entity.py": [
        ("from ..common import EntityNamesMixin\n", "from .. import dev as _dev\nfrom ..common import EntityNamesMixin\n", 1),
        ('f"energy_{entry.entry_id}")}, name=NAME,', 'f"energy_{entry.entry_id}")}, name=_dev.name(NAME),', 1),
    ],
    "hub/entity.py": [
        ("from ..common import EntityNamesMixin", "from .. import dev as _dev\nfrom ..common import EntityNamesMixin", 1),
        ('"name": self._device.get("name"),', '"name": _dev.name(self._device.get("name")),', 1),
    ],
    "hub/__init__.py": [
        ("name=api.hub_info.get(\"name\") or entry.data.get(CONF_HUB_NAME) or entry.title,",
         "name=_dev.name(api.hub_info.get(\"name\") or entry.data.get(CONF_HUB_NAME) or entry.title),", 1),
        ("from __future__ import annotations\n", "from __future__ import annotations\n\nfrom .. import dev as _dev\n", 1),
    ],
    # moving from the dev integrations (dev_takeover.py)
    "takeover.py": [
        ("    moved = left = 0\n", "    moved = left = 0\n    not_moved: list[er.RegistryEntry] = []\n", 1),
        ("        unique_id = mapper(old, entry, entity.unique_id)\n"
         "        if unique_id is None:\n",
         "        unique_id = mapper(old, entry, entity.unique_id, entity=entity, hass=hass)\n"
         "        if unique_id is None:\n"
         "            not_moved.append(entity)     # dev flavour: no mapping, left alone and reported\n", 1),
        ('    _LOGGER.info("Took over %s entities',
         "    _dev.release_connections(hass, new_devices)\n"
         "    _dev.report_unmapped(hass, old, not_moved)\n"
         '    _LOGGER.info("Took over %s entities', 1),
    ],
}
APPEND = {
    "takeover.py": '''

# --- the dev flavour (tools/make_dev.py): moving from cozify_han_dev and cozify_hub_dev ---------------------
from . import dev_takeover as _dev  # noqa: E402

UNIQUE_IDS.update(_dev.UNIQUE_IDS)
IDENTIFIERS.update(_dev.IDENTIFIERS)
_base_import_entry = import_entry


def import_entry(old: ConfigEntry) -> tuple[dict, dict]:  # noqa: F811
    """The new entry's data and options from an entry of Cozify HAN (dev) or Cozify Hub (dev)."""
    return _dev.import_entry(old, _base_import_entry)
''',
}
QUALITY_EXEMPT = """  {rule}:
    status: exempt
    comment: >-
      The dev flavour (cozify_dev) has no DHCP or zeroconf matchers, so that it never takes a device the
      production and dev integrations on the same Home Assistant discover; hubs and HANs are added by hand or moved.
"""


def _patch(rel: str, text: str) -> str:
    for old, new, count in PATCHES.get(rel, ()):
        found = text.count(old)
        if found != count:
            raise SystemExit(f"{rel}: expected {count} of {old!r}, found {found}: the base changed, update make_dev.py")
        text = text.replace(old, new)
    return text + APPEND.get(rel, "")


def _javascript(rel: str, text: str) -> str:
    text = text.replace("__cozify", "__cozifyDev")
    if not rel.endswith("-strategy.js"):
        if re.search(r"\bcozify\b|cozify_", text):
            raise SystemExit(f"{rel}: names the domain; teach make_dev.py what to do with it")
        return text
    if text.count('const DOMAIN = "cozify";') != 1:
        raise SystemExit(f"{rel}: the DOMAIN constant not found")
    text = text.replace('const DOMAIN = "cozify";', f'const DOMAIN = "{DOMAIN}";')
    text, n = re.subn(r'(strategyType: "dashboard",\s*name: )([^,\n]+),', r'\1\2 + " (dev)",', text)
    if n != 1:
        raise SystemExit(f"{rel}: the strategy's name not found")
    return text


def _manifest(text: str) -> str:
    manifest = json.loads(text)
    manifest.update(domain=DOMAIN, name=NAME, version=f"{manifest['version']}.dev1",
                    documentation=f"{REPO}/tree/dev-build", issue_tracker=f"{REPO}/issues")
    manifest.pop("dhcp", None)
    manifest.pop("zeroconf", None)
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def _translations(text: str, english: bool) -> str:
    strings = json.loads(text)
    step = strings["config"]["step"]
    step["user"]["title"] = NAME
    if english:
        step["user"]["menu_options"]["move"] = "Move from Cozify HAN (dev) or Cozify Hub (dev)"
        step["move"]["title"] = "Move from Cozify HAN (dev) or Cozify Hub (dev)"
        step["move"]["description"] = step["move"]["description"].replace(
            "Cozify HAN or Cozify HUB integration", "Cozify HAN (dev) or Cozify Hub (dev) integration")
        strings["config"]["abort"]["nothing_to_move"] = "There is no Cozify HAN (dev) or Cozify Hub (dev) entry to move."
    else:
        step["user"]["menu_options"]["move"] += " (dev)"
        step["move"]["title"] += " (dev)"
    return json.dumps(strings, indent=2, ensure_ascii=False) + "\n"


def _quality(text: str) -> str:
    for rule in ("discovery", "discovery-update-info"):
        text, n = re.subn(rf"  {re.escape(rule)}:\n    status: done\n    comment: >-\n(?:      .*\n)+",
                          QUALITY_EXEMPT.format(rule=rule), text)
        if n != 1:
            raise SystemExit(f"quality_scale.yaml: rule {rule} not found as done")
    return "# The dev flavour (cozify_dev), written by tools/make_dev.py from custom_components/cozify.\n" + text


def transform(rel: str, text: str) -> str:
    if rel == "manifest.json":
        return _manifest(text)
    if rel == "strings.json" or rel.startswith("translations/"):
        return _translations(text, rel in ("strings.json", "translations/en.json"))
    if rel == "quality_scale.yaml":
        text = _quality(text)
    text = STRATEGY[0].sub(STRATEGY[1], text)
    text = WEBSOCKET[0].sub(WEBSOCKET[1], text)
    if rel.endswith(".js"):
        text = _javascript(rel, text)
    return _patch(rel, text)


def build(target: Path) -> None:
    """Write the dev flavour into target (replaced)."""
    if target.exists():
        shutil.rmtree(target)
    for path in sorted(BASE.rglob("*")):
        if path.is_dir() or SKIP & set(path.parts):
            continue
        rel = path.relative_to(BASE).as_posix()
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix in TEXT:
            out.write_text(transform(rel, path.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            shutil.copy2(path, out)
    unused = [f"{rel}: {old!r}" for rel, patches in PATCHES.items() for old, _new, _n in patches
              if not (BASE / rel).exists()]
    if unused:
        raise SystemExit("patched files missing: " + ", ".join(unused))
    for name in ("dev.py", "dev_takeover.py"):
        shutil.copy2(TEMPLATES / name, target / name)


def _same(a: Path, b: Path) -> list[str]:
    files = lambda d: {p.relative_to(d).as_posix() for p in d.rglob("*")  # noqa: E731
                       if p.is_file() and not SKIP & set(p.relative_to(d).parts)}
    left, right = files(a), files(b)
    diff = sorted(left ^ right)
    diff += [f for f in sorted(left & right) if not filecmp.cmp(a / f, b / f, shallow=False)]
    return diff


# --- the base tests, run on the dev flavour -------------------------------------------------------------

# Tests about the repository itself, the production integrations' unique id schemes (replaced in the dev flavour
# by dev_takeover.py, tested in tests/dev_flavour) and the discovery the dev flavour does not have
SUITE_SKIP = {
    "test_repository.py": "the repository, not the integration",
    "test_takeover.py": "moving from cozify_han and cozify_hub (tests/dev_flavour moves from the dev integrations)",
    "dev_flavour": "already tests the dev flavour",
}
# Single tests of what the dev flavour leaves out on purpose: the manifest's DHCP and zeroconf matchers
SUITE_DESELECT = (
    "tests/han/test_config_flow.py::test_mdns_matchers",
    "tests/han/test_identity.py::test_the_manifest_discovers_the_han_by_vendor_and_model",
    "tests/hub/test_discovery.py::test_the_manifest_matches_hubs_without_losing_the_han",
)
SUITE_RENAMES: list[tuple[str, str]] = [
    (r"custom_components\.cozify\b", "custom_components.cozify_dev"),
    (r"custom_components/cozify/", "custom_components/cozify_dev/"),
    (r"""(?<!includes\()(["'])cozify\1""", rf"\1{DOMAIN}\1"),
    (r"""(["'])cozify_han\1""", rf"\1{DEV_HAN}\1"),
    (r"""(["'])cozify_hub\1""", rf"\1{DEV_HUB}\1"),
    (r"(?<![\w-])cozify/(han|hub|energy)_dashboard", rf"{DOMAIN}/\1_dashboard"),
    (r"integration/cozify\b(?!_)", f"integration/{DOMAIN}"),
    (r"\bcozify_alarm\b", f"{DOMAIN}_alarm"),
    (r"\bcozify_hub_event\b", f"{DOMAIN}_hub_event"),
    (r"\bcozify_hub_alert_", f"{DOMAIN}_hub_alert_"),
    (r"\bcozify_appliances_", f"{DOMAIN}_appliances_"),
    (r"\bcozify_han_appliances", f"{DEV_HAN}_appliances"),
    (r"\bcozify_alarms_", f"{DOMAIN}_alarms_"),
    (r"\bcozify_library\b", f"{DOMAIN}_library"),
    (r"\bcozify_appliance_model\.json", f"{DOMAIN}_appliance_model.json"),
    (r"(?<![\w-])/cozify/", f"/{DOMAIN}/"),
    (r"""(["'])/cozify\1""", rf"\1/{DOMAIN}\1"),
    (r"(?<![\w-])cozify-(han|hub|energy)(?![\w-])", r"cozify-dev-\1"),
    (r"strategy-dashboard-cozify-(han|hub|energy)(?![\w-])", r"strategy-dashboard-cozify-dev-\1"),
    (r"(?<![\w-])cozify-(han|hub|energy)-strategy-editor", r"cozify-dev-\1-strategy-editor"),
    (r"__cozify", "__cozifyDev"),
    (r'registered\.name !== "Cozify Energy"', 'registered.name !== "Cozify Energy (dev)"'),
]
CONFTEST = '''

@pytest.fixture(autouse=True)
def base_names(monkeypatch):
    """The base tests expect the base's names and entity ids: the dev flavour's "(dev)" and cozify_dev_ are off
    (tests/dev_flavour tests them)."""
    from custom_components.cozify_dev import dev
    monkeypatch.setattr(dev, "NAME_SUFFIX", "")
    monkeypatch.setattr(dev, "ID_PREFIX", "")
'''


def suite(target: Path) -> None:
    """The base tests rewritten for cozify_dev in target/tests, beside links to the repository's files."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name in ("custom_components", "README.md", "docs", "blueprints", "hacs.json", "tools", ".github", "AGENTS.md"):
        (target / name).symlink_to(ROOT / name)
    ini = (ROOT / "pytest.ini").read_text(encoding="utf-8")
    deselect = " ".join(f"--deselect {test}" for test in SUITE_DESELECT)
    ini, n = re.subn(r"^addopts = (.*)$", rf"addopts = \1 {deselect}", ini, flags=re.M)
    if n != 1:
        raise SystemExit("pytest.ini: addopts not found")
    (target / "pytest.ini").write_text(ini, encoding="utf-8")
    renames = [(re.compile(a), b) for a, b in SUITE_RENAMES]
    for path in sorted((ROOT / "tests").rglob("*")):
        rel = path.relative_to(ROOT / "tests")
        if path.is_dir() or SKIP & set(rel.parts) or rel.parts[0] in SUITE_SKIP or ".storage" in rel.parts:
            continue
        out = target / "tests" / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix in {".py", ".mjs", ".json"}:
            text = path.read_text(encoding="utf-8")
            for pattern, new in renames:
                text = pattern.sub(new, text)
            if rel.as_posix() == "conftest.py":
                text += CONFTEST
            out.write_text(text, encoding="utf-8")
        else:
            shutil.copy2(path, out)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare the committed folder with a fresh build")
    parser.add_argument("--suite", action="store_true", help="write build/dev-suite (the base tests on cozify_dev)")
    parser.add_argument("--zip", action="store_true", help="write build/cozify_dev.zip")
    args = parser.parse_args(argv)
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / DOMAIN
            build(fresh)
            if diff := _same(fresh, DEV):
                raise SystemExit("custom_components/cozify_dev is out of date (run tools/make_dev.py): "
                                 + ", ".join(diff[:20]))
        print("custom_components/cozify_dev is up to date")
        return
    build(DEV)
    print(f"Wrote {DEV.relative_to(ROOT)} ({json.loads((DEV / 'manifest.json').read_text())['version']})")
    if args.suite:
        suite(BUILD / "dev-suite")
        print("Wrote build/dev-suite: cd build/dev-suite && python -m pytest -q -p no:cacheprovider tests")
    if args.zip:
        BUILD.mkdir(exist_ok=True)
        with zipfile.ZipFile(BUILD / f"{DOMAIN}.zip", "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(DEV.rglob("*")):
                if path.is_file() and not SKIP & set(path.parts):
                    zf.write(path, path.relative_to(DEV).as_posix())
        print(f"Wrote build/{DOMAIN}.zip")


if __name__ == "__main__":
    main(sys.argv[1:])
