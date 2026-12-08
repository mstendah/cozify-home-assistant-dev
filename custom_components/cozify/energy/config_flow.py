"""Adding appliance learning: pick the house meter (a Cozify HAN entry, a meter behind a Cozify HUB entry,
or any power sensors), or take over the appliance learning of an old Cozify HAN entry that had it on.

The steps are part of the integration's one config flow (../config_flow.py), which mixes EnergyFlow in.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from . import takeover
from .ai import AI_ENTITY, async_understand
from .library_sync import SHARED_LIBRARY
from .const import (
    ENERGY, ENTITY_NAMES, EXPORT, KIND, KIND_ENERGY, METER_DEVICE, METER_ENTRY, NAME, NAMES_ENGLISH, NAMES_LANGUAGE,
    POWER, PRICE, REACTIVE, SOURCE, SOURCE_ENTITIES, SOURCE_HAN, SOURCE_HUB, TAKEOVER, TOTAL_POWER,
)
from .source import ENERGY_UNITS, POWER_UNITS, han_entries, hub_meters, resolve

PHASES = ("l1", "l2", "l3")
ACTIVE_UNITS = {u: f for u, f in POWER_UNITS.items() if "var" not in u}
REACTIVE_UNITS = {u: f for u, f in POWER_UNITS.items() if "var" in u}


def _household_fields(opts) -> dict:
    """How the home is heated and which big appliances it has (the same questions at setup and under Configure)."""
    from .household import HAVE, HEATING, HEATINGS, KINDS
    heating = {"suggested_value": opts[HEATING]} if opts.get(HEATING) else {}
    return {
        vol.Optional(HEATING, description=heating): selector.SelectSelector(selector.SelectSelectorConfig(
            options=HEATINGS, translation_key=HEATING, mode=selector.SelectSelectorMode.LIST)),
        vol.Optional(HAVE, default=list(opts.get(HAVE) or [])): selector.SelectSelector(
            selector.SelectSelectorConfig(options=KINDS, translation_key=HAVE, multiple=True,
                                          mode=selector.SelectSelectorMode.LIST)),
    }


def _model_fields(have: list[str], saved: dict) -> dict:
    text = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT, autocomplete="off"))
    return {vol.Optional(f"model_{k}", description={"suggested_value": saved.get(k, "")}): text for k in have}


def _models_from(have: list[str], user_input: dict) -> dict:
    models = {k: (user_input.get(f"model_{k}") or "").strip() for k in have}
    return {k: v for k, v in models.items() if v}


def _sensor(device_class: str | None = None):
    if device_class:
        return selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class=device_class))
    return selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))


def _pick(options: dict[str, str]):
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[selector.SelectOptionDict(value=k, label=v) for k, v in options.items()]))


def _suggest(value) -> dict | None:
    return {"suggested_value": value} if value else None


def _unit_ok(hass: HomeAssistant, entity_id: str, units: dict, device_class: str | None) -> bool:
    """A sensor of the right kind: its device class (when it has one) and a unit that can be converted."""
    state = hass.states.get(entity_id)
    if state is None:
        return False
    dc = state.attributes.get("device_class")
    if device_class and dc not in (None, device_class):
        return False
    return str(state.attributes.get("unit_of_measurement") or "").lower() in units


def price_ok(hass: HomeAssistant, entity_id: str) -> bool:
    """A price per kWh (or MWh): EUR/kWh, c/kWh, öre/kWh ..."""
    state = hass.states.get(entity_id)
    unit = str((state.attributes.get("unit_of_measurement") if state else "") or "").lower().replace(" ", "")
    return unit.endswith(("/kwh", "/mwh", "/wh"))


def validate_entities(hass: HomeAssistant, data: dict) -> dict[str, str]:
    """Errors in the picked meter entities (form field -> error key)."""
    errors: dict[str, str] = {}
    power = data.get(POWER) or []
    if len(power) not in (1, 3):
        errors["base"] = "phases"
    for key in (POWER, EXPORT):
        if any(not _unit_ok(hass, eid, ACTIVE_UNITS, "power") for eid in data.get(key) or []):
            errors[f"{key}_l1"] = "not_power"
    if any(not _unit_ok(hass, eid, REACTIVE_UNITS, None) for eid in data.get(REACTIVE) or []):
        errors[f"{REACTIVE}_l1"] = "not_reactive"
    for key in (EXPORT, REACTIVE):
        if data.get(key) and len(data[key]) != len(power):
            errors[f"{key}_l1"] = "same_phases"
    if data.get(TOTAL_POWER) and not _unit_ok(hass, data[TOTAL_POWER], ACTIVE_UNITS, "power"):
        errors[TOTAL_POWER] = "not_power"
    if data.get(ENERGY) and not _unit_ok(hass, data[ENERGY], ENERGY_UNITS, "energy"):
        errors[ENERGY] = "not_energy"
    if data.get(PRICE) and not price_ok(hass, data[PRICE]):
        errors[PRICE] = "not_price"
    return errors


def _phased(user_input: dict, key: str) -> list[str]:
    """[L1, L2, L3] from the form, or [L1] when only the first is given (one total)."""
    return [x for x in (user_input.get(f"{key}_{p}") for p in PHASES) if x]


def entities_schema(defaults: dict) -> vol.Schema:
    fields: dict = {}
    for key in (POWER, EXPORT, REACTIVE):
        values = defaults.get(key) or []
        for i, phase in enumerate(PHASES):
            marker = vol.Required if key == POWER and i == 0 else vol.Optional
            fields[marker(f"{key}_{phase}", description=_suggest(values[i] if i < len(values) else None))] = \
                _sensor("power" if key != REACTIVE else None)
    for key, dc in ((TOTAL_POWER, "power"), (ENERGY, "energy"), (PRICE, None)):
        fields[vol.Optional(key, description=_suggest(defaults.get(key)))] = _sensor(dc)
    return vol.Schema(fields)


def entities_from(user_input: dict) -> dict:
    return {KIND: KIND_ENERGY, SOURCE: SOURCE_ENTITIES, POWER: _phased(user_input, POWER), EXPORT: _phased(user_input, EXPORT),
            REACTIVE: _phased(user_input, REACTIVE), TOTAL_POWER: user_input.get(TOTAL_POWER) or None,
            ENERGY: user_input.get(ENERGY) or None, PRICE: user_input.get(PRICE) or None}


def uid(source: str, key: str) -> str:
    """An appliance learning entry's unique id: one entry per meter."""
    return f"{KIND_ENERGY}_{source}_{key}"


