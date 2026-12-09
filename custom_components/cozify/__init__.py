"""Cozify: the Cozify HAN, the Cozify HUB and appliance learning in Home Assistant.

One integration, three kinds of config entry (entry.data["kind"], const.py):

- "han"    one Cozify HAN, read over the local network (han/)
- "hub"    one Cozify HUB and the devices behind it (hub/)
- "energy" appliance learning from one house meter (energy/): a Cozify HAN or HUB entry of this
           integration, or any power sensors

Each kind sets itself up; the platform modules here hand each entry to its kind's own (kinds.py).
Entries of the Cozify HAN and Cozify HUB integrations that this one replaces can be imported with their
entities and history (takeover.py, where the unique id scheme is described too).
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import energy, han, hub
from .const import DOMAIN, ENTITY_NAMES, KIND, KIND_ENERGY, KIND_HAN, KIND_HUB, NAMES_LANGUAGE
from .energy.nilm_runtime import async_register_services
from .hub.services import async_register_services as async_register_hub_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

KINDS = {KIND_HAN: han, KIND_HUB: hub, KIND_ENERGY: energy}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration's actions once, whatever entries there are."""
    async_register_services(hass)
    async_register_hub_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    kind = KINDS.get(entry.data.get(KIND))
    if kind is None:
        return False        # made by a newer release, or broken: never guessed
    return await kind.async_setup_entry(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await KINDS[entry.data[KIND]].async_unload_entry(hass, entry)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """An entry removed: its kind cleans up what outlives it, if anything (an ignored entry has no kind)."""
    if (remove := getattr(KINDS.get(entry.data.get(KIND)), "async_remove_entry", None)) is not None:
        await remove(hass, entry)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Version 1 is the first; an entry of a newer release is refused rather than guessed.

    Minor version 2: the option ``entity_names`` says English or the Home Assistant language, English by default.
    An entry made before that followed the language, so it is stored as it was and its names do not change."""
    if entry.version != 1:
        return False
    if entry.minor_version < 2:
        options = dict(entry.options)
        options.setdefault(ENTITY_NAMES, NAMES_LANGUAGE)
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    return True
