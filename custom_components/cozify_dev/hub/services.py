"""The Cozify HUB's actions: scenes, rules, custom rule deployment, rule proposals, the workload advisor and
raw commands. Registered once for the integration (``async_setup``); each one picks the loaded hub entry."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from . import advisor
from .api import CozifyHubApiError, CozifyHubAuthError, CozifyHubReadOnlyError
from .const import (
    DOMAIN,
    KIND,
    KIND_HUB,
    SERVICE_CREATE_RULE_FROM_PROPOSAL,
    SERVICE_DELETE_RULE,
    SERVICE_DEPLOY_CUSTOM_RULE,
    SERVICE_GET_RULE_LOG,
    SERVICE_GET_RULE_PROPOSALS,
    SERVICE_RUN_SCENE,
    SERVICE_SEND_COMMAND,
    SERVICE_SET_RULE_STATE,
    SERVICE_SUGGEST_WORKLOAD_SPLIT,
)
from .coordinator import CozifyHubCoordinator
from .rules import RuleError, deploy_custom_rule

_LOGGER = logging.getLogger(__name__)

ENTRY = {vol.Optional("config_entry_id"): cv.string}
ON_OFF = vol.In(["on", "off"])
NOTIFICATION_ID = f"{DOMAIN}_hub_advisor"


def _fail(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key,
                                  translation_placeholders=placeholders or None)


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> CozifyHubCoordinator:
    """The loaded hub entry the action is for: the one named, or the only one."""
    entries: list[ConfigEntry] = [
        entry for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.data.get(KIND) == KIND_HUB and isinstance(getattr(entry, "runtime_data", None), CozifyHubCoordinator)
    ]
    wanted = call.data.get("config_entry_id")
    if wanted:
        entries = [entry for entry in entries if entry.entry_id == wanted]
    if not entries:
        raise _fail("no_loaded_hub")
    if len(entries) > 1:
        raise _fail("several_hubs")
    return entries[0].runtime_data


def _find(items: dict[str, Any], ref: str, name_of: Callable[[Any], str | None]) -> str:
    """An id, or a name (any case) that only one item has, as an id."""
    if ref in items:
        return ref
    matches = [key for key, item in items.items() if (name_of(item) or "").lower() == ref.lower()]
    if not matches:
        raise _fail("not_found", ref=ref)
    if len(matches) > 1:
        raise _fail("ambiguous", ref=ref)
    return matches[0]


def _rule_name(rule: dict[str, Any]) -> str | None:
    return (rule.get("config") or {}).get("name")


def hub_device_id_of(hub_id: str | None, unique_id: str | None) -> str | None:
    """The hub's id of the device an entity belongs to (unique ids are ``hub_<device id>_<key>``)."""
    if not unique_id or not unique_id.startswith("hub_") or hub_id and unique_id.startswith(f"hub_{hub_id}_"):
        return None
    rest = unique_id[len("hub_"):]
    candidate = rest[:36]
    return candidate if len(candidate) == 36 and candidate.count("-") == 4 else None


async def _hub(call: Awaitable[Any]) -> Any:
    """Await a call to the hub; what it refuses is an error the user sees, in their language."""
    try:
        return await call
    except RuleError as err:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key=err.translation_key) from err
    except CozifyHubReadOnlyError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="hub_read_only") from err
    except CozifyHubAuthError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="hub_key_refused",
                                 translation_placeholders={"error": str(err)}) from err
    except CozifyHubApiError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="hub_error",
                                 translation_placeholders={"error": str(err)}) from err


def _read_file(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _automation_configs(hass: HomeAssistant) -> list[tuple[str, dict[str, Any]]]:
    """(entity id, configuration) of the automations that are loaded."""
    from homeassistant.components.automation import DATA_COMPONENT

    component = hass.data.get(DATA_COMPONENT)
    if component is None:
        return []
    return [(entity.entity_id, raw) for entity in component.entities
            if isinstance(raw := getattr(entity, "raw_config", None), dict)]


async def async_run_advisor(hass: HomeAssistant, coordinator: CozifyHubCoordinator) -> list[advisor.Recommendation]:
    """Classify the loaded automations: what could run in the hub, what needs Home Assistant."""
    entry_id = coordinator.config_entry.entry_id
    entity_ids: set[str] = set()
    classes: dict[str, str] = {}
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry_id):
        entity_ids.add(entity.entity_id)
        if device_class := entity.device_class or entity.original_device_class:
            classes[entity.entity_id] = str(device_class)
    device_ids = {device.id for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry_id)}
    templates: list[dict[str, Any]] = []
    try:
        raw = await coordinator.api.rule_templates()
    except CozifyHubApiError as err:
        _LOGGER.debug("The hub's rule templates could not be read: %s", err)
    else:
        templates = raw if isinstance(raw, list) else [
            {"type": key, **(value if isinstance(value, dict) else {})} for key, value in (raw or {}).items()]
    connection = "local" if coordinator.api.is_local else "cloud"
    return [advisor.analyze_automation(ent_id, config, hub_entities=entity_ids, hub_device_ids=device_ids,
                                       entity_classes=classes, rule_templates=templates, connection=connection)
            for ent_id, config in _automation_configs(hass)]


