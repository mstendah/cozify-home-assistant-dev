"""Workload advisor: which automations belong on the hub and which in Home Assistant.

The hub runs rules locally: they keep working when Home Assistant restarts, the network is down or the cloud is
unreachable, and they react without a round trip. Home Assistant is better when the logic needs other
integrations, templates, notifications, presence or AI. The advisor reads the automations, looks at the entities
they use and recommends where each should run. It only reads: nothing is changed on the hub or in Home Assistant.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .const import DOMAIN, SERVICES

# Services that only act on hub-style devices
LOCAL_SERVICE_DOMAINS = {"light", "switch", "scene", "climate", "homeassistant", "input_boolean_off"}
# Services that need Home Assistant (or other integrations)
HA_ONLY_SERVICE_DOMAINS = {
    "notify", "tts", "persistent_notification", "media_player", "camera", "conversation",
    "mqtt", "rest_command", "shell_command", "script", "python_script", "telegram_bot",
    "assist_satellite", "ai_task", "weather",
}
COMPLEX_KEYS = {"choose", "repeat", "wait_template", "wait_for_trigger", "parallel", "sequence", "variables", "if"}
EXTERNAL_TRIGGERS = {"webhook", "mqtt", "zone", "geo_location", "calendar", "conversation", "sun", "tag",
                     "persistent_notification", "device_tracker"}
SAFETY_CLASSES = ("smoke", "moisture", "flood", "leak", "co2", "gas", "water")
_TEMPLATE_ENTITY = re.compile(
    r"""(?:states|is_state|state_attr|is_state_attr|has_value)\(\s*['"]([a-z_]+\.[a-z0-9_]+)['"]"""
)
_STATES_DOT = re.compile(r"states\.([a-z_]+)\.([a-z0-9_]+)")
_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


@dataclass
class Recommendation:
    automation: str
    alias: str
    verdict: str  # move_to_hub | split | keep_in_ha | not_related
    score: int  # 0-100 suitability for running on the hub
    reasons: list[str] = field(default_factory=list)
    hub_entities: list[str] = field(default_factory=list)
    other_entities: list[str] = field(default_factory=list)
    suggested_hub_template: str | None = None
    next_step: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _walk(node: Any, visit) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            visit(key, value)
            _walk(value, visit)
    elif isinstance(node, list):
        for item in node:
            _walk(item, visit)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def extract_references(config: dict[str, Any]) -> dict[str, Any]:
    """Collect entities, device ids, services, templates and complexity markers."""
    entities: set[str] = set()
    devices: set[str] = set()
    services: set[str] = set()
    complex_found: set[str] = set()
    templates = 0
    trigger_platforms: set[str] = set()

    def visit(key: str, value: Any) -> None:
        nonlocal templates
        if key in ("entity_id", "entity"):
            for item in _as_list(value):
                if isinstance(item, str):
                    if _ENTITY_RE.match(item):
                        entities.add(item)
                    for match in _TEMPLATE_ENTITY.finditer(item):
                        entities.add(match.group(1))
        elif key == "device_id":
            for item in _as_list(value):
                if isinstance(item, str):
                    devices.add(item)
        elif key in ("action", "service") and isinstance(value, str) and "." in value and "{{" not in value:
            services.add(value)
        elif key in COMPLEX_KEYS:
            complex_found.add(key)
        if isinstance(value, str) and ("{{" in value or "{%" in value):
            templates += 1
            for match in _TEMPLATE_ENTITY.finditer(value):
                entities.add(match.group(1))
            for match in _STATES_DOT.finditer(value):
                entities.add(f"{match.group(1)}.{match.group(2)}")

    _walk(config, visit)
    for trigger in _as_list(config.get("triggers", config.get("trigger"))):
        if isinstance(trigger, dict):
            platform = trigger.get("trigger") or trigger.get("platform")
            if platform:
                trigger_platforms.add(str(platform))
    return {"entities": entities, "devices": devices, "services": services, "complex": complex_found,
            "templates": templates, "trigger_platforms": trigger_platforms}


def _trigger_entities(config: dict[str, Any]) -> tuple[set[str], set[str]]:
    entities: set[str] = set()
    devices: set[str] = set()
    for trigger in _as_list(config.get("triggers", config.get("trigger"))):
        if isinstance(trigger, dict):
            refs = extract_references(trigger)
            entities |= refs["entities"]
            devices |= refs["devices"]
    return entities, devices


def _service_domains(services: set[str]) -> set[str]:
    """The domains of the services an automation calls. This integration's own are the hub's actions (local)
    except the appliance learning's, which are another integration's business."""
    domains = set()
    for service in services:
        domain, _, name = service.partition(".")
        if domain == DOMAIN and name in SERVICES:
            domain = "homeassistant"  # a hub action: local, like the other services of the hub's devices
        domains.add(domain)
    return domains


def analyze_automation(
    automation_id: str,
    config: dict[str, Any],
    *,
    hub_entities: set[str],
    hub_device_ids: set[str] | None = None,
    entity_classes: dict[str, str] | None = None,
    rule_templates: list[dict[str, Any]] | None = None,
    connection: str = "local",
) -> Recommendation:
    """Classify one automation. A pure function, so it is easy to test."""
    hub_device_ids = hub_device_ids or set()
    entity_classes = entity_classes or {}
    alias = str(config.get("alias") or automation_id)
    refs = extract_references(config)
    all_entities: set[str] = refs["entities"]
    hub_ents = {e for e in all_entities if e in hub_entities}
    other_ents = all_entities - hub_ents
    hub_devs = refs["devices"] & hub_device_ids
    other_devs = refs["devices"] - hub_device_ids
    rec = Recommendation(automation=automation_id, alias=alias, verdict="not_related", score=0,
                         hub_entities=sorted(hub_ents), other_entities=sorted(other_ents | other_devs))
    if not hub_ents and not hub_devs:
        rec.reasons.append("Does not use any Cozify HUB entities.")
        return rec

    t_ents, t_devs = _trigger_entities(config)
    triggers_hub_only = bool(t_ents | t_devs) and all(e in hub_entities for e in t_ents) and t_devs <= hub_device_ids
    service_domains = _service_domains(refs["services"])
    ha_only = sorted(service_domains & HA_ONLY_SERVICE_DOMAINS)
    foreign_services = sorted(service_domains - LOCAL_SERVICE_DOMAINS - HA_ONLY_SERVICE_DOMAINS)
    external_triggers = sorted(refs["trigger_platforms"] & EXTERNAL_TRIGGERS)
    complex_keys = sorted(refs["complex"])
    templates = refs["templates"]

    score = 50
    if triggers_hub_only:
        score += 20
        rec.reasons.append("All triggers come from Cozify HUB devices.")
    if not other_ents and not other_devs:
        score += 20
        rec.reasons.append("Only Cozify HUB entities are used.")
    else:
        score -= 15
        rec.reasons.append(f"Also depends on {len(other_ents | other_devs)} non-Cozify entities/devices.")
    if ha_only:
        score -= 30
        rec.reasons.append("Uses Home Assistant only services: " + ", ".join(ha_only) + ".")
    if foreign_services:
        score -= 15
        rec.reasons.append("Calls services of other integrations: " + ", ".join(foreign_services) + ".")
    if external_triggers:
        score -= 25
        rec.reasons.append("Triggers on Home Assistant context (" + ", ".join(external_triggers) + ").")
    if complex_keys:
        score -= 10 * min(len(complex_keys), 3)
        rec.reasons.append("Uses advanced flow control: " + ", ".join(complex_keys) + ".")
    if templates:
        score -= 10
        rec.reasons.append("Contains Jinja templates (hub rules cannot evaluate them).")
    safety = [e for e in hub_ents if entity_classes.get(e) in SAFETY_CLASSES]
    if safety:
        score += 15
        rec.reasons.append("Safety related (" + ", ".join(sorted({entity_classes[e] for e in safety})) +
                           "): should keep working when Home Assistant is down.")
    if connection == "cloud":
        score += 5
        rec.reasons.append("This hub is reached through the cloud, so a local rule avoids that latency.")
    rec.score = max(0, min(100, score))

    if rec.score >= 75 and not ha_only and not external_triggers:
        rec.verdict = "move_to_hub"
        rec.next_step = ("Recreate it as a hub rule (a native template, or a custom rule with "
                         "cozify_dev.deploy_custom_rule), then disable the Home Assistant automation.")
    elif triggers_hub_only and (ha_only or other_ents or foreign_services) and hub_ents:
        rec.verdict = "split"
        rec.next_step = ("Let a hub rule do the device reaction and keep only the notification or integration part "
                         "in Home Assistant, triggered by the rule's switch or the cozify_dev_hub_event event.")
    elif rec.score >= 55 and not ha_only:
        rec.verdict = "split"
        rec.next_step = "Move the Cozify-only actions to a hub scene (cozify_dev.run_scene) and keep the logic in Home Assistant."
    else:
        rec.verdict = "keep_in_ha"
        rec.next_step = "Keep in Home Assistant."

    if rec.verdict in ("move_to_hub", "split") and rule_templates:  # a native template that fits
        classes = {entity_classes.get(e) for e in hub_ents}
        wants_light = any(e.startswith("light.") for e in hub_ents)
        if "motion" in classes and wants_light:
            for template in rule_templates:
                name = str(template.get("type") or template.get("name") or "")
                if "AUTO_LIGHT" in name.upper():
                    rec.suggested_hub_template = name
                    break
    return rec


def summarize(recs: list[Recommendation]) -> dict[str, Any]:
    out: dict[str, Any] = {"total": len(recs)}
    for verdict in ("move_to_hub", "split", "keep_in_ha", "not_related"):
        out[verdict] = sum(1 for r in recs if r.verdict == verdict)
    return out


def render_markdown(recs: list[Recommendation]) -> str:
    lines = ["# Cozify HUB workload suggestions", ""]
    labels = {"move_to_hub": "Move to the hub", "split": "Split between hub and Home Assistant",
              "keep_in_ha": "Keep in Home Assistant"}
    for verdict, label in labels.items():
        group = [r for r in recs if r.verdict == verdict]
        if not group:
            continue
        lines.append(f"## {label}")
        for rec in sorted(group, key=lambda r: -r.score):
            lines.append(f"- **{rec.alias}** (hub fit {rec.score}/100)")
            for reason in rec.reasons[:4]:
                lines.append(f"  - {reason}")
            if rec.suggested_hub_template:
                lines.append(f"  - Native hub template: `{rec.suggested_hub_template}`")
            if rec.next_step:
                lines.append(f"  - Next: {rec.next_step}")
        lines.append("")
    return "\n".join(lines)
