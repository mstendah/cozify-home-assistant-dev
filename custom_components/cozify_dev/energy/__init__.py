"""Appliance learning: which appliances use the electricity, learned from the meters' readings.

Appliance learning is part of the meters, not an entry of its own (learning.py): every Cozify HAN entry and
every Cozify HUB entry learns from its meters by itself. An entry of kind "energy" is the one exception: the
appliance learning of another meter's power sensors, which the user adds from the menu.

Everything runs locally. The readings come from the meter's coordinator or its entities (source.py), the
learning is nilm/ and nilm_runtime.py, and the entities show what it found.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, SOURCE, SOURCE_HAN, SOURCE_HUB
from .learning import PLATFORMS as LEARNING_PLATFORMS
from .learning import Learning, async_check_roles, async_start_all, energy_learning
from .source import resolve

PLATFORMS = list(LEARNING_PLATFORMS)

type EnergyConfigEntry = ConfigEntry[Learning | None]


async def async_setup_entry(hass: HomeAssistant, entry: EnergyConfigEntry) -> bool:
    if entry.data.get(SOURCE) in (SOURCE_HAN, SOURCE_HUB):
        return await _retire(hass, entry)
    meter = resolve(hass, entry.data)
    if meter is None:
        # e.g. sensors of an integration that has not started yet: Home Assistant tries again later
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="meter_missing")
    learning = energy_learning(entry)
    learning.loaded_options = dict(entry.options)
    entry.runtime_data = learning
    entry.async_on_unload(entry.add_update_listener(update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_start_all(hass, entry, [learning], meter)
    return True


async def _retire(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """An appliance learning entry of a Cozify HAN or a meter behind a Cozify HUB, made before learning became
    part of those entries (1.0.0 release candidates): what it learned goes to the meter's own learning
    (takeover.async_adopt; done already when the meter was set up first), the entry is removed, and a notice
    says where the learning is now. Nothing is set up for it, so there is nothing to unload."""
    from .takeover import async_adopt, rc_target

    entry.runtime_data = None
    target = rc_target(hass, entry)
    if target is not None and target[0].state is not ConfigEntryState.LOADED:
        await async_adopt(hass, entry)
    key = "learning_moved" if target is not None else "learning_ended"
    ir.async_create_issue(hass, DOMAIN, f"learning_moved_{entry.entry_id}", is_fixable=False, is_persistent=False,
                          severity=ir.IssueSeverity.WARNING, translation_key=key,
                          translation_placeholders={"title": entry.title})
    hass.async_create_task(hass.config_entries.async_remove(entry.entry_id), eager_start=False)
    return True


async def update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply changed options. Other entry updates must not restart it."""
    learning = getattr(entry, "runtime_data", None)
    if learning is not None and getattr(learning, "loaded_options", None) == dict(entry.options):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EnergyConfigEntry) -> bool:
    """The platforms first; the readings and the learning stop only after that (async_start_all)."""
    if getattr(entry, "runtime_data", None) is None:
        return True
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A meter gone: the main meter may now be another one."""
    async_check_roles(hass)
