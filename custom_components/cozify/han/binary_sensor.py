"""Binary sensors of a Cozify HAN: whether electricity is cheap now, and the fuse and effect tariff alarms."""
from __future__ import annotations

from .alarm_entities import alarm_entities
from .entity import stable_ids
from .price_entities import CheapNowBinarySensor, runtime_for

# The coordinator fetches the data, so updates need no limit
PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    han = entry.runtime_data
    async_add_entities(stable_ids("binary_sensor", [
        CheapNowBinarySensor(han.coordinator, entry, runtime_for(hass, entry, han.coordinator), han.device_info)]))
    async_add_entities(stable_ids("binary_sensor", alarm_entities(han.coordinator, entry, han.device_info, han.alarms)))
