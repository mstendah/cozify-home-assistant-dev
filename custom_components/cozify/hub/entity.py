"""Base entity for Cozify HUB."""
from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, translation
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import UNDEFINED
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import CozifyHubApiError, CozifyHubAuthError, CozifyHubReadOnlyError
from .const import CONF_ENTITY_NAMES, CONF_HUB_ID, DOMAIN, MANUFACTURER, NAMES_ENGLISH, NAMES_LANGUAGE
from .coordinator import CozifyHubCoordinator
from .han_link import hub_identifier


def _supports_via_device_id() -> bool:
    """Home Assistant 2026.8 and later links a device to its parent by registry id (``via_device_id``); the
    identifier tuple (``via_device``) is deprecated. Older releases only know the tuple."""
    try:
        return "via_device_id" in getattr(DeviceInfo, "__annotations__", {})
    except Exception:  # noqa: BLE001 - the annotations of a core class must never break setup
        return False


SUPPORTS_VIA_DEVICE_ID = _supports_via_device_id()


def setup_device_platform(entry: ConfigEntry, async_add_entities: AddEntitiesCallback,
                          build: Callable[[CozifyHubCoordinator, str], list[Any]]) -> None:
    """Add the entities of the hub's devices, and of the devices that appear later (a device paired after
    the entry was set up gets its entities without a reload). ``build`` returns the entities of one device."""
    coordinator: CozifyHubCoordinator = entry.runtime_data
    added: set[str] = set()

    @callback
    def add_new() -> None:
        entities: list[Any] = []
        for device_id in coordinator.data["devices"]:
            if device_id not in added:
                added.add(device_id)
                entities.extend(build(coordinator, device_id))
        if entities:
            async_add_entities(entities)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


async def send_command(coordinator: CozifyHubCoordinator, command: Awaitable[None]) -> None:
    """Send a command to the hub and read the result back.

    A command the hub does not take is an error the user sees (the action fails), not a log line. The
    errors are translated (``exceptions`` in strings.json).
    """
    try:
        await command
    except CozifyHubReadOnlyError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="hub_read_only") from err
    except CozifyHubAuthError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="hub_key_refused",
                                 translation_placeholders={"error": str(err)}) from err
    except CozifyHubApiError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="hub_error",
                                 translation_placeholders={"error": str(err)}) from err
    await coordinator.async_request_refresh()


class EntityNamesMixin:
    """Names follow the ``entity_names`` option: English (the default) or the language of Home Assistant.

    Home Assistant already makes entity ids from the English names whatever its language is; this makes the
    displayed name English too, unless the user chose their own language. A name the user typed (a rule, a
    device, a renamed entity) is never touched. The option reloads the entry when it is changed.
    It reaches into two private members of the entity class (``_name_internal``) and the platform's
    ``default_language_platform_translations``; ``tests/hub/test_entity_names.py`` guards both on every release
    this integration supports, and a core without the second keeps the language names.
    """

    def _english(self) -> tuple[Any, Any] | None:
        """The English device class name and platform translations, or None when this core has none."""
        data = getattr(self, "platform_data", None)
        english = getattr(data, "default_language_platform_translations", None)
        if not data or english is None:
            return None
        key = f"component.{data.domain}.entity_component.{self.device_class or '_'}.name"  # type: ignore[attr-defined]
        names = translation.async_get_cached_translations(self.hass, "en", "entity_component", data.domain)  # type: ignore[attr-defined]
        return (names.get(key) if self.has_entity_name else None), english  # type: ignore[attr-defined]

    def _name_internal(self, device_class_name, platform_translations):
        entry = getattr(self, "coordinator", None) and self.coordinator.config_entry  # type: ignore[attr-defined]
        english = entry is None or entry.options.get(CONF_ENTITY_NAMES, NAMES_ENGLISH) != NAMES_LANGUAGE
        if english and (found := self._english()):
            device_class_name, platform_translations = found
        return super()._name_internal(device_class_name, platform_translations)  # type: ignore[misc]

    @property
    def suggested_object_id(self) -> str | None:
        """The entity id always comes from the English name, whatever the option or the language."""
        found = self._english()
        if not found or not self.has_entity_name:  # type: ignore[attr-defined]
            return super().suggested_object_id  # type: ignore[misc]
        name = super()._name_internal(*found)  # type: ignore[misc]
        if name is UNDEFINED or name is None:
            return super().suggested_object_id  # type: ignore[misc]
        return name


