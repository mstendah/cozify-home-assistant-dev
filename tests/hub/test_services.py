"""The hub's actions: scenes, rules, custom rules, proposals, the workload advisor and raw commands."""
from unittest.mock import AsyncMock, patch

import pytest
import voluptuous as vol
import yaml
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.hub.api import (CozifyHubApiError, CozifyHubAuthError, CozifyHubReadOnlyError)
from custom_components.cozify.hub.const import SERVICES
from custom_components.cozify.hub.rules import RuleError
from custom_components.cozify.hub.services import _find, hub_device_id_of

from ..common import MockConfigEntry
from .conftest import HUB_ID, HUB_URL, entry_data
from .test_families import RULE, SCENE, ids_of, setup

DOMAIN = "cozify"
OTHER_RULE = {"id": "rule-2", "is_on": False, "config": {"name": "night light", "configType": "NIGHT_LIGHT"}}
SOURCE = "from cozify import Rule\nclass Mine(Rule):\n    type = 'MINE'\n"


@pytest.fixture
async def hub(hass, hub_http):
    """A loaded hub with a scene and a rule, and the rule endpoints the actions use answered."""
    mock = hub_http.mock
    mock.delete(f"{HUB_URL}/rules", json={})
    mock.put(f"{HUB_URL}/rules", json={})
    mock.get(f"{HUB_URL}/rules/log", json={"log": "line"})
    mock.get(f"{HUB_URL}/rules/templates", json=[{"type": "AUTO_LIGHT_RULE"}])
    mock.post(f"{HUB_URL}/rules/proposals", json=[{"config": {"configType": "AUTO_LIGHT_RULE", "name": "Hall"}}])
    entry = await setup(hass, hub_http, rules={"rule-1": RULE}, scenes={"scene-1": SCENE})
    return entry


def run(hass, service, data=None, response=False):
    return hass.services.async_call(DOMAIN, service, data or {}, blocking=True, return_response=response)


def test_the_services_file_and_the_texts_agree(pytestconfig):
    base = pytestconfig.rootpath / "custom_components" / "cozify"
    described = yaml.safe_load((base / "services.yaml").read_text(encoding="utf-8"))
    assert set(SERVICES) <= set(described)
    import json

    for name in ("strings", "translations/en", "translations/sv", "translations/fi"):
        texts = json.loads((base / f"{name}.json").read_text(encoding="utf-8"))["services"]
        for service in SERVICES:
            fields = described[service]["fields"]
            assert set(texts[service]["fields"]) == set(fields), (name, service)
            assert texts[service]["name"] and texts[service]["description"]
            assert all(field["name"] and field["description"] for field in texts[service]["fields"].values())


async def test_the_actions_are_registered_once_for_the_integration(hass, hub):
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)
    assert hass.services.has_service(DOMAIN, "label_cycle")  # the appliance learning's own are still there
    assert hass.services.supports_response(DOMAIN, "get_rule_log") is SupportsResponse.ONLY
    assert hass.services.supports_response(DOMAIN, "deploy_custom_rule") is SupportsResponse.OPTIONAL


async def test_a_scene_is_run_by_name_or_id(hass, hub, hub_http):
    await run(hass, "run_scene", {"scene": "evening"})
    await run(hass, "run_scene", {"scene": "scene-1", "state": "off"})
    assert hub_http.commands("scenes/command") == [[{"id": "scene-1", "type": "CMD_SCENE_ON"}],
                                                   [{"id": "scene-1", "type": "CMD_SCENE_OFF"}]]


async def test_a_rule_is_switched_by_name(hass, hub, hub_http):
    await run(hass, "set_rule_state", {"rule": "Night light", "state": "off"})
    assert hub_http.commands("rules/command") == [[{"id": "rule-1", "type": "RULE_OFF_COMMAND"}]]


async def test_a_name_that_is_not_there_or_not_one_is_refused(hass, hub):
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "run_scene", {"scene": "Nowhere"})
    assert err.value.translation_key == "not_found" and err.value.translation_placeholders == {"ref": "Nowhere"}
    hub.runtime_data.rules["rule-2"] = OTHER_RULE
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "set_rule_state", {"rule": "NIGHT LIGHT", "state": "on"})
    assert err.value.translation_key == "ambiguous"
    assert _find(hub.runtime_data.rules, "rule-2", lambda rule: None) == "rule-2"  # an id is always enough


async def test_a_rule_is_deleted_only_when_confirmed(hass, hub, hub_http):
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "delete_rule", {"rule": "Night light", "confirm": False})
    assert err.value.translation_key == "confirm_required" and not hub_http.calls("delete", "rules")
    await run(hass, "delete_rule", {"rule": "rule-1", "confirm": True})
    assert len(hub_http.calls("delete", "rules")) == 1


async def test_the_rule_log_is_returned(hass, hub):
    assert await run(hass, "get_rule_log", {"rule_type": "NIGHT_LIGHT"}, True) == {"log": {"log": "line"}}
    assert (await run(hass, "get_rule_log", {}, True))["log"] == {"log": "line"}