def hub_choice(entry_id: str, device_id: str) -> str:
    return f"{entry_id}:{device_id}"


class EnergyFlow:
    """The config flow steps of appliance learning (mixed into the integration's config flow)."""

    def _energy_init(self) -> None:
        self._data: dict[str, Any] = {}
        self._options: dict[str, Any] = {}
        self._title = NAME

    async def async_step_energy(self, user_input=None):
        """Where the readings come from."""
        menu = []
        if takeover.candidates(self.hass):
            menu.append("energy_takeover")
        if self._han_meters():
            menu.append("energy_han")
        if hub_meters(self.hass):
            menu.append("energy_hub")
        menu.append("energy_entities")
        return self.async_show_menu(step_id="energy", menu_options=menu)

    async def async_step_energy_takeover(self, user_input=None):
        """Move an old Cozify HAN's appliance learning here: its options, database and entities."""
        found = {e.entry_id: e.title for e in takeover.candidates(self.hass)}
        if not found:
            return self.async_abort(reason="nothing_to_take_over")
        errors: dict[str, str] = {}
        if user_input is not None:
            old_id = user_input[TAKEOVER]
            result = await self._take_over(old_id, found, errors)
            if result is not None:
                return result
        return self.async_show_form(step_id="energy_takeover", errors=errors, data_schema=vol.Schema({
            vol.Required(TAKEOVER, default=next(iter(found))): _pick(found)}))

    async def _take_over(self, old_id: str, found: dict, errors: dict):
        """The entry that takes over an old Cozify HAN's learning, or None with the reason in errors."""
        old = self.hass.config_entries.async_get_entry(old_id)
        han = takeover.han_for(self.hass, old_id)
        if old is None or old_id not in found:
            errors["base"] = "nothing_to_take_over"
        elif takeover.still_learning(self.hass, old):
            errors["base"] = "han_still_learning"
        elif han is None:
            errors["base"] = "han_first"
        elif resolve(self.hass, {SOURCE: SOURCE_HAN, METER_ENTRY: han.entry_id}) is None:
            errors["base"] = "meter_missing"
        else:
            # the user's own choice goes before the same offer waiting among the discovered ones
            await self.async_set_unique_id(uid(SOURCE_HAN, han.entry_id), raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=han.title, options=takeover.options_from(old),
                data={KIND: KIND_ENERGY, SOURCE: SOURCE_HAN, METER_ENTRY: han.entry_id, TAKEOVER: old_id})
        return None

    async def async_step_integration_discovery(self, discovery_info):
        """An old Cozify HAN that learned appliances was imported: offer to take its learning over."""
        old_id = discovery_info.get(TAKEOVER)
        old = self.hass.config_entries.async_get_entry(old_id or "")
        han = takeover.han_for(self.hass, old_id or "")
        if old is None or han is None:
            return self.async_abort(reason="nothing_to_take_over")
        await self.async_set_unique_id(uid(SOURCE_HAN, han.entry_id))
        self._abort_if_unique_id_configured()
        self._learning_from = old_id
        self.context["title_placeholders"] = {"name": han.title}
        return await self.async_step_learning_confirm()

    async def async_step_learning_confirm(self, user_input=None):
        """Ask once before the learning moves."""
        errors: dict[str, str] = {}
        found = {e.entry_id: e.title for e in takeover.candidates(self.hass)}
        if user_input is not None:
            result = await self._take_over(self._learning_from, found, errors)
            if result is not None:
                return result
        old = self.hass.config_entries.async_get_entry(self._learning_from)
        return self.async_show_form(step_id="learning_confirm", errors=errors, data_schema=vol.Schema({}),
                                    description_placeholders={"name": old.title if old else ""})

    def _han_meters(self) -> dict[str, str]:
        """Cozify HAN entries to pick as the meter. One whose old entry's learning waits to be taken over is
        offered only by the take-over step: picked here, what it learned would be left behind for good."""
        waiting = {han.entry_id for e in takeover.candidates(self.hass) if (han := takeover.han_for(self.hass, e.entry_id))}
        return {e.entry_id: e.title for e in han_entries(self.hass) if e.entry_id not in waiting}

    async def async_step_energy_han(self, user_input=None):
        """A Cozify HAN: its readings are found by themselves."""
        found = self._han_meters()
        errors: dict[str, str] = {}
        if user_input is not None:
            han_id = user_input[METER_ENTRY]
            data = {KIND: KIND_ENERGY, SOURCE: SOURCE_HAN, METER_ENTRY: han_id}
            if resolve(self.hass, data) is None:
                errors["base"] = "meter_missing"
            else:
                await self.async_set_unique_id(uid(SOURCE_HAN, han_id))
                self._abort_if_unique_id_configured()
                self._data, self._title = data, found.get(han_id, NAME)
                return await self.async_step_home()
        return self.async_show_form(step_id="energy_han", errors=errors, data_schema=vol.Schema({
            vol.Required(METER_ENTRY, default=next(iter(found), None)): _pick(found)}))

    async def async_step_energy_hub(self, user_input=None):
        """A meter behind a Cozify HUB: pick the device, optionally the price."""
        found = {hub_choice(*key): name for key, name in hub_meters(self.hass).items()}
        errors: dict[str, str] = {}
        if user_input is not None:
            entry_id, _, device_id = str(user_input[METER_DEVICE]).partition(":")
            data = {KIND: KIND_ENERGY, SOURCE: SOURCE_HUB, METER_ENTRY: entry_id, METER_DEVICE: device_id,
                    PRICE: user_input.get(PRICE) or None}
            if resolve(self.hass, data) is None:
                errors["base"] = "meter_missing"
            elif data[PRICE] and not price_ok(self.hass, data[PRICE]):
                errors[PRICE] = "not_price"
            else:
                await self.async_set_unique_id(uid(SOURCE_HUB, device_id))
                self._abort_if_unique_id_configured()
                self._data, self._title = data, found.get(user_input[METER_DEVICE], NAME)
                return await self.async_step_home()
        return self.async_show_form(step_id="energy_hub", errors=errors, data_schema=vol.Schema({
            vol.Required(METER_DEVICE, default=next(iter(found), None)): _pick(found),
            vol.Optional(PRICE): _sensor()}))

    async def async_step_energy_entities(self, user_input=None):
        """Any meter: its power sensors per phase (or one total), and optionally export, reactive,
        total power, the energy counter and the price."""
        errors: dict[str, str] = {}
        defaults: dict = {}
        if user_input is not None:
            data = entities_from(user_input)
            errors = validate_entities(self.hass, data)
            if not errors:
                await self.async_set_unique_id(uid(SOURCE_ENTITIES, data[POWER][0]))
                self._abort_if_unique_id_configured()
                self._data, self._title = data, NAME
                return await self.async_step_home()
            defaults = data
        return self.async_show_form(step_id="energy_entities", errors=errors, data_schema=entities_schema(defaults))

    async def async_step_home(self, user_input=None):
        """The home: heating and the big appliances (optional, can be changed later under Configure)."""
        from .household import HAVE, HEATING, MODELS
        if user_input is not None:
            if user_input.get(HEATING) or user_input.get(HAVE):
                self._options.update({HEATING: user_input.get(HEATING), HAVE: user_input.get(HAVE) or [], MODELS: {}})
            if user_input.get(HAVE):
                return await self.async_step_household_models()
            return await self.async_step_more()
        return self.async_show_form(step_id="home", data_schema=vol.Schema(_household_fields({})))

    async def async_step_household_models(self, user_input=None):
        from .household import HAVE, MODELS
        have = self._options[HAVE]
        if user_input is not None:
            self._options[MODELS] = _models_from(have, user_input)
            return await self.async_step_more()
        return self.async_show_form(step_id="household_models", data_schema=vol.Schema(_model_fields(have, {})))

    async def async_step_more(self, user_input=None):
        """The last page of the guide: what else there is, and where."""
        if user_input is not None:
            return self.async_create_entry(title=self._title, data=self._data,
                                           options={ENTITY_NAMES: NAMES_ENGLISH, **self._options, "setup_done": True})
        return self.async_show_form(step_id="more", data_schema=vol.Schema({}))

    async def async_step_energy_reconfigure(self, user_input=None):
        """Change the meter's entities (any meter) or the price (every meter)."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if entry.data.get(SOURCE) == SOURCE_ENTITIES:
            defaults = dict(entry.data)
            if user_input is not None:
                data = entities_from(user_input)
                errors = validate_entities(self.hass, data)
                if not errors:
                    return self.async_update_reload_and_abort(
                        entry, unique_id=uid(SOURCE_ENTITIES, data[POWER][0]), data={**entry.data, **data})
                defaults = data
            return self.async_show_form(step_id="energy_reconfigure", errors=errors,
                                        data_schema=entities_schema(defaults))
        if user_input is not None:
            price = user_input.get(PRICE) or None
            if price and not price_ok(self.hass, price):
                errors[PRICE] = "not_price"
            else:
                return self.async_update_reload_and_abort(entry, data={**entry.data, PRICE: price})
        return self.async_show_form(step_id="reconfigure_price", errors=errors, data_schema=vol.Schema({
            vol.Optional(PRICE, description=_suggest(entry.data.get(PRICE))): _sensor()}))

    async def async_step_reconfigure_price(self, user_input=None):
        return await self.async_step_energy_reconfigure(user_input)


class EnergyOptionsFlow(config_entries.OptionsFlow):
    """Changing what the learning knows and uses."""

    async def async_step_init(self, user_input=None):
        from .report import PROBLEM_REPORT
        return self.async_show_menu(step_id="init", menu_options=[
            "describe", "house", "household", "learning", "names", *(["report"] if PROBLEM_REPORT else [])])

    def _save(self, user_input):
        # each step changes its own settings and keeps the others
        return self.async_create_entry(title="", data={**self.config_entry.options, **user_input})

    def _text(self):
        return selector.TextSelector(selector.TextSelectorConfig(
            type=selector.TextSelectorType.TEXT, autocomplete="off"))

    async def async_step_names(self, user_input=None):
        """Entity names: English (the default) or the language of Home Assistant. The ids are English either way."""
        if user_input is not None:
            return self._save({ENTITY_NAMES: user_input[ENTITY_NAMES]})
        return self.async_show_form(step_id="names", data_schema=vol.Schema({
            vol.Required(ENTITY_NAMES, default=self.config_entry.options.get(ENTITY_NAMES, NAMES_ENGLISH)):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[NAMES_ENGLISH, NAMES_LANGUAGE], translation_key=ENTITY_NAMES,
                    mode=selector.SelectSelectorMode.LIST))}))

    async def async_step_report(self, user_input=None):
        """Report a problem: what it is about and what happened, in the user's own words."""
        from . import report

        if user_input is not None:
            self._report = await report.async_build(
                self.hass, self.config_entry, user_input["report_area"], user_input["report_when"],
                user_input.get("report_text") or "", bool(user_input.get("report_names", True)))
            return await self.async_step_report_send()
        pick = lambda key, values: selector.SelectSelector(selector.SelectSelectorConfig(  # noqa: E731
            options=list(values), translation_key=key, mode=selector.SelectSelectorMode.DROPDOWN))
        return self.async_show_form(step_id="report", data_schema=vol.Schema({
            vol.Required("report_area", default="appliances"): pick("report_area", report.AREAS),
            vol.Required("report_when", default="day"): pick("report_when", report.WHENS),
            vol.Optional("report_text"): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            vol.Optional("report_names", default=True): selector.BooleanSelector(),
        }), description_placeholders={"address": report.SUPPORT})

    async def async_step_report_send(self, user_input=None):
        """The finished mail and the file. Nothing is sent from here: the user's mail app does it."""
        from . import report

        if user_input is not None:      # nothing changed: closing must not reload the integration
            return self.async_create_entry(title="", data=dict(self.config_entry.options))
        made = self._report
        return self.async_show_form(step_id="report_fits", data_schema=vol.Schema({}),
                                    description_placeholders={"mailto": made["mailto"], "file": made["file_url"],
                                                              "address": report.SUPPORT, "subject": made["subject"]})

    async_step_report_fits = async_step_report_send

    async def async_step_house(self, user_input=None):
        """What this place is called, and which rooms its meter measures."""
        from .houses import AREAS, EXCLUDE, suggest_areas

        entry = self.config_entry
        if user_input is not None:
            name = (user_input.get("house_name") or "").strip()
            if name and name != entry.title:
                self.hass.config_entries.async_update_entry(entry, title=name)
            options = {k: v for k, v in entry.options.items() if k != EXCLUDE}   # replaced by the rooms chosen here
            return self.async_create_entry(title="", data={
                **options, AREAS: user_input.get(AREAS) or [], "test_device": bool(user_input.get("test_device"))})
        return self.async_show_form(step_id="house", data_schema=vol.Schema({
            vol.Optional("house_name", default=entry.title): self._text(),
            vol.Optional(AREAS, default=suggest_areas(self.hass, entry)):
                selector.AreaSelector(selector.AreaSelectorConfig(multiple=True)),
            vol.Optional("test_device", default=bool(entry.options.get("test_device"))): selector.BooleanSelector(),
        }))

    async def async_step_describe(self, user_input=None):
        """Tell about an appliance in your own words: what it is, how and when it is used, brand and model."""
        from .describe import DESCRIBED

        saved = [dict(d) for d in self.config_entry.options.get(DESCRIBED) or []]
        if user_input is not None:
            name = (user_input.get("appliance_name") or "").strip()
            text = (user_input.get("appliance_text") or "").strip()
            model = (user_input.get("appliance_model") or "").strip()
            if name:
                saved = [d for d in saved if (d.get("name") or "").strip().lower() != name.lower()]
                if text or model:           # nothing but the name removes the appliance
                    item = {"name": name, "model": model, "text": text}
                    # the words go to the user's own AI Task only when one is picked under Devices that help
                    got = await async_understand(self.hass, self.config_entry.options.get(AI_ENTITY), name, model, text)
                    if got:
                        item["ai"] = got        # what the AI Task made of the words (checked)
                    saved.append(item)
            return self._save({DESCRIBED: saved})
        listed = "\n".join(
            f"- **{d['name']}**" + (f" ({d['model']})" if d.get("model") else "") + (f": {d['text']}" if d.get("text") else "")
            for d in saved) or "–"
        return self.async_show_form(step_id="describe", description_placeholders={"list": listed},
                                    data_schema=vol.Schema({
            vol.Optional("appliance_name"): self._text(),
            vol.Optional("appliance_model"): self._text(),
            vol.Optional("appliance_text"): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
        }))

    async def async_step_household(self, user_input=None):
        """How the home is heated and which big appliances it has, so nothing else is guessed."""
        from .household import HAVE, HEATING, MODELS

        if user_input is not None:
            self._household = {HEATING: user_input.get(HEATING), HAVE: user_input.get(HAVE) or []}
            if self._household[HAVE]:
                return await self.async_step_household_models()
            return self._save({**self._household, MODELS: {}})
        return self.async_show_form(step_id="household",
                                    data_schema=vol.Schema(_household_fields(self.config_entry.options)))

    async def async_step_household_models(self, user_input=None):
        """Brand and model of what the home has (optional): a known model gets an exact starting point,
        an unknown one can be added to the shared list from what is learned here."""
        from .household import HAVE, MODELS

        have = self._household[HAVE]
        if user_input is not None:
            return self._save({**self._household, MODELS: _models_from(have, user_input)})
        return self.async_show_form(step_id="household_models", data_schema=vol.Schema(
            _model_fields(have, self.config_entry.options.get(MODELS) or {})))

    async def async_step_learning(self, user_input=None):
        """Which devices around the house help the learning, and which are left out."""
        if user_input is not None:
            return self._save({AI_ENTITY: "", **user_input})        # a cleared AI Task field is off
        opts = self.config_entry.options
        many = selector.EntitySelector(selector.EntitySelectorConfig(multiple=True))
        return self.async_show_form(step_id="learning", data_schema=vol.Schema({
            vol.Optional("appliance_mask_entities", default=opts.get("appliance_mask_entities", [])): many,
            vol.Optional("appliance_context_entities", default=opts.get("appliance_context_entities", [])): many,
            vol.Optional("appliance_auto_hints", default=opts.get("appliance_auto_hints", True)): bool,
            vol.Optional("appliance_exclude_entities", default=opts.get("appliance_exclude_entities", [])): many,
            vol.Optional(SHARED_LIBRARY, default=opts.get(SHARED_LIBRARY, False)): bool,
            vol.Optional(AI_ENTITY, description={"suggested_value": opts.get(AI_ENTITY) or None}):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="ai_task")),
        }))
