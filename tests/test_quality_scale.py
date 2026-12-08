"""quality_scale.yaml lists every rule of Home Assistant's quality scale, and every Bronze and Silver rule is met.

hassfest checks this file only for integrations in Home Assistant itself, so this test does it here.
"""
import importlib
import json
import re
from pathlib import Path

import yaml

DOMAIN = "cozify"
ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "custom_components" / DOMAIN / "quality_scale.yaml"

BRONZE = {
    "action-setup", "appropriate-polling", "brands", "common-modules", "config-flow",
    "config-flow-test-coverage", "dependency-transparency", "docs-actions", "docs-conditions",
    "docs-high-level-description", "docs-installation-instructions", "docs-removal-instructions",
    "docs-triggers", "entity-event-setup", "entity-unique-id", "has-entity-name", "runtime-data",
    "test-before-configure", "test-before-setup", "unique-config-entry",
}
SILVER = {
    "action-exceptions", "config-entry-unloading", "docs-configuration-parameters",
    "docs-installation-parameters", "entity-unavailable", "integration-owner", "log-when-unavailable",
    "parallel-updates", "reauthentication-flow", "test-coverage",
}
GOLD = {
    "devices", "diagnostics", "discovery", "discovery-update-info", "docs-data-update", "docs-examples",
    "docs-known-limitations", "docs-supported-devices", "docs-supported-functions", "docs-troubleshooting",
    "docs-use-cases", "dynamic-devices", "entity-category", "entity-device-class",
    "entity-disabled-by-default", "entity-translations", "exception-translations", "icon-translations",
    "reconfiguration-flow", "repair-issues", "stale-devices",
}
PLATINUM = {"async-dependency", "inject-websession", "strict-typing"}


def _status(value):
    return value if isinstance(value, str) else value["status"]


def test_every_rule_is_listed_with_a_known_status():
    rules = yaml.safe_load(FILE.read_text(encoding="utf-8"))["rules"]
    assert set(rules) == BRONZE | SILVER | GOLD | PLATINUM
    for name, value in rules.items():
        assert _status(value) in ("done", "todo", "exempt"), name
        if _status(value) == "exempt":
            assert value.get("comment"), f"{name}: an exemption needs a comment"


def test_bronze_is_met():
    rules = yaml.safe_load(FILE.read_text(encoding="utf-8"))["rules"]
    assert [r for r in BRONZE if _status(rules[r]) == "todo"] == []


def test_silver_is_met():
    rules = yaml.safe_load(FILE.read_text(encoding="utf-8"))["rules"]
    assert [r for r in SILVER if _status(rules[r]) == "todo"] == []


def test_every_platform_sets_parallel_updates():
    """parallel-updates: 0 where entities only show readings, events or what the learning found, 1 where they act.
    Every platform of every kind is one module here that hands the entry to its kind (kinds.py)."""
    from custom_components.cozify.energy import PLATFORMS as ENERGY
    from custom_components.cozify.han import PLATFORMS as HAN
    from custom_components.cozify.hub.const import PLATFORMS as HUB

    assert {"number", "switch"} <= {str(p) for p in HAN}       # the settings of a Cozify HAN act: one at a time
    readers = {"sensor", "binary_sensor", "event"}
    platforms = {str(p) for p in (*HAN, *HUB, *ENERGY)}
    assert readers <= platforms
    for platform in sorted(platforms):
        module = importlib.import_module(f"custom_components.{DOMAIN}.{platform}")
        assert getattr(module, "PARALLEL_UPDATES", None) == (0 if platform in readers else 1), platform
        assert callable(getattr(module, "async_setup_entry", None)), platform


def test_the_readme_describes_every_option_and_setup_field():
    """docs-configuration-parameters and docs-installation-parameters: every label of the options flow
    and of setup, as the user sees it in English, is in the README or a product page it links (docs/HAN.md,
    docs/HUB.md, docs/APPLIANCE_LEARNING.md)."""
    readme = "\n".join((ROOT / f).read_text(encoding="utf-8")
                       for f in ("README.md", "docs/HAN.md", "docs/HUB.md", "docs/APPLIANCE_LEARNING.md"))
    en = json.loads((ROOT / "custom_components" / DOMAIN / "translations" / "en.json").read_text(encoding="utf-8"))
    # model_*: one "Brand and model" field per appliance ticked, described together in the README
    labels = {label for flow in ("options", "config") for step in en[flow]["step"].values()
              for key, label in (step.get("data") or {}).items() if not key.startswith("model_")}
    # a label like "Day price (c/kWh)" is listed with its siblings as "Day price" / ... "(c/kWh)"
    missing = [label for label in sorted(labels)
               if label not in readme and re.sub(r" \(.*\)$", "", label) not in readme]
    assert missing == []
