"""The integration's one config flow: the first step asks what to add, and each kind has its own steps.

- Cozify HAN (han/config_flow.py): found over mDNS or DHCP, or added by its address.
- Cozify HUB (hub/config_flow.py): found over mDNS or added from the menu; the Cozify account's sign-in, then the
  hub on the local network.
- Appliance learning of another meter's sensors (energy/config_flow.py); a Cozify HAN and the meters behind a
  Cozify HUB learn by themselves.
- Moving from the Cozify HAN or Cozify HUB integration (takeover.py): an old entry is imported.

Step ids, errors and abort reasons share one namespace (strings.json), so the kinds' own steps carry
their kind's name where a word would collide (han_reconfigure, energy_han, ...).
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.loader import IntegrationNotFound, async_get_integration

from . import takeover
from .const import DOMAIN, KIND, KIND_ENERGY, KIND_HAN, KIND_HUB
from .energy.config_flow import EnergyFlow, EnergyOptionsFlow
from .han.config_flow import HanFlow, HanOptionsFlow
from .hub.config_flow import HubFlow, HubOptionsFlow

def _txt(discovery_info: ZeroconfServiceInfo, key: str):
    """A TXT property by its key, in any letter case (HA's matcher compares keys exactly)."""
    for name, value in discovery_info.properties.items():
        if str(name).lower() == key:
            return value
    return None


OLD_NAMES = {"cozify_han_dev": "Cozify HAN (dev)", "cozify_hub_dev": "Cozify Hub (dev)"}


class CozifyConfigFlow(HanFlow, HubFlow, EnergyFlow, config_entries.ConfigFlow, domain=DOMAIN):
    """Adding a Cozify HAN, a Cozify HUB or appliance learning, or moving an entry of the old integrations."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        self._hub_init()
        self._energy_init()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> config_entries.OptionsFlow:
        if config_entry.data.get(KIND) == KIND_ENERGY:
            return EnergyOptionsFlow()
        if config_entry.data.get(KIND) == KIND_HUB:
            return HubOptionsFlow()
        return HanOptionsFlow()

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: config_entries.ConfigEntry) -> bool:
        """Every kind has options: a Cozify HUB its settings and those of its meters' appliance learning."""
        return config_entry.data.get(KIND) in (KIND_HAN, KIND_HUB, KIND_ENERGY)

    async def async_step_dhcp(self, discovery_info):
        """Seen on the network: a Cozify HAN has the host name cozify-han-*, everything else Cozify is a HUB."""
        if (discovery_info.hostname or "").lower().startswith("cozify-han-") or any(
                e.data.get(KIND) == KIND_HAN and e.data.get("host") == discovery_info.ip
                for e in self._async_current_entries(include_ignore=False)):
            return await HanFlow.async_step_dhcp(self, discovery_info)
        return await self.async_step_hub_dhcp(discovery_info)

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """What to add."""
        menu = ["han", "hub", "energy"]
        if takeover.candidates(self.hass):
            menu.insert(0, "move")
        return self.async_show_menu(step_id="user", menu_options=menu)

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo):
        """A ``_cozify._tcp`` announcement: a Cozify HAN or a Cozify HUB.

        The manifest matches three styles: a HAN (vendor=Cozify, model=HAN), a hub in the HAN's style
        (vendor=Cozify, model=HUB) and, by the service type alone, a hub of today's firmware, whose only TXT
        record is the key ``Cozify Hub`` (with or without ``=<hub id>``). A HAN announcement so matches twice;
        the second flow aborts as already in progress once the first has set the HAN's unique id.
        A HAN goes to the HAN's steps. Anything else is a hub candidate: the TXT records are only a hint, and
        the hub is identified by its own ``GET /hub`` in every case."""
        model = str(_txt(discovery_info, "model") or "").lower()
        if model.startswith("han"):
            return await self._async_han_zeroconf(discovery_info)
        return await self._async_hub_zeroconf(discovery_info)

    async def async_step_move(self, user_input: dict[str, Any] | None = None):
        """Import an entry of the Cozify HAN or Cozify HUB integration, with its entities and their history."""
        found = {e.entry_id: f"{e.title} ({OLD_NAMES[e.domain]})" for e in takeover.candidates(self.hass)}
        if not found:
            return self.async_abort(reason="nothing_to_move")
        errors: dict[str, str] = {}
        placeholders = {"title": ""}
        if user_input is not None:
            old = self.hass.config_entries.async_get_entry(user_input["old_entry"])
            if old is None or old.entry_id not in found:
                errors["base"] = "nothing_to_move"
            elif takeover.still_running(old) and await self._installed(old.domain):
                errors["base"] = "old_still_loaded"
                placeholders["title"] = old.title
            else:
                data, options = takeover.import_entry(old)
                unique_id = old.unique_id or data.get("hub_id")
                if unique_id:
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()
                return self.async_create_entry(title=old.title, data=data, options=options)
        return self.async_show_form(step_id="move", errors=errors, description_placeholders=placeholders,
                                    data_schema=vol.Schema({vol.Required("old_entry", default=next(iter(found))):
                                                            selector.SelectSelector(selector.SelectSelectorConfig(
                                                                options=[selector.SelectOptionDict(value=k, label=v)
                                                                         for k, v in found.items()]))}))

    async def _installed(self, domain: str) -> bool:
        """Whether the old integration is still installed: an entry of a removed one never loads again."""
        try:
            await async_get_integration(self.hass, domain)
        except IntegrationNotFound:
            return False
        return True

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        """Each kind changes what it can: a Cozify HAN its address, appliance learning its meter's sensors."""
        kind = self._get_reconfigure_entry().data.get(KIND)
        if kind == KIND_HAN:
            return await self.async_step_han_reconfigure(user_input)
        if kind == KIND_ENERGY:
            return await self.async_step_energy_reconfigure(user_input)
        return self.async_abort(reason="hub_reconfigure")