async def test_proposals_come_for_devices_and_entities(hass, hub, hub_http):
    device = "12345678-1234-1234-1234-123456789abc"
    entity = er.async_get(hass).async_get_or_create("light", DOMAIN, f"hub_{device}_light", config_entry=hub).entity_id
    result = await run(hass, "get_rule_proposals",
                       {"entity_ids": [entity, entity, "light.not_ours"], "device_ids": ["dev-light"], "room": "room-1",
                        "max": 3}, True)
    assert result["proposals"][0]["config"]["name"] == "Hall"
    body = hub_http.mock.mock_calls[-1][2]
    assert body == [{"type": "CMD_GET_PROPOSALS", "deviceIds": ["dev-light", device], "maxNum": 3, "room": "room-1"}]
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "get_rule_proposals", {"entity_ids": ["light.not_ours"]}, True)
    assert err.value.translation_key == "no_devices_given"


async def test_a_rule_is_made_from_a_proposal(hass, hub, hub_http):
    proposal = {"config": {"configType": "AUTO_LIGHT_RULE", "name": "Hall", "id": "x"}, "onConfig": {"type": "ON"}}
    await run(hass, "create_rule_from_proposal", {"proposal": proposal, "name": "Mine"})
    await run(hass, "create_rule_from_proposal", {"proposal": {"configType": "OTHER"}})
    first, second = [call[2] for call in hub_http.mock.mock_calls if call[0] == "PUT" and str(call[1]).endswith("/rules")]
    assert first["rules"] == [{"configType": "AUTO_LIGHT_RULE", "name": "Mine", "id": None}]
    assert first["onConfiguration"] == {"type": "ON"}
    assert second["rules"] == [{"configType": "OTHER", "id": None}]
    assert second["onConfiguration"]["type"] == "RULE_ON_CFG"


async def test_raw_commands_are_sent(hass, hub, hub_http):
    command = [{"type": "CMD_DEVICE_ON", "id": "dev-light"}]
    await run(hass, "send_command", {"commands": command})
    assert hub_http.commands()[-1] == command


async def test_a_custom_rule_is_deployed_from_source_or_a_file(hass, hub, tmp_path):
    result = {"rule_type": "MINE", "instances_before": 0, "instances_recreated": 0, "rule_ids": []}
    with patch("custom_components.cozify.hub.services.deploy_custom_rule", AsyncMock(return_value=result)) as deploy:
        assert await run(hass, "deploy_custom_rule", {"source": SOURCE, "instance": {"name": "x"}}, True) == result
        assert deploy.await_args.args[1] == SOURCE
        assert deploy.await_args.kwargs == {"preserve_instances": True, "turn_on": True,
                                            "new_instance_config": {"name": "x"}}
        path = tmp_path / "mine.py"
        path.write_text(SOURCE, encoding="utf-8")
        with pytest.raises(ServiceValidationError) as err:
            await run(hass, "deploy_custom_rule", {"file": str(path)})
        assert err.value.translation_key == "path_not_allowed"
        hass.config.allowlist_external_dirs = {str(tmp_path)}
        await run(hass, "deploy_custom_rule", {"file": str(path), "turn_on": False, "preserve_instances": False})
        assert deploy.await_args.args[1] == SOURCE and deploy.await_args.kwargs["turn_on"] is False
        with pytest.raises(ServiceValidationError) as err:
            await run(hass, "deploy_custom_rule", {})
        assert err.value.translation_key == "no_rule_source"
    with pytest.raises(vol.Invalid):
        await run(hass, "deploy_custom_rule", {"source": SOURCE, "file": "x"})


async def test_a_wrong_rule_is_a_validation_error_with_its_own_text(hass, hub):
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "deploy_custom_rule", {"source": "print(1)"})
    assert err.value.translation_key == "rule_source_no_class"
    with patch("custom_components.cozify.hub.services.deploy_custom_rule", AsyncMock(side_effect=RuleError("x"))):
        with pytest.raises(ServiceValidationError) as err:
            await run(hass, "deploy_custom_rule", {"source": SOURCE})
    assert err.value.translation_key == "rule_invalid"


@pytest.mark.parametrize("error, key", [
    (CozifyHubReadOnlyError("no"), "hub_read_only"),
    (CozifyHubAuthError("bad key"), "hub_key_refused"),
    (CozifyHubApiError("boom"), "hub_error"),
])
async def test_what_the_hub_refuses_is_an_error_the_user_sees(hass, hub, error, key):
    with patch.object(hub.runtime_data.api, "scene_command", AsyncMock(side_effect=error)):
        with pytest.raises(HomeAssistantError) as err:
            await run(hass, "run_scene", {"scene": "Evening"})
    assert err.value.translation_key == key
    if key != "hub_read_only":
        assert err.value.translation_placeholders == {"error": str(error)}


