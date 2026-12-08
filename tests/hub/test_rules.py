"""Deploying a custom rule: the instances of a type survive installing its new template."""
import pytest

from custom_components.cozify.hub.api import CozifyHubApiError
from custom_components.cozify.hub.rules import (
    FEATURE_CUSTOM_RULES, MAX_SOURCE_BYTES, RuleError, deploy_custom_rule, extract_rule_type, snapshot_instances,
    validate_source,
)

SOURCE = "class Mine(Rule):\n    type = 'MY_RULE'\n"


def rule(rule_id, rule_type="MY_RULE", is_on=True, timers=None, name="Mine"):
    return {"id": rule_id, "is_on": is_on, "timers": timers or [],
            "config": {"id": rule_id, "configType": rule_type, "name": name}}


class FakeHub:
    """Just enough of a hub: installing a template removes the instances of its type, saving makes new ones."""

    def __init__(self, rules, features=None):
        self.features = features
        self._rules = dict(rules)
        self.calls = []
        self._next = 0

    async def rules(self):
        return dict(self._rules)

    async def install_rule_template(self, source):
        self.calls.append(("install", source))
        self._rules = {k: v for k, v in self._rules.items() if v["config"]["configType"] != "MY_RULE"}

    async def save_rule(self, config, on_cfg=None):
        self._next += 1
        new_id = f"new-{self._next}"
        self.calls.append(("save", dict(config), on_cfg))
        self._rules[new_id] = rule(new_id, config["configType"], False, name=config.get("name"))

    async def rule_command(self, rule_id, on):
        self.calls.append(("command", rule_id, on))


def test_the_rule_type_is_read_from_the_source():
    assert extract_rule_type(SOURCE) == "MY_RULE"
    assert extract_rule_type('class A(Rule):\n  type = "Other_1"') == "Other_1"
    assert extract_rule_type("class A(Rule):\n  pass") is None


@pytest.mark.parametrize("source, key", [
    ("x" * (MAX_SOURCE_BYTES + 1), "rule_source_too_large"),
    ("def f(): pass", "rule_source_no_class"),
    ("class A:\n  type = 'X'", "rule_source_no_class"),
    ("class A(Rule):\n  pass", "rule_source_no_type"),
])
def test_a_wrong_source_is_refused_with_a_translation_key(source, key):
    with pytest.raises(RuleError) as err:
        validate_source(source)
    assert err.value.translation_key == key and isinstance(err.value, CozifyHubApiError)


def test_a_valid_source_gives_its_type():
    assert validate_source(SOURCE) == "MY_RULE"
    assert RuleError("x").translation_key == "rule_invalid"


def test_snapshot_keeps_the_config_without_its_id():
    rules = {"a": rule("a", timers=[{"type": "T"}]), "b": rule("b", "OTHER"), "c": {"id": "c"}}
    snaps = snapshot_instances(rules, "MY_RULE")
    assert len(snaps) == 1
    assert snaps[0]["old_id"] == "a" and snaps[0]["config"]["id"] is None and snaps[0]["was_on"] is True
    assert snaps[0]["timers"] == [{"type": "T"}]
    assert rules["a"]["config"]["id"] == "a"  # the original is untouched


async def test_deploy_recreates_instances_in_their_state():
    hub = FakeHub({"a": rule("a", is_on=True, timers=[{"type": "T"}]), "b": rule("b", is_on=False),
                   "o": rule("o", "OTHER")})
    result = await deploy_custom_rule(hub, SOURCE)
    assert result == {"rule_type": "MY_RULE", "instances_before": 2, "instances_recreated": 2,
                      "rule_ids": ["new-1", "new-2"]}
    assert hub.calls[0] == ("install", SOURCE)
    assert [c[:2] for c in hub.calls if c[0] == "command"] == [("command", "new-1"), ("command", "new-2")]
    assert [c[2] for c in hub.calls if c[0] == "command"] == [True, False]
    save = next(c for c in hub.calls if c[0] == "save")
    assert save[2] == {"type": "RULE_ON_CFG", "scenes": [], "timers": [{"type": "T"}]}


async def test_deploy_can_leave_the_instances_and_turn_nothing_on():
    hub = FakeHub({"a": rule("a")})
    result = await deploy_custom_rule(hub, SOURCE, preserve_instances=False)
    assert result["instances_before"] == 0 and result["rule_ids"] == []
    hub = FakeHub({"a": rule("a")})
    await deploy_custom_rule(hub, SOURCE, turn_on=False)
    assert [c[2] for c in hub.calls if c[0] == "command"] == [False]


async def test_deploy_makes_a_new_instance():
    hub = FakeHub({})
    result = await deploy_custom_rule(hub, SOURCE, new_instance_config={"name": "Fresh"})
    assert result["rule_ids"] == ["new-1"] and result["instances_before"] == 0
    save = next(c for c in hub.calls if c[0] == "save")
    assert save[1] == {"type": "CONFIG", "id": None, "configType": "MY_RULE", "name": "Fresh"}
    assert ("command", "new-1", True) in hub.calls
    hub = FakeHub({})
    await deploy_custom_rule(hub, SOURCE, turn_on=False, new_instance_config={})
    assert not [c for c in hub.calls if c[0] == "command"]


async def test_the_hub_needs_the_custom_rules_feature():
    with pytest.raises(RuleError) as err:
        await deploy_custom_rule(FakeHub({}, features={1}), SOURCE)
    assert err.value.translation_key == "rule_no_custom_feature"
    await deploy_custom_rule(FakeHub({}, features={FEATURE_CUSTOM_RULES}), SOURCE)
    await deploy_custom_rule(FakeHub({}, features=None), SOURCE)  # features not known: the hub decides
