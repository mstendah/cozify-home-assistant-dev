"""Buttons for naming appliance events (see naming.py)."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity

from .naming import NamingEntity, runtime_of

# Actions change the shared appliance learning state: one at a time
PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    rt = runtime_of(entry)
    if rt is None:
        return
    async_add_entities([
        LabelButton(entry, rt, "nilm_label", "mdi:tag-check"),
        IgnoreButton(entry, rt, "nilm_ignore", "mdi:eye-off"),
        SkipButton(entry, rt, "nilm_skip", "mdi:skip-next"),
        EditButton(entry, rt, "nilm_rename", "mdi:rename", "rename"),
        EditButton(entry, rt, "nilm_confirm", "mdi:check-decagram", "confirm"),
        EditButton(entry, rt, "nilm_forget", "mdi:delete-outline", "forget"),
        *(ChoiceButton(entry, rt, f"nilm_choice_{i + 1}", "mdi:tag", i) for i in range(3)),
    ])


class LabelButton(NamingEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self._rt.async_label_picked()


class IgnoreButton(NamingEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self._rt.async_ignore_picked()


class SkipButton(NamingEntity, ButtonEntity):
    """Not now: ask about the next event instead."""

    async def async_press(self) -> None:
        await self._rt.async_skip_picked()


class ChoiceButton(NamingEntity, ButtonEntity):
    """One of the names offered for the picked event; pressing it names the event."""

    def __init__(self, entry, runtime, key, icon, index: int) -> None:
        super().__init__(entry, runtime, key, icon)
        self._index = index

    async def async_press(self) -> None:
        await self._rt.async_choose(self._index)


class EditButton(NamingEntity, ButtonEntity):
    """Rename (or merge), confirm or remove the appliance picked for a change."""

    def __init__(self, entry, runtime, key, icon, action: str) -> None:
        super().__init__(entry, runtime, key, icon)
        self._action = action

    async def async_press(self) -> None:
        await self._rt.async_edit_apply(self._action)