async def test_read_only_mode_blocks_what_writes_and_allows_proposals(hass, hub_http):
    hub_http.mock.post(f"{HUB_URL}/rules/proposals", json=[{"config": {}}])
    hub_http.mock.get(f"{HUB_URL}/rules/log", json={})
    entry = await setup(hass, hub_http, rules={"rule-1": RULE}, scenes={"scene-1": SCENE}, read_only=True)
    with pytest.raises(HomeAssistantError) as err:
        await run(hass, "run_scene", {"scene": "Evening"})
    assert err.value.translation_key == "hub_read_only"
    with pytest.raises(HomeAssistantError):
        await run(hass, "send_command", {"commands": [{"type": "CMD_DEVICE_ON", "id": "x"}]})
    assert hub_http.commands() == [] and hub_http.commands("scenes/command") == []
    result = await run(hass, "get_rule_proposals", {"device_ids": ["dev-light"]}, True)
    assert result == {"proposals": [{"config": {}}]} and entry.state.name == "LOADED"


async def test_no_hub_or_several_hubs(hass, hub, hub_http):
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "run_scene", {"scene": "Evening", "config_entry_id": "nothing"})
    assert err.value.translation_key == "no_loaded_hub"
    second = MockConfigEntry(domain=DOMAIN, unique_id="other", data=entry_data(hub_id="other"))
    second.add_to_hass(hass)
    second.runtime_data = hub.runtime_data
    with pytest.raises(ServiceValidationError) as err:
        await run(hass, "run_scene", {"scene": "Evening"})
    assert err.value.translation_key == "several_hubs"
    await run(hass, "run_scene", {"scene": "Evening", "config_entry_id": hub.entry_id})


async def test_other_kinds_of_entry_are_never_taken_for_a_hub(hass, hub):
    han = MockConfigEntry(domain=DOMAIN, unique_id="han-1", data={"kind": "han"})
    han.add_to_hass(hass)
    han.runtime_data = object()  # a loaded Cozify HAN
    await run(hass, "run_scene", {"scene": "Evening"})  # still the only hub


def test_the_hub_device_of_an_entity():
    device = "12345678-1234-1234-1234-123456789abc"
    assert hub_device_id_of(HUB_ID, f"hub_{device}_light") == device
    assert hub_device_id_of(HUB_ID, f"hub_{device}") == device
    assert hub_device_id_of(HUB_ID, f"hub_{HUB_ID}_read_only") is None  # the hub's own
    assert hub_device_id_of(HUB_ID, "hub_scene_scene-1") is None
    assert hub_device_id_of(HUB_ID, "han_sensor") is None and hub_device_id_of(HUB_ID, None) is None


async def test_the_workload_advisor_looks_at_the_automations(hass, hub):
    from homeassistant.components import persistent_notification
    from homeassistant.setup import async_setup_component

    light = next(eid for uid, eid in ids_of(hass, hub).items() if uid == "hub_dev-light")
    assert await async_setup_component(hass, "automation", {"automation": [
        {"alias": "Hall light", "trigger": {"platform": "state", "entity_id": light, "to": "on"},
         "action": {"service": "light.turn_on", "target": {"entity_id": light}}},
        {"alias": "Elsewhere", "trigger": {"platform": "state", "entity_id": "light.kitchen"}, "action": []}]})
    await hass.async_block_till_done()
    with patch.object(persistent_notification, "async_create") as notify:
        result = await run(hass, "suggest_workload_split", {"notify": True}, True)
    assert result["summary"]["total"] == 2 and len(result["automations"]) == 1  # the other one is not about the hub
    assert "**Hall light**" in result["markdown"] and notify.call_args.args[1] == result["markdown"]
    assert (await run(hass, "suggest_workload_split", {}, True))["summary"]["total"] == 2


async def test_the_advisor_works_without_automations_or_templates(hass, hub, hub_http):
    hub_http.mock.get(f"{HUB_URL}/rules/templates", json={"AUTO_LIGHT_RULE": {"name": "x"}, "BAD": None})
    assert (await run(hass, "suggest_workload_split", {}, True))["summary"]["total"] == 0  # no automations loaded
    from custom_components.cozify.hub.services import async_run_advisor

    with patch.object(hub.runtime_data.api, "rule_templates", AsyncMock(side_effect=CozifyHubApiError("no"))):
        assert await async_run_advisor(hass, hub.runtime_data) == []


async def test_the_rule_calls_of_the_client(hass, hub, hub_http):
    mock = hub_http.mock
    mock.post(f"{HUB_URL}/rules/template", json={})
    api = hub.runtime_data.api
    assert await api.rule_templates() == [{"type": "AUTO_LIGHT_RULE"}]
    await api.install_rule_template(SOURCE)
    assert any(call[0] == "POST" and str(call[1]).startswith(f"{HUB_URL}/rules/template") for call in mock.mock_calls)
    assert api.is_local is True
