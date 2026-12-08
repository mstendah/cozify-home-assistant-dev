"""Event platform for Cozify HUB: devices that raise alerts (a doorbell) and are not smoke detectors."""
from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_ALERT
from .coordinator import CozifyHubCoordinator
from .entity import CozifyHubEntity, setup_device_platform

PARALLEL_UPDATES = 0  # nothing to write: an event only reports


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    def build(coordinator: CozifyHubCoordinator, device_id: str) -> list[CozifyHubAlertEvent]:
        caps = set(coordinator.capabilities(device_id))
        if "GENERATE_ALERT" in caps and "SMOKE" not in caps:
            return [CozifyHubAlertEvent(coordinator, device_id)]  # a smoke detector is a binary sensor
        return []

    setup_device_platform(entry, async_add_entities, build)


class CozifyHubAlertEvent(CozifyHubEntity, EventEntity):
    """An alert of a device: ``ring`` for a doorbell (Home Assistant's name for it), else ``pressed``."""

    def __init__(self, coordinator: CozifyHubCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"hub_{device_id}_alert_event"
        self._event = "pressed"
        self._attr_translation_key = "alert"
        if (coordinator.devices[device_id].get("type") or "").upper() == "DOORBELL":
            self._event = "ring"
            self._attr_device_class = EventDeviceClass.DOORBELL
            self._attr_translation_key = "doorbell"
        self._attr_event_types = [self._event]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, SIGNAL_ALERT.format(self.coordinator.hub_id, self._device_id), self._fire))

    @callback
    def _fire(self, marker: int) -> None:
        self._trigger_event(self._event, {"timestamp": marker})
        self.async_write_ha_state()
