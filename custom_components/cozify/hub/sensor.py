"""Sensor platform for Cozify HUB: curated definitions (``entity_defs``) plus a generic fallback for every
attribute the hub API documents that no definition covers."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import spec
from ..common import EntityNamesMixin
from .const import CONF_HUB_ID, CONNECTION_MODE_LOCAL, DOMAIN
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform
from .entity_defs import CONTROL_CAPABILITIES, CURATED_ATTRS, SensorDef, applicable_sensors
from .han_link import hub_identifier
from .readonly import invert_covers, is_read_only, mirror_sensors

PARALLEL_UPDATES = 0  # read from the coordinator

# attributes that other entities of the device already show
_NOT_GENERIC = {"lastSeen", "reachable", "alert", "isOn"}
GENERIC_SENSOR_TYPES = {"int", "float", "timestampms", "enum", None}


def humanize(key: str) -> str:
    """'volumeToday' -> 'Volume today': the hub's own attribute name, as readable text."""
    out = ""
    for ch in key:
        out += (" " + ch.lower()) if ch.isupper() else ch
    return out.replace("_", " ").strip().capitalize()


def generic_sensor_defs(coordinator: CozifyHubCoordinator, device_id: str) -> list[SensorDef]:
    """Sensors for the documented, read-only, numeric attributes of the device's capabilities that no curated
    definition shows and that its state has. Disabled by default, diagnostic; their names come from the
    hub's attribute names."""
    caps = coordinator.capabilities(device_id)
    state = (coordinator.devices.get(device_id) or {}).get("state") or {}
    used: set[str] = set()
    for cap in caps:
        used |= CURATED_ATTRS.get(cap, set())
    defs: list[SensorDef] = []
    for cap in sorted(caps):
        if cap in CONTROL_CAPABILITIES or not spec.is_known_capability(cap):
            continue
        for attr in spec.capability_attributes(cap):
            key = spec.state_key(attr["path"])
            if (key is None or attr.get("writable") or key in used or key not in state or key in _NOT_GENERIC
                    or attr.get("type") not in GENERIC_SENSOR_TYPES or isinstance(state[key], (list, dict))):
                continue
            used.add(key)
            timestamp = attr.get("type") == "timestampms"
            defs.append(SensorDef(
                f"x_{key}", humanize(key), (lambda k: lambda reading: reading.get(k))(key),
                SensorDeviceClass.TIMESTAMP if timestamp else None, None if timestamp else attr.get("unit"),
                None, EntityCategory.DIAGNOSTIC, False, cap, key))
    return defs


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                             async_add_entities: AddEntitiesCallback) -> None:
    read_only, invert = is_read_only(entry), invert_covers(entry)

    def build(coordinator: CozifyHubCoordinator, device_id: str) -> list[Any]:
        device = coordinator.data["devices"][device_id]
        linked = device_id in coordinator.han_links  # measurements come from the Cozify HAN integration
        entities = [CozifyHubSensor(coordinator, device_id, d) for d in applicable_sensors(device)
                    if not (linked and d.category is not EntityCategory.DIAGNOSTIC)]
        entities += [CozifyHubGenericSensor(coordinator, device_id, d)
                     for d in generic_sensor_defs(coordinator, device_id)]
        if read_only and not linked:  # what would control something is shown as a sensor (readonly.py)
            entities += mirror_sensors(coordinator, device_id, invert)
        return entities

    if hub_id := entry.data.get(CONF_HUB_ID) or entry.unique_id:  # how the hub is reached, on its own device
        async_add_entities([CozifyHubConnectionSensor(entry.runtime_data, hub_id)])
    setup_device_platform(entry, async_add_entities, build)


CONNECTION_LOCAL = "local"
CONNECTION_REMOTE = "remote"
CONNECTION_OFFLINE = "offline"


class CozifyHubConnectionSensor(EntityNamesMixin, CoordinatorEntity[CozifyHubCoordinator], SensorEntity):
    """How the hub is reached: on the local network, remotely through the Cozify cloud, or not at all.

    On the hub's own device. Always available: "offline" is the state when the hub does not answer.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "connection"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [CONNECTION_LOCAL, CONNECTION_REMOTE, CONNECTION_OFFLINE]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: CozifyHubCoordinator, hub_id: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"hub_{hub_id}_connection"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub_identifier(hub_id))})

    @property
    def suggested_object_id(self) -> str:
        return "Connection"  # the English name in every language, as the other entity ids

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> str:
        if not self.coordinator.last_update_success:
            return CONNECTION_OFFLINE
        return CONNECTION_LOCAL if self.coordinator.connection_mode == CONNECTION_MODE_LOCAL else CONNECTION_REMOTE


class CozifyHubSensor(CozifyHubEntity, SensorEntity):
    """A curated Cozify HUB sensor. Its name is the translation ``entity.sensor.hub_{key}.name``."""

    _translated = True

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str, definition: SensorDef) -> None:
        super().__init__(coordinator, device_id)
        self._def = definition
        self._attr_unique_id = f"hub_{device_id}_{definition.key}"
        if self._translated:
            self._attr_translation_key = f"hub_{definition.key}"  # the name, shown after the device name
        else:
            self._attr_name = definition.name  # the hub's own attribute name
        self._attr_device_class = definition.device_class
        self._attr_native_unit_of_measurement = definition.unit
        self._attr_state_class = definition.state_class
        self._attr_entity_category = definition.category
        self._attr_entity_registry_enabled_default = definition.enabled

    @property
    def _reading(self) -> dict[str, Any]:
        """What the definition's value is read from."""
        return self._device

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self._def.key == "analog_value":  # the hub gives no unit: % when the device's name says so
            return PERCENTAGE if "(%)" in (self._device.get("name") or "") else None
        return self._def.unit

    @property
    def native_value(self) -> Any:
        value = self._def.value(self._reading)
        if value is not None and self._def.device_class is SensorDeviceClass.TIMESTAMP:
            try:
                return datetime.fromtimestamp(float(value) / 1000, UTC)
            except (TypeError, ValueError, OverflowError, OSError):
                return None
        return value


class CozifyHubGenericSensor(CozifyHubSensor):
    """A sensor of a documented attribute without a curated definition: read from the device's raw state. Named
    after the hub's attribute, which is the one text that is not translated."""

    _translated = False

    @property
    def _reading(self) -> dict[str, Any]:
        return (self.coordinator.devices.get(self._device_id) or {}).get("state") or {}
