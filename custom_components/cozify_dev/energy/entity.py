"""The base entity of every appliance learning entity."""
from __future__ import annotations

import json
from pathlib import Path

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .. import dev as _dev
from ..common import EntityNamesMixin
from .const import DOMAIN, NAME


def _english_names() -> dict[str, str]:
    """The English entity names by translation key (read once, when the platform is imported)."""
    en = json.loads((Path(__file__).parent.parent / "translations" / "en.json").read_text(encoding="utf-8"))
    return {key: v["name"] for platform in en.get("entity", {}).values() for key, v in platform.items() if "name" in v}


ENGLISH = _english_names()


def device_info(entry) -> DeviceInfo:
    """The device the learning's entities are on: the meter's own (learning.Learning.device_info); an appliance
    learning entry of another meter's sensors has one of its own."""
    if (info := getattr(entry, "device_info", None)) is not None:
        return info
    return DeviceInfo(identifiers={(DOMAIN, f"energy_{entry.entry_id}")}, name=_dev.name(NAME), manufacturer="Cozify",
                      model="Appliance learning", entry_type=DeviceEntryType.SERVICE)


class EnergyEntity(EntityNamesMixin, Entity):
    """Named in the context of the meter's device: "Cozify HAN …" + the entity's name, English or in the language
    of Home Assistant (the ``entity_names`` option of the meter's entry, English by default).

    Entity ids are made from the English name in every language, so documents and automations fit
    everyone. Nothing is polled: the learning writes the states when something changes.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, runtime, key: str) -> None:
        self._entry = entry
        self._rt = runtime
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = device_info(entry)

    def _names_entry(self):
        """The entry whose ``entity_names`` option decides: the meter's own (a Cozify HAN, a Cozify HUB), or the
        appliance learning entry of another meter's sensors."""
        return getattr(self._entry, "host", self._entry)

    @property
    def suggested_object_id(self) -> str | None:
        """The English name from the translation file, so the id is English on every Home Assistant release."""
        return ENGLISH.get(self._attr_translation_key)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._rt is not None and self not in self._rt.listeners:
            self._rt.listeners.append(self)

    async def async_will_remove_from_hass(self) -> None:
        if self._rt is not None and self in self._rt.listeners:
            self._rt.listeners.remove(self)
        await super().async_will_remove_from_hass()
