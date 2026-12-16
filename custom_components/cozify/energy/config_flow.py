"""Appliance learning of another meter's power sensors (a Cozify HAN and the meters behind a Cozify HUB learn by
themselves, learning.py), and the options of every meter's learning.

The steps are part of the integration's one config flow (../config_flow.py), which mixes EnergyFlow in; the
options steps are LearningOptions, mixed into the options flow of each kind.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from .ai import AI_ENTITY, async_understand
from .questions import ASK_PHONE
from .const import ENERGY, ENTITY_NAMES, EXPORT, KIND, KIND_ENERGY, NAME, NAMES_ENGLISH, NAMES_LANGUAGE, POWER, PRICE
from .const import REACTIVE, SOURCE, SOURCE_ENTITIES, TOTAL_POWER
from .library_sync import SHARED_LIBRARY
from .source import ENERGY_UNITS, POWER_UNITS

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


class EnergyFlow:
    """The config flow steps of appliance learning (mixed into the integration's config flow)."""

    def _energy_init(self) -> None:
        self._data: dict[str, Any] = {}
        self._options: dict[str, Any] = {}
        self._title = NAME

    async def async_step_energy(self, user_input=None):
        """Appliance learning of another meter: its power sensors."""
        return await self.async_step_energy_entities(user_input)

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
        """Change the meter's entities."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        defaults = dict(entry.data)
        if user_input is not None:
            data = entities_from(user_input)
            errors = validate_entities(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, unique_id=uid(SOURCE_ENTITIES, data[POWER][0]), data={**entry.data, **data})
            defaults = data
        return self.async_show_form(step_id="energy_reconfigure", errors=errors, data_schema=entities_schema(defaults))


class LearningOptions:
    """The options of one meter's appliance learning (learning.Learning), mixed into the options flow of each
    kind: the flow says which learning (`_learning`), and these steps change only that learning's options."""

    _chosen = None      # the learning these steps change (learning.Learning)

    def _learning(self):
        """The running learning of the chosen meter (its readings, appliances and events, for a problem
        report); the wrapper made here only when it is not set up."""
        from .learning import get

        chosen = self._chosen
        return (get(self.hass, chosen.key) if chosen is not None else None) or chosen

    def _lopts(self) -> dict:
        return self._learning().options

    def _learning_menu(self, step_id: str):
        from .report import PROBLEM_REPORT
        # the names of a Cozify HAN's or HUB's learning entities follow that entry's own names option
        names = ["names"] if self._learning().host.data.get(KIND) == KIND_ENERGY else []
        return self.async_show_menu(step_id=step_id, menu_options=[
            "learning_role", "describe", "house", "household", "learning", *names,
            *(["report"] if PROBLEM_REPORT else [])])

    def _save(self, user_input):
        # each step changes its own settings and keeps the others (and the host entry's own options)
        return self.async_create_entry(title="", data=self._learning().host_options(user_input))

    async def async_step_learning_role(self, user_input=None):
        """On or off, and what the meter measures: the whole connection (the main meter), a group circuit
        (subtracted from the main meter) or the whole connection again (compared with the main meter)."""
        from .learning import ENABLED, ROLE, ROLE_MAIN, ROLES, async_set_role, role_of

        learning = self._learning()
        errors: dict[str, str] = {}
        role = role_of(self.hass, learning.key)
        if user_input is not None:
            if role == ROLE_MAIN and user_input[ROLE] != ROLE_MAIN:
                # there is always one main meter: another meter is made the main meter instead
                errors[ROLE] = "main_needed"
                role = user_input[ROLE]
            else:
                options = async_set_role(self.hass, learning, user_input[ROLE])
                return self.async_create_entry(title="", data=learning.host_options(
                    {ENABLED: bool(user_input.get(ENABLED, True))}, options))
        return self.async_show_form(step_id="learning_role", errors=errors, data_schema=vol.Schema({
            vol.Optional(ENABLED, default=learning.enabled): selector.BooleanSelector(),
            vol.Required(ROLE, default=role): selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(ROLES), translation_key=ROLE,
                                              mode=selector.SelectSelectorMode.LIST)),
        }), description_placeholders={"meter": learning.title})

    def _text(self):
        return selector.TextSelector(selector.TextSelectorConfig(
            type=selector.TextSelectorType.TEXT, autocomplete="off"))

    async def async_step_names(self, user_input=None):
        """Entity names: English (the default) or the language of Home Assistant. The ids are English either way."""
        if user_input is not None:
            return self._save({ENTITY_NAMES: user_input[ENTITY_NAMES]})
        return self.async_show_form(step_id="names", data_schema=vol.Schema({
            vol.Required(ENTITY_NAMES, default=self._lopts().get(ENTITY_NAMES, NAMES_ENGLISH)):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[NAMES_ENGLISH, NAMES_LANGUAGE], translation_key=ENTITY_NAMES,
                    mode=selector.SelectSelectorMode.LIST))}))

    async def async_step_report(self, user_input=None):
        """Report a problem: what it is about and what happened, in the user's own words."""
        from . import report

        if user_input is not None:
            self._report = await report.async_build(
                self.hass, self._learning(), user_input["report_area"], user_input["report_when"],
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

        learning = self._learning()
        own_entry = learning.host.data.get(KIND) == KIND_ENERGY     # an entry of its own has a name of its own
        if user_input is not None:
            name = (user_input.get("house_name") or "").strip()
            if own_entry and name and name != learning.host.title:
                self.hass.config_entries.async_update_entry(learning.host, title=name)
            return self._save({EXCLUDE: None,     # replaced by the rooms chosen here
                               AREAS: user_input.get(AREAS) or [], "test_device": bool(user_input.get("test_device"))})
        return self.async_show_form(step_id="house", data_schema=vol.Schema({
            **({vol.Optional("house_name", default=learning.host.title): self._text()} if own_entry else {}),
            vol.Optional(AREAS, default=suggest_areas(self.hass, learning)):
                selector.AreaSelector(selector.AreaSelectorConfig(multiple=True)),
            vol.Optional("test_device", default=bool(self._lopts().get("test_device"))): selector.BooleanSelector(),
        }))

    async def async_step_describe(self, user_input=None):
        """Tell about an appliance in your own words: what it is, how and when it is used, brand and model."""
        from .describe import DESCRIBED

        saved = [dict(d) for d in self._lopts().get(DESCRIBED) or []]
        if user_input is not None:
            name = (user_input.get("appliance_name") or "").strip()
            text = (user_input.get("appliance_text") or "").strip()
            model = (user_input.get("appliance_model") or "").strip()
            if name:
                saved = [d for d in saved if (d.get("name") or "").strip().lower() != name.lower()]
                if text or model:           # nothing but the name removes the appliance
                    item = {"name": name, "model": model, "text": text}
                    # the words go to the user's own AI Task only when one is picked under Devices that help
                    got = await async_understand(self.hass, self._lopts().get(AI_ENTITY), name, model, text)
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
                                    data_schema=vol.Schema(_household_fields(self._lopts())))

    async def async_step_household_models(self, user_input=None):
        """Brand and model of what the home has (optional): a known model gets an exact starting point,
        an unknown one can be added to the shared list from what is learned here."""
        from .household import HAVE, MODELS

        have = self._household[HAVE]
        if user_input is not None:
            return self._save({**self._household, MODELS: _models_from(have, user_input)})
        return self.async_show_form(step_id="household_models", data_schema=vol.Schema(
            _model_fields(have, self._lopts().get(MODELS) or {})))

    async def async_step_learning(self, user_input=None):
        """Which devices around the house help the learning, and which are left out."""
        if user_input is not None:
            return self._save({AI_ENTITY: "", ASK_PHONE: "", **user_input})        # a cleared field is off
        opts = self._lopts()
        phones = sorted({n for n in self.hass.services.async_services_for_domain("notify") if n.startswith("mobile_app_")}
                        | ({opts[ASK_PHONE]} if opts.get(ASK_PHONE) else set()))
        many = selector.EntitySelector(selector.EntitySelectorConfig(multiple=True))
        return self.async_show_form(step_id="learning", data_schema=vol.Schema({
            vol.Optional("appliance_mask_entities", default=opts.get("appliance_mask_entities", [])): many,
            vol.Optional("appliance_context_entities", default=opts.get("appliance_context_entities", [])): many,
            vol.Optional("appliance_auto_hints", default=opts.get("appliance_auto_hints", True)): bool,
            vol.Optional("appliance_exclude_entities", default=opts.get("appliance_exclude_entities", [])): many,
            vol.Optional(SHARED_LIBRARY, default=opts.get(SHARED_LIBRARY, False)): bool,
            vol.Optional(AI_ENTITY, description={"suggested_value": opts.get(AI_ENTITY) or None}):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="ai_task")),
            vol.Optional(ASK_PHONE, description={"suggested_value": opts.get(ASK_PHONE) or None}):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=phones, mode=selector.SelectSelectorMode.DROPDOWN)),
        }))


class EnergyOptionsFlow(LearningOptions, config_entries.OptionsFlow):
    """The options of an appliance learning entry of another meter's sensors."""

    async def async_step_init(self, user_input=None):
        from .learning import energy_learning
        self._chosen = energy_learning(self.config_entry)
        return self._learning_menu("init")
