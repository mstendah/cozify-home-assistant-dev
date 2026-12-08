"""Scene platform for Cozify HUB."""
from __future__ import annotations

from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import CozifyHubCoordinator
from .entity import send_command, sync_hub_objects

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    sync_hub_objects(entry, async_add_entities, hass, lambda c: c.data.get("scenes", {}),
                     lambda c, scene_id: CozifyHubScene(c, scene_id, c.data["scenes"][scene_id]),
                     "scene", lambda scene_id: f"hub_scene_{scene_id}")


class CozifyHubScene(CoordinatorEntity[CozifyHubCoordinator], Scene):
    """A scene on the hub. It belongs to no device, so its name is the whole name (the hub's, which follows a
    rename); it is unavailable while the hub does not answer or no longer has the scene."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CozifyHubCoordinator,
                 scene_id: str, scene_data: dict) -> None:
        super().__init__(coordinator)
        self._scene_id = scene_id
        self._attr_unique_id = f"hub_scene_{scene_id}"
        self._name = scene_data.get("name", scene_id)

    @property
    def _scene(self) -> dict[str, Any]:
        return (self.coordinator.data.get("scenes") or {}).get(self._scene_id) or {}

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._scene.get("name") or self._name

    @property
    def available(self) -> bool:
        return super().available and self._scene_id in (self.coordinator.data.get("scenes") or {})

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"scene_id": self._scene_id, "is_on": self._scene.get("isOn"), "category": self._scene.get("category")}

    async def async_activate(self, **kwargs: Any) -> None:
        await send_command(self.coordinator, self.coordinator.api.activate_scene(self._scene_id))
