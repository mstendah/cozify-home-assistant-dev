"""Appliance learning (kind "energy"): which appliances use the electricity, learned from the house meter.

Everything runs locally. The readings come from a Cozify HAN or Cozify HUB entry of this integration (its
coordinator) or from any meter's entities (source.py), the learning is nilm/ and nilm_runtime.py, and the
entities show what it found.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState, OperationNotAllowed
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN
from .dashboard import async_setup_dashboard
from .library_sync import async_setup_library, release_library
from .nilm_runtime import async_setup_nilm, release_nilm
from .source import LiveSource, Meter, resolve
from .takeover import async_take_over

PLATFORMS = ["sensor", "binary_sensor", "select", "text", "button"]


@dataclass
class EnergyData:
    """What runs for one entry."""

    meter: Meter
    options: dict = field(default_factory=dict)     # the options the entry was loaded with
    nilm: Any = None                                # the learning runtime; None when it runs for another entry
    live: LiveSource | None = None


type EnergyConfigEntry = ConfigEntry[EnergyData]


async def async_setup_entry(hass: HomeAssistant, entry: EnergyConfigEntry) -> bool:
    meter = resolve(hass, entry.data)
    if meter is None:
        # e.g. a Cozify HAN whose entities are not registered yet: Home Assistant tries again later
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="meter_missing")
    entry.runtime_data = data = EnergyData(meter=meter, options=dict(entry.options))
    entry.async_on_unload(entry.add_update_listener(update_listener))
    _follow_source(hass, entry, data)
    # before anything opens the database or creates entities
    if await async_take_over(hass, entry):
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="han_still_learning")

    from . import describe
    from .nilm.signatures import load_models
    from .report import async_setup_report
    await hass.async_add_executor_job(load_models)      # the catalogues are read once, outside the event loop
    await hass.async_add_executor_job(describe._words)
    async_setup_report(hass)    # report a problem: the mail and file are prepared here, sent by the user

    await async_setup_library(hass)     # the shared appliance library, read into the learning below
    rt = await async_setup_nilm(hass, entry, meter)
    if rt is not None:
        live = LiveSource(hass, meter, rt.async_feed)
        rt.live = entry.runtime_data.live = live
        live.start()
    from .houses import update_issue
    update_issue(hass)      # rooms that belong to no meter (only with several entries)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_dashboard(hass)
    return True


def _follow_source(hass: HomeAssistant, entry: ConfigEntry, data: EnergyData) -> None:
    """A meter read from a Cozify HAN or HUB entry: when that entry unloads (a reload, new options), its
    coordinator is gone, so this entry reloads too and waits for the new one."""
    source = hass.config_entries.async_get_entry(data.meter.entry_id) if data.meter.entry_id else None
    if source is None:
        return

    async def _reload() -> None:
        await asyncio.sleep(0)      # an unload of everything (shutdown, removal) reaches this entry first
        if (getattr(entry, "runtime_data", None) is data and entry.state is ConfigEntryState.LOADED
                and not hass.is_stopping):
            try:
                await hass.config_entries.async_reload(entry.entry_id)
            except OperationNotAllowed:
                pass                # unloading by itself meanwhile

    @callback
    def _source_unloaded() -> None:
        hass.async_create_task(_reload(), eager_start=False)

    source.async_on_unload(_source_unloaded)


async def update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply changed options. Other entry updates (the end of a take-over) must not restart it."""
    data = getattr(entry, "runtime_data", None)
    if data is not None and data.options == dict(entry.options):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EnergyConfigEntry) -> bool:
    """The platforms first; the readings and the learning stop only after that."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    data = entry.runtime_data
    if data.live is not None:
        data.live.stop()
        data.live = None
    if data.nilm is not None:
        await data.nilm.async_stop()
        data.nilm = None
    release_nilm(hass, entry.entry_id)
    release_library(hass, entry.entry_id)
    return True
