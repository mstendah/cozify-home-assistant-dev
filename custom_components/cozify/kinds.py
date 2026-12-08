"""Platform setup per kind: each platform module of the integration hands an entry to its kind's own module."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import ModuleType

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import KIND

Setup = Callable[[HomeAssistant, ConfigEntry, Callable], Awaitable[None]]


def platform(name: str, **modules: ModuleType) -> Setup:
    """async_setup_entry for a platform: the module of the entry's kind sets it up (none: nothing to add), and
    the entry's appliance learnings add theirs through it when they start (energy/learning.py)."""

    async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: Callable) -> None:
        from .energy.learning import async_setup_platform

        module = modules.get(entry.data.get(KIND))
        if module is not None:
            await module.async_setup_entry(hass, entry, async_add_entities)
        await async_setup_platform(name, hass, entry, async_add_entities)

    return async_setup_entry