class CozifyHubEntity(EntityNamesMixin, CoordinatorEntity[CozifyHubCoordinator]):
    """Base class for Cozify HUB entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        if han_device_id := coordinator.han_links.get(device_id):
            # a Cozify HAN entry shows this reader: join its device, which that entry owns and names, and stay
            # out of sight
            self.device_entry = dr.async_get(coordinator.hass).async_get(han_device_id)
            self._attr_entity_registry_visible_default = False

    @property
    def _device(self) -> dict:
        return self.coordinator.data["devices"].get(self._device_id, {})

    @property
    def _state(self) -> dict:
        """The device's state as the hub reports it (the normalised ``_device`` has only what the table
        platforms read)."""
        return (self.coordinator.devices.get(self._device_id) or {}).get("state") or {}

    @property
    def _caps(self) -> set[str]:
        return set(self.coordinator.capabilities(self._device_id))

    @property
    def available(self) -> bool:
        """Unavailable when the hub does not answer, when the device is gone from the hub, and when
        the hub reports the device unreachable."""
        device = self.coordinator.data["devices"].get(self._device_id)
        return super().available and device is not None and device.get("reachable", True) is not False

    async def _send(self, command: Awaitable[None]) -> None:
        await send_command(self.coordinator, command)

    @property
    def device_info(self) -> DeviceInfo | None:
        if self._device_id in self.coordinator.han_links:
            return None  # the device entry set in __init__
        info: dict[str, Any] = {
            "identifiers": {(DOMAIN, hub_identifier(self._device_id))},
            "name": self._device.get("name"),
            "manufacturer": self._device.get("manufacturer", MANUFACTURER),
            "model": self._device.get("model"),
            "suggested_area": self.coordinator.suggested_area(self._device),
        }
        entry = self.coordinator.config_entry
        hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id if entry else None
        if hub_id and hub_id != self._device_id:
            # the hub's own device, made at setup
            if SUPPORTS_VIA_DEVICE_ID and self.coordinator.hub_device_id:
                info["via_device_id"] = self.coordinator.hub_device_id
            else:
                info["via_device"] = (DOMAIN, hub_identifier(hub_id))
        return DeviceInfo(**info)  # a plain dict first: a device info is a dataclass from Home Assistant 2026.12


class CozifyHubLevelEntity(EntityNamesMixin, CoordinatorEntity[CozifyHubCoordinator]):
    """An entity of the hub itself (a rule, a setting), on the hub's own device. Its unique id is
    ``hub_{hub id}_{key}``: a hub id is a uuid, so it never meets ``hub_scene_{id}`` or a device's ``hub_{id}``."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CozifyHubCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"hub_{coordinator.hub_id}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(identifiers={(DOMAIN, hub_identifier(self.coordinator.hub_id))})


class RuleNameMixin:
    """Entity named "<Rule prefix>: <the user's rule name>".

    The fixed prefix comes from the entity translations (the entity sets ``_attr_translation_key`` to a text
    with the placeholder ``name``); the rule name is the user's own text from the hub and is kept as it is. The
    name is refreshed whenever the hub renames the rule.
    """

    rule_id: str
    coordinator: CozifyHubCoordinator

    @property
    def rule(self) -> dict[str, Any]:
        return self.coordinator.rules.get(self.rule_id, {})

    def _sync_rule_name(self) -> None:
        label = str((self.rule.get("config") or {}).get("name") or self.rule_id)
        if getattr(self, "_label_shown", None) == label:
            return
        self._label_shown = label
        self._attr_translation_placeholders = {"name": label}
        with contextlib.suppress(AttributeError):  # ``name`` is cached: drop it so the new rule name is used
            del self.name  # type: ignore[attr-defined]

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sync_rule_name()
        super()._handle_coordinator_update()  # type: ignore[misc]


def sync_hub_objects(entry: ConfigEntry, async_add_entities: AddEntitiesCallback, hass,
                     objects: Callable[[CozifyHubCoordinator], dict[str, Any]],
                     make: Callable[[CozifyHubCoordinator, str], Any], platform: str, unique_id: Callable[[str], str]) -> None:
    """Add an entity for every hub object (a scene, a rule) and for each one that appears later; when one is
    gone from the hub, remove its registry entry (the entity would stay unavailable for good)."""
    coordinator: CozifyHubCoordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def sync() -> None:
        current = objects(coordinator)
        if new := [object_id for object_id in current if object_id not in known]:
            known.update(new)
            async_add_entities([make(coordinator, object_id) for object_id in new])
        gone = known - set(current)
        if gone and coordinator.last_update_success:
            registry = er.async_get(hass)
            for object_id in gone:
                if entity_id := registry.async_get_entity_id(platform, DOMAIN, unique_id(object_id)):
                    registry.async_remove(entity_id)
                known.discard(object_id)

    sync()
    entry.async_on_unload(coordinator.async_add_listener(sync))
