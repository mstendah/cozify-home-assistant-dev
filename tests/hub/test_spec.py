"""The generated API specification, and the guards that keep the integration in step with the API docs."""
import re
from pathlib import Path

import pytest

from custom_components.cozify.hub import spec
from custom_components.cozify.hub.entity_defs import CURATED_ATTRS

HUB = Path(spec.__file__).parent


def test_shipped_spec_is_populated():
    s = spec.load_spec()
    assert s["docs_revision"] and len(s["capabilities"]) > 50 and len(s["endpoints"]) > 50 and s["feature_codes"]
    assert s["command_types"]
    assert spec.docs_revision() == s["docs_revision"]
    assert "2" in s["feature_codes"]  # CUSTOM_RULES


def test_lookups():
    assert spec.is_known_capability("TEMPERATURE") and not spec.is_known_capability("NOT_A_CAPABILITY")
    assert spec.capability_attributes("TEMPERATURE")[0]["path"] == "state.temperature"
    assert spec.capability_attributes("NOT_A_CAPABILITY") == []
    assert spec.feature_name(2) == spec.feature_name("2") == "CUSTOM_RULES"
    assert spec.feature_name(99999) is None
    assert spec.state_key("state.isOn") == "isOn"
    assert spec.state_key("mode_capabilities") is None


def test_a_missing_spec_file_gives_an_empty_skeleton(monkeypatch, tmp_path):
    spec.load_spec.cache_clear()
    with monkeypatch.context() as patched:
        patched.setattr(spec, "SPEC_FILE", tmp_path / "missing.json")
        assert spec.load_spec() == {"docs_revision": None, "capabilities": {}, "endpoints": [], "feature_codes": {}}
        assert spec.docs_revision() is None and spec.capability_attributes("TEMPERATURE") == []
        spec.load_spec.cache_clear()
    assert spec.load_spec()["capabilities"]  # the real file again


def test_curated_mappings_still_exist_in_the_docs():
    """If the docs rename or drop an attribute a definition reads, fail loudly so a person looks."""
    missing = []
    for cap, attrs in CURATED_ATTRS.items():
        if not spec.is_known_capability(cap):
            missing.append(f"capability {cap}")
            continue
        documented = {spec.state_key(a["path"]) for a in spec.capability_attributes(cap)}
        missing += [f"{cap}.{attr}" for attr in attrs if attr not in documented]
    assert not missing, missing


def test_client_only_uses_documented_endpoints():
    """Every endpoint the typed client calls exists in the docs (the client's paths have no leading slash)."""
    src = (HUB / "api.py").read_text()
    used = {(method, "/" + path) for method, path in re.findall(r'_request\(\s*"(GET|PUT|POST|DELETE)",\s*"([A-Za-z/]+)"', src)}
    documented = {(e["method"], e["path"]) for e in spec.load_spec()["endpoints"]}
    assert used >= {("GET", "/devices"), ("PUT", "/devices/command"), ("PUT", "/scenes/command")}
    assert not used - documented, f"undocumented endpoints used: {used - documented}"


@pytest.mark.parametrize("module", sorted(p.name for p in HUB.glob("*.py")))
def test_commands_we_send_are_documented(module):
    sent = set(re.findall(r'"(CMD_[A-Z_]+)"', (HUB / module).read_text()))
    assert not sent - set(spec.load_spec()["command_types"]), f"{module}: commands not in the docs"
