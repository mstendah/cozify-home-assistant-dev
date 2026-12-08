"""A Cozify HAN entry (kind "han"): the meter readings, the price and the cost, read over the local network.

One entry is one HAN. The HAN is identified by the uuid in its own /han answer (identity.py); readings
come from polling and, on firmware that has it, the live stream (stream.py) through one coordinator
(coordinator.py). Appliance learning is not part of a HAN entry: it is an entry of its own (kind "energy")
that can read this one's coordinator.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ..takeover import async_take_over
from .alarm_entities import AlarmRuntime
from .coordinator import HanConfigEntry, async_setup_han
from .dashboard import async_setup_dashboard

PLATFORMS = ["sensor", "binary_sensor", "select", "number", "switch"]


async def async_setup_entry(hass: HomeAssistant, entry: HanConfigEntry) -> bool:
    # the registry entries of an imported Cozify HAN move here before anything creates entities
    await async_take_over(hass, entry)
    # Read the HAN first: if it does not answer, Home Assistant retries the setup later
    entry.runtime_data = await async_setup_han(hass, entry)
    # The alarms read every update of the meter; their entities are on the binary sensor and number platforms
    entry.runtime_data.alarms = AlarmRuntime(hass, entry, entry.runtime_data.coordinator)
    await entry.runtime_data.alarms.async_start()
    # Reloads only when the options change (compared with the options the entry was loaded with)
    entry.async_on_unload(entry.add_update_listener(update_listener))

    from . import names
    await hass.async_add_executor_job(names.load)
    from .report import async_setup_report
    async_setup_report(hass)    # report a problem: the mail and file are prepared here, sent by the user

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_dashboard(hass)
    return True


async def update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply changed options. Other entry updates (a unique id set at start, the end of a take-over) must
    not restart it."""
    han = getattr(entry, "runtime_data", None)
    if han is not None and han.options == dict(entry.options):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and getattr(entry, "runtime_data", None) is not None and entry.runtime_data.alarms is not None:
        await entry.runtime_data.alarms.async_stop()      # the platforms first, then what feeds them
    return unloaded
