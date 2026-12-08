"""Base entity for Cozify HUB."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import CozifyHubApiError, CozifyHubAuthError
from .const import CONF_HUB_ID, DOMAIN, MANUFACTURER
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

    A command the hub does not take is an error the user sees (the action fails), not a log line.
    """
    try:
        await command
    except CozifyHubAuthError as err:
        raise HomeAssistantError(f"The Cozify HUB refused the key: {err}") from err
    except CozifyHubApiError as err:
        raise HomeAssistantError(f"The Cozify HUB did not take the command: {err}") from err
    await coordinator.async_request_refresh()


class CozifyHubEntity(CoordinatorEntity[CozifyHubCoordinator]):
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
        info = DeviceInfo(
            identifiers={(DOMAIN, hub_identifier(self._device_id))},
            name=self._device.get("name"),
            manufacturer=self._device.get("manufacturer", MANUFACTURER),
            model=self._device.get("model"),
            suggested_area=self.coordinator.suggested_area(self._device),
        )
        entry = self.coordinator.config_entry
        hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id if entry else None
        if hub_id and hub_id != self._device_id:
            # the hub's own device, made at setup
            if SUPPORTS_VIA_DEVICE_ID and self.coordinator.hub_device_id:
                info["via_device_id"] = self.coordinator.hub_device_id
            else:
                info["via_device"] = (DOMAIN, hub_identifier(hub_id))
        return info