def async_register_services(hass: HomeAssistant) -> None:
    """Register the hub's actions (once; they find the hub entry themselves)."""

    async def run_scene(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        scene_id = _find(coordinator.scenes, call.data["scene"], lambda scene: scene.get("name"))
        await _hub(coordinator.api.scene_command(scene_id, call.data["state"] == "on"))
        await coordinator.async_request_refresh()
        return None

    async def set_rule_state(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        rule_id = _find(coordinator.rules, call.data["rule"], _rule_name)
        await _hub(coordinator.api.rule_command(rule_id, call.data["state"] == "on"))
        await coordinator.async_request_refresh()
        return None

    async def delete_rule(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        rule_id = _find(coordinator.rules, call.data["rule"], _rule_name)
        if not call.data["confirm"]:
            raise _fail("confirm_required")
        await _hub(coordinator.api.delete_rule(rule_id))
        await coordinator.async_request_refresh()
        return None

    async def deploy(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        source = call.data.get("source")
        if not source:
            path = call.data.get("file")
            if not path:
                raise _fail("no_rule_source")
            if not hass.config.is_allowed_path(path):
                raise _fail("path_not_allowed", path=str(path))
            source = await hass.async_add_executor_job(_read_file, path)
        result = await _hub(deploy_custom_rule(
            coordinator.api, source, preserve_instances=call.data["preserve_instances"],
            turn_on=call.data["turn_on"], new_instance_config=call.data.get("instance")))
        await coordinator.async_request_refresh()
        return result

    async def rule_log(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        return {"log": await _hub(coordinator.api.rule_log(call.data.get("rule_type")))}

    async def proposals(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        registry = er.async_get(hass)
        device_ids: list[str] = list(call.data["device_ids"])
        for entity_id in call.data["entity_ids"]:
            entity = registry.async_get(entity_id)
            device_id = hub_device_id_of(coordinator.hub_id, entity.unique_id if entity else None)
            if device_id and device_id not in device_ids:
                device_ids.append(device_id)
        if not device_ids:
            raise _fail("no_devices_given")
        return {"proposals": await _hub(coordinator.api.rule_proposals(
            device_ids, call.data.get("room"), call.data["max"]))}

    async def create_from_proposal(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        proposal = call.data["proposal"]
        config = dict(proposal.get("config", proposal))
        config["id"] = None
        if call.data.get("name"):
            config["name"] = call.data["name"]
        await _hub(coordinator.api.save_rule(config, proposal.get("onConfig") or None))
        await coordinator.async_request_refresh()
        return None

    async def suggest(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        recommendations = await async_run_advisor(hass, coordinator)
        markdown = advisor.render_markdown(recommendations)
        if call.data["notify"]:
            from homeassistant.components import persistent_notification

            persistent_notification.async_create(hass, markdown, title="Cozify HUB workload suggestions",
                                                 notification_id=NOTIFICATION_ID)
        return {"summary": advisor.summarize(recommendations),
                "automations": [rec.as_dict() for rec in recommendations if rec.verdict != "not_related"],
                "markdown": markdown}

    async def send_command(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        await _hub(coordinator.api.device_command(call.data["commands"]))
        await coordinator.async_request_refresh()
        return None

    def register(name: str, handler: Callable, schema: dict, response: SupportsResponse = SupportsResponse.NONE) -> None:
        hass.services.async_register(DOMAIN, name, handler, schema=vol.Schema({**ENTRY, **schema}),
                                     supports_response=response)

    register(SERVICE_RUN_SCENE, run_scene,
             {vol.Required("scene"): cv.string, vol.Optional("state", default="on"): ON_OFF})
    register(SERVICE_SET_RULE_STATE, set_rule_state, {vol.Required("rule"): cv.string, vol.Required("state"): ON_OFF})
    register(SERVICE_DELETE_RULE, delete_rule, {vol.Required("rule"): cv.string, vol.Required("confirm"): cv.boolean})
    register(SERVICE_DEPLOY_CUSTOM_RULE, deploy,
             {vol.Exclusive("source", "src"): cv.string, vol.Exclusive("file", "src"): cv.string,
              vol.Optional("preserve_instances", default=True): cv.boolean,
              vol.Optional("turn_on", default=True): cv.boolean, vol.Optional("instance"): dict},
             SupportsResponse.OPTIONAL)
    register(SERVICE_GET_RULE_LOG, rule_log, {vol.Optional("rule_type"): cv.string}, SupportsResponse.ONLY)
    register(SERVICE_GET_RULE_PROPOSALS, proposals,
             {vol.Optional("entity_ids", default=[]): cv.entity_ids,
              vol.Optional("device_ids", default=[]): [cv.string], vol.Optional("room"): cv.string,
              vol.Optional("max", default=5): vol.All(int, vol.Range(min=1, max=20))},
             SupportsResponse.ONLY)
    register(SERVICE_CREATE_RULE_FROM_PROPOSAL, create_from_proposal,
             {vol.Required("proposal"): dict, vol.Optional("name"): cv.string})
    register(SERVICE_SUGGEST_WORKLOAD_SPLIT, suggest, {vol.Optional("notify", default=False): cv.boolean},
             SupportsResponse.ONLY)
    register(SERVICE_SEND_COMMAND, send_command, {vol.Required("commands"): [dict]})
