"""Repairs the user can answer from the Repairs page: is this measured device the same as this appliance?"""
from __future__ import annotations

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant

from .energy.questions import ANSWERS, async_answer


class SameApplianceFlow(RepairsFlow):
    """Same appliance, different, or not sure: the same three answers as on the phone."""

    def __init__(self, data: dict) -> None:
        self._data = data

    def _placeholders(self) -> dict[str, str]:
        return {"device": self._data["device"], "appliance": self._data["appliance"]}

    async def async_step_init(self, user_input: dict | None = None) -> data_entry_flow.FlowResult:
        return self.async_show_menu(step_id="init", menu_options=list(ANSWERS),
                                    description_placeholders=self._placeholders())

    async def _answer(self, key: str) -> data_entry_flow.FlowResult:
        await async_answer(self.hass, {"kind": "same", **self._data}, key)
        return self.async_create_entry(data={})

    async def async_step_same(self, user_input: dict | None = None) -> data_entry_flow.FlowResult:
        return await self._answer("same")

    async def async_step_different(self, user_input: dict | None = None) -> data_entry_flow.FlowResult:
        return await self._answer("different")

    async def async_step_not_sure(self, user_input: dict | None = None) -> data_entry_flow.FlowResult:
        return await self._answer("not_sure")


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str, data: dict | None) -> RepairsFlow:
    """The flow of a fixable repair (only the same-appliance question is fixable)."""
    return SameApplianceFlow(data or {})
