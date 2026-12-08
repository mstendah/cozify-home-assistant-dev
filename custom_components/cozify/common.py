"""Helpers every kind uses: which entries are of which kind, and the device registry across versions."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import SOURCE_IGNORE, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, translation
from homeassistant.helpers.typing import UNDEFINED

from .const import DOMAIN, ENTITY_NAMES, KIND, NAMES_ENGLISH, NAMES_LANGUAGE


def entries(hass: HomeAssistant, kind: str, ignored: bool = False) -> list[ConfigEntry]:
    """This integration's entries of one kind (disabled ones included). With ignored, also the discoveries
    the user chose to ignore: Home Assistant makes those with empty data, so they have no kind."""
    return [e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get(KIND) == kind
            or (ignored and e.source == SOURCE_IGNORE and KIND not in e.data)]


# Home Assistant 2026.12 gives a device one config entry (DeviceEntry.config_entry_id); before that a device
# could belong to several (DeviceEntry.config_entries). Both are supported from the minimum version on.

def device_entry_ids(device: dr.DeviceEntry) -> set[str]:
    """The config entries a device belongs to."""
    if hasattr(device, "config_entry_id"):
        return {device.config_entry_id} if device.config_entry_id else set()
    return set(device.config_entries)


def release_device(dev_reg: dr.DeviceRegistry, device: dr.DeviceEntry, entry_id: str) -> dr.DeviceEntry | None:
    """The device lets go of one config entry; a device left with none is removed. The device, or None."""
    if hasattr(device, "config_entry_id"):
        if device.config_entry_id != entry_id:
            return device
        dev_reg.async_remove_device(device.id)
        return None
    return dev_reg.async_update_device(device.id, remove_config_entry_id=entry_id)


def device_kwargs(info) -> dict:
    """A DeviceInfo as keyword arguments for the device registry (a dataclass from 2026.12 on)."""
    return info.as_dict() if hasattr(info, "as_dict") else dict(info)


class EntityNamesMixin:
    """Names follow the ``entity_names`` option: English (the default) or the language of Home Assistant.

    Home Assistant already makes entity ids from the English names whatever its language is; this makes the
    displayed name English too, unless the user chose their own language. A name the user typed (a rule, a
    device, a renamed entity) is never touched. The option reloads the entry when it is changed.
    It reaches into two private members of the entity class (``_name_internal``) and the platform's
    ``default_language_platform_translations``; ``tests/hub/test_entity_names.py`` guards both on every release
    this integration supports, and a core without the second keeps the language names. The Cozify HUB and
    appliance learning use it.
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

    def _names_entry(self) -> ConfigEntry | None:
        """The config entry whose ``entity_names`` option decides: the coordinator's, or the entity's own."""
        coordinator = getattr(self, "coordinator", None)
        return coordinator.config_entry if coordinator is not None else getattr(self, "_entry", None)

    def _name_internal(self, device_class_name, platform_translations):
        entry = self._names_entry()
        english = entry is None or entry.options.get(ENTITY_NAMES, NAMES_ENGLISH) != NAMES_LANGUAGE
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
