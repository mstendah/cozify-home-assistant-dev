"""Binary sensor platform for Cozify HUB: curated definitions (``entity_defs``) plus a generic fallback for
every documented boolean attribute that no definition covers."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import spec
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform, sync_hub_objects
from .entity_defs import CONTROL_CAPABILITIES, CURATED_ATTRS, BinaryDef, applicable_binary_sensors
from .readonly import RuleBinarySensor, is_read_only, mirror_binary_sensors
from .sensor import humanize

PARALLEL_UPDATES = 0  # read from the coordinator


def generic_binary_defs(coordinator: CozifyHubCoordinator, device_id: str) -> list[BinaryDef]:
    """Binary sensors for the documented, read-only, boolean attributes that no curated definition shows and
    that the device's state has. Disabled by default, diagnostic."""
    caps = coordinator.capabilities(device_id)
    state = (coordinator.devices.get(device_id) or {}).get("state") or {}
    used: set[str] = set()
    for cap in caps:
        used |= CURATED_ATTRS.get(cap, set())
    defs: list[BinaryDef] = []
    for cap in sorted(caps):
        if cap in CONTROL_CAPABILITIES or not spec.is_known_capability(cap):
            continue
        for attr in spec.capability_attributes(cap):
            key = spec.state_key(attr["path"])
            if (key is None or attr.get("writable") or key in used or attr.get("type") != "boolean"
                    or key not in state or key in {"alert", "isOn"}):
                continue
            used.add(key)
            defs.append(BinaryDef(f"x_{key}", humanize(key), (lambda k: lambda reading: reading.get(k))(key),
                                  None, EntityCategory.DIAGNOSTIC, False, cap, key))
    return defs


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                             async_add_entities: AddEntitiesCallback) -> None:
    read_only = is_read_only(entry)

    def build(coordinator: CozifyHubCoordinator, device_id: str) -> list[Any]:
        if device_id in coordinator.han_links:
            return []  # the Cozify HAN integration shows this reader
        device = coordinator.data["devices"][device_id]
        entities: list[Any] = ([CozifyHubBinarySensor(coordinator, device_id, d)
                                for d in applicable_binary_sensors(device)]
                               + [CozifyHubGenericBinarySensor(coordinator, device_id, d)
                                  for d in generic_binary_defs(coordinator, device_id)])
        if read_only:  # what would control something is shown as a binary sensor (readonly.py)
            entities += mirror_binary_sensors(coordinator, device_id)
        return entities

    setup_device_platform(entry, async_add_entities, build)
    if read_only:  # the hub's rules, which are switches in full control
        sync_hub_objects(entry, async_add_entities, hass, lambda c: c.rules, RuleBinarySensor, "binary_sensor",
                         lambda rule_id: f"hub_{entry.runtime_data.hub_id}_rule_state_{rule_id}")


class CozifyHubBinarySensor(CozifyHubEntity, BinarySensorEntity):
    """A curated Cozify HUB binary sensor. Its name is the translation ``entity.binary_sensor.{key}.name``; one
    without a name is named by its device class."""

    _translated = True

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, definition: BinaryDef) -> None:
        super().__init__(coordinator, device_id)
        self._def = definition
        self._attr_unique_id = f"hub_{device_id}_{definition.key}"
        if self._translated and definition.name is not None:  # shown after the device name
            self._attr_translation_key = definition.key
        elif definition.name is not None:
            self._attr_name = definition.name  # the hub's own attribute name
        self._attr_device_class = definition.device_class
        self._attr_entity_category = definition.category
        self._attr_entity_registry_enabled_default = definition.enabled

    @property
    def _reading(self) -> dict[str, Any]:
        """What the definition's value is read from."""
        return self._device

    @property
    def available(self) -> bool:
        # connectivity has to stay available while the device is unreachable: that is its state
        if self._def.key == "reachable":
            return self.coordinator.last_update_success and self._device_id in self.coordinator.data["devices"]
        return super().available

    @property
    def is_on(self) -> bool | None:
        value = self._def.value(self._reading)
        return None if value is None else bool(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """When a device stops answering, when the hub last heard from it. Only then: ``lastSeen`` changes on
        every report of a reachable device and would flood the recorder."""
        if self._def.key != "reachable" or self._device.get("reachable") is not False:
            return None
        try:
            seen = dt_util.utc_from_timestamp(int(self._device["last_seen"]) / 1000)
        except (KeyError, TypeError, ValueError):
            return None
        return {"last_seen": seen.isoformat()}


class CozifyHubGenericBinarySensor(CozifyHubBinarySensor):
    """A binary sensor of a documented attribute without a curated definition, read from the raw state, named
    after the hub's attribute (not translated)."""

    _translated = False

    @property
    def _reading(self) -> dict[str, Any]:
        return (self.coordinator.devices.get(self._device_id) or {}).get("state") or {}
