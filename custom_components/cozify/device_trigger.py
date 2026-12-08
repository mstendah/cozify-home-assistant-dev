"""Device triggers on the Cozify HUB's own device: a scene of the hub switched on or off, a rule enabled or
disabled, in the automation editor ("when the Cozify app switches on the scene Evening").

They listen to the hub's bus event (``cozify_hub_event``), so they work in read-only mode too. A trigger keeps
the scene's or rule's id, so renaming it in the hub does not break it. Only the hub's device has triggers:
the devices of a Cozify HAN or of the appliance learning have none, and offer nothing here.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import event as event_trigger
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, KIND, KIND_HUB
from .hub.const import CONF_HUB_ID, EVENT_HUB
from .hub.coordinator import CozifyHubCoordinator
from .hub.han_link import hub_identifier

CONF_SUBTYPE = "subtype"
CONF_OBJECT_ID = "object_id"

SCENE_TRIGGERS = ("scene_activated", "scene_deactivated")
RULE_TRIGGERS = ("rule_enabled", "rule_disabled")
TRIGGER_TYPES = (*SCENE_TRIGGERS, *RULE_TRIGGERS)

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES),
        vol.Required(CONF_SUBTYPE): str,
        vol.Required(CONF_OBJECT_ID): str,
    }
)


def _hub_entry(hass: HomeAssistant, device_id: str) -> tuple[ConfigEntry, str] | None:
    """The entry and the hub id of the hub whose own device this is; None for any other device (the devices
    behind the hub, a Cozify HAN, the appliance learning)."""
    device = dr.async_get(hass).async_get(device_id)
    for entry_id in device.config_entries if device else ():
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry.data.get(KIND) != KIND_HUB:
            continue
        hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id
        if hub_id and (DOMAIN, hub_identifier(hub_id)) in device.identifiers:
            return entry, hub_id
    return None


def _labels(names: dict[str, str]) -> list[tuple[str, str]]:
    """(id, label) by name; objects with the same name get a short id behind it, to tell them apart."""
    counts: dict[str, int] = {}
    for name in names.values():
        counts[name] = counts.get(name, 0) + 1
    labels = [(key, f"{name} ({key[:4]})" if counts[name] > 1 else name) for key, name in names.items()]
    return sorted(labels, key=lambda pair: pair[1].lower())


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, Any]]:
    """The scenes and rules of the hub, for the hub's device."""
    found = _hub_entry(hass, device_id)
    coordinator = getattr(found[0], "runtime_data", None) if found else None
    if not isinstance(coordinator, CozifyHubCoordinator):
        return []
    base = {CONF_PLATFORM: "device", CONF_DOMAIN: DOMAIN, CONF_DEVICE_ID: device_id}
    scenes = {key: scene.get("name") or key for key, scene in coordinator.scenes.items()}
    rules = {key: (rule.get("config") or {}).get("name") or key for key, rule in coordinator.rules.items()}
    triggers: list[dict[str, Any]] = []
    for types, names in ((SCENE_TRIGGERS, scenes), (RULE_TRIGGERS, rules)):
        for object_id, label in _labels(names):
            triggers += [{**base, CONF_TYPE: kind, CONF_SUBTYPE: label, CONF_OBJECT_ID: object_id} for kind in types]
    return triggers


async def async_attach_trigger(hass: HomeAssistant, config: ConfigType, action: TriggerActionType,
                               trigger_info: TriggerInfo) -> CALLBACK_TYPE:
    found = _hub_entry(hass, config[CONF_DEVICE_ID])
    if found is None:
        raise vol.Invalid("not the device of a Cozify HUB")
    event_config = event_trigger.TRIGGER_SCHEMA({
        event_trigger.CONF_PLATFORM: "event",
        event_trigger.CONF_EVENT_TYPE: EVENT_HUB,
        event_trigger.CONF_EVENT_DATA: {"hub_id": found[1], "type": config[CONF_TYPE],
                                        "object_id": config[CONF_OBJECT_ID]},
    })
    return await event_trigger.async_attach_trigger(hass, event_config, action, trigger_info, platform_type="device")
