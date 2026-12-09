"""Adding a Cozify HAN: found automatically (mDNS / DHCP), or added by IP address; and its options.

The steps are part of the integration's one config flow (../config_flow.py), which mixes HanFlow in.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import math

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .pricing import DEFAULTS as PRICE_DEFAULTS, parse_day_month
from .const import DEFAULT_INTERVAL, DEFAULT_PREFER_SSE, ENTITY_NAMES, KIND, KIND_HAN, NAMES_ENGLISH, NAMES_LANGUAGE
from .identity import async_find_legacy_entry, unique_id_from_info

_LOGGER = logging.getLogger(__name__)

# Default


DECIMAL_KEYS = ("price_margin", "fee_energy_month", "transfer_price", "transfer_price_other",
                "electricity_tax", "fee_transfer_month", "price_low", "price_high")


def parse_decimal(value):
    """Read a number typed with either a decimal comma or a decimal point."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        try:
            number = float(str(value).strip().replace(" ", "").replace(",", "."))
        except ValueError:
            return None
    return number if math.isfinite(number) else None     # "nan", "inf" and "1e999" are not amounts


def format_decimal(value) -> str:
    """Show a number without a trailing .0 (7.0 -> 7, 2.5 -> 2.5)."""
    number = float(value)
    return str(int(number)) if number == int(number) else str(number)


class CannotConnect(Exception):
    """The HAN did not answer on /han."""


async def async_fetch_han_info(hass: HomeAssistant, host: str) -> dict[str, Any]:
    """Read /han, which also proves that the address is a Cozify HAN."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(5):
            resp = await session.get(f"http://{host}/han", ssl=False)
            if resp.status != 200:
                raise CannotConnect(f"HTTP {resp.status}")
            info = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise CannotConnect(str(err)) from err
    if not isinstance(info, dict):
        raise CannotConnect("unexpected answer")
    return info


def han_title(info: dict[str, Any] | None) -> str:
    """A Cozify HAN's name: the device, not its address. "Cozify HAN <serial>" when the HAN tells its serial."""
    serial = str((info or {}).get("serial") or "").strip()
    return f"Cozify HAN {serial}" if serial else "Cozify HAN"


from ..energy.config_flow import LearningOptions  # noqa: E402 - after han_title, which energy imports nothing of


class HanFlow:
    """The config flow steps of a Cozify HAN (mixed into the integration's config flow)."""

    _host: str | None = None
    _name: str | None = None
    _title: str = "Cozify HAN"

    async def async_step_han(self, user_input=None):
        """Ask the user for the IP address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                info = await async_fetch_han_info(self.hass, host)
            except CannotConnect:
                errors["base"] = "han_cannot_connect"
            else:
                if not (uid := unique_id_from_info(info)):
                    errors["base"] = "no_identity"      # as in discovery: never an entry without an identity
                else:
                    await self.async_set_unique_id(uid)
                    self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                    if self._async_update_legacy_entry(info, host):
                        return self.async_abort(reason="already_configured")
                    name = (user_input.get("name") or "").strip()
                    return self._create_han(name or han_title(info), host)

        return self.async_show_form(
            step_id="han",
            data_schema=vol.Schema({vol.Required(CONF_HOST): str, vol.Optional("name"): str}),
            errors=errors,
        )

    def _create_han(self, title: str, host: str):
        return self.async_create_entry(title=title, data={KIND: KIND_HAN, CONF_HOST: host},
                                         options={ENTITY_NAMES: NAMES_ENGLISH})

    async def _async_han_zeroconf(self, discovery_info):
        """Found over mDNS (the HAN announces itself as Cozify-HAN-*, vendor=Cozify, model=HAN).

        The integration's config flow (../config_flow.py) sends a HAN's announcement here."""
        name = discovery_info.name.split(".")[0] or discovery_info.hostname.split(".")[0]
        return await self._async_discovered(discovery_info.host, name)

    async def async_step_dhcp(self, discovery_info):
        """Seen on the network by its DHCP host name (cozify-han-*)."""
        return await self._async_discovered(discovery_info.ip, discovery_info.hostname)

    async def _async_discovered(self, host: str, name: str):
        try:
            info = await async_fetch_han_info(self.hass, host)
        except CannotConnect:
            return self.async_abort(reason="han_cannot_connect")
        # The identity is the uuid in the HAN's own answer, never the mDNS or DHCP name
        if not (uid := unique_id_from_info(info)):
            return self.async_abort(reason="no_identity")
        await self.async_set_unique_id(uid)
        # Already added: follow a changed IP address instead of asking again.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        if self._async_update_legacy_entry(info, host):
            return self.async_abort(reason="already_configured")
        self._host = host
        self._title = han_title(info)
        self._name = info.get("hostname") or name
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_discovery_confirm()

    @callback
    def _async_update_legacy_entry(self, info: dict[str, Any], host: str) -> bool:
        """An entry an earlier version made for this HAN (unique id = serial or MAC, or none before 1.4.0):
        give it the uuid and the current address instead of adding the HAN again. The device moves to the
        uuid when the entry is next set up."""
        # as _abort_if_unique_id_configured: an ignored HAN stays ignored when discovered, not when added by hand
        entry = async_find_legacy_entry(self.hass, info, host,
                                        include_ignore=self.source != config_entries.SOURCE_USER)
        if entry is None:
            return False
        updates: dict[str, Any] = {}
        uid = unique_id_from_info(info)
        # an entry in use gets the uuid with its device, at its next setup, so a refused move changes nothing;
        # an ignored one is never set up, so it takes the uuid now
        if uid and entry.unique_id != uid and entry.source == config_entries.SOURCE_IGNORE:
            updates["unique_id"] = uid
        if entry.source != config_entries.SOURCE_IGNORE and entry.data.get(CONF_HOST) != host:
            updates["data"] = {**entry.data, CONF_HOST: host}
        if updates:
            self.hass.config_entries.async_update_entry(entry, **updates)
        state = config_entries.ConfigEntryState
        if ("data" in updates and entry.state in (state.LOADED, state.SETUP_RETRY)) or (
                self.source != config_entries.SOURCE_USER and entry.state is state.SETUP_RETRY):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)      # found, so it answers now
        return True

    async def async_step_discovery_confirm(self, user_input=None):
        """Ask once before adding a discovered HAN."""
        if user_input is not None:
            name = (user_input.get("name") or "").strip()
            return self._create_han(name or self._title, self._host)
        return self.async_show_form(
            step_id="discovery_confirm", data_schema=vol.Schema({vol.Optional("name"): str}),
            description_placeholders={"name": self._name, "host": self._host},
        )


    async def async_step_han_reconfigure(self, user_input=None):
        """A new address for the same HAN: the HAN that answers there must be the entry's own."""
        from .identity import is_another_han

        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                info = await async_fetch_han_info(self.hass, host)
            except CannotConnect:
                errors["base"] = "han_cannot_connect"
            else:
                if not unique_id_from_info(info):
                    errors["base"] = "no_identity"
                elif is_another_han(self.hass, entry, info):
                    errors["base"] = "another_han"
                else:
                    return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
        return self.async_show_form(step_id="han_reconfigure", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_HOST, default=entry.data.get(CONF_HOST, "")): str}))


class HanOptionsFlow(LearningOptions, config_entries.OptionsFlow):
    """Changing the HAN's options, and those of its appliance learning (LearningOptions)."""

    def __init__(self) -> None:
        """Start the options flow."""
        super().__init__()
        self._price: dict = {}

    async def async_step_init(self, user_input=None):
        """Choose what to change: the integration itself, or price and tariffs."""
        from .report import PROBLEM_REPORT
        return self.async_show_menu(step_id="init", menu_options=[
            "general", "pricing", "alarms", "learning_menu", "dashboard", *(["han_report"] if PROBLEM_REPORT else [])])

    async def async_step_dashboard(self, user_input=None):
        """How to add the dashboard: nothing to set, the text says where."""
        if user_input is not None:
            return self.async_create_entry(title="", data=dict(self.config_entry.options))
        return self.async_show_form(step_id="dashboard", data_schema=vol.Schema({}))

    async def async_step_alarms(self, user_input=None):
        """The limits of the fuse and effect tariff alarms. They live in the alarms' own storage, so nothing reloads."""
        alarms = getattr(getattr(self.config_entry, "runtime_data", None), "alarms", None)
        if alarms is None:
            return self.async_abort(reason="alarms_not_ready")
        if user_input is not None:
            alarms.set_option("warn_pct", float(user_input["warn_pct"]))
            alarms.set_option("effect_limit_w", float(user_input["effect_limit"]) * 1000.0)
            alarms.set_option("periods", float(user_input["periods"]))
            return self.async_create_entry(title="", data=dict(self.config_entry.options))
        box = lambda low, high, step, unit: selector.NumberSelector(selector.NumberSelectorConfig(  # noqa: E731
            min=low, max=high, step=step, unit_of_measurement=unit, mode=selector.NumberSelectorMode.BOX))
        current = alarms.alarms
        return self.async_show_form(step_id="alarms", data_schema=vol.Schema({
            vol.Optional("warn_pct", default=round(current.warn_pct)): box(50, 99, 1, "%"),
            vol.Optional("effect_limit", default=round(current.effect_limit_w / 1000.0, 1)): box(0, 50, 0.1, "kW"),
            vol.Optional("periods", default=round(current.periods)): box(1, 8, 1, "x 15 min"),
        }))

    async def async_step_learning_menu(self, user_input=None):
        """The appliance learning of this HAN."""
        from ..energy.learning import han_learning
        self._chosen = han_learning(self.config_entry)
        return self._learning_menu("learning_menu")

    async def async_step_han_report(self, user_input=None):
        """Report a problem: what it is about and what happened, in the user's own words."""
        from . import report

        if user_input is not None:
            self._report = await report.async_build(
                self.hass, self.config_entry, user_input["report_area"], user_input["report_when"],
                user_input.get("report_text") or "")
            return await self.async_step_report_send()
        pick = lambda key, values: selector.SelectSelector(selector.SelectSelectorConfig(  # noqa: E731
            options=list(values), translation_key=key, mode=selector.SelectSelectorMode.DROPDOWN))
        return self.async_show_form(step_id="han_report", data_schema=vol.Schema({
            vol.Required("report_area", default="values"): pick("han_report_area", report.AREAS),
            vol.Required("report_when", default="day"): pick("report_when", report.WHENS),
            vol.Optional("report_text"): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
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

    def _save(self, user_input):
        # each step changes its own settings and keeps the others
        return self.async_create_entry(title="", data={**self.config_entry.options, **user_input})

    # Price and tariffs run as a few short steps: the amounts, then the kind of transfer tariff
    # (a menu), then only the fields that kind needs, then the limits for the dashboard.

    def _text(self):
        return selector.TextSelector(selector.TextSelectorConfig(
            type=selector.TextSelectorType.TEXT, autocomplete="off"))

    def _hour(self):
        return selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=24, step=1, mode=selector.NumberSelectorMode.BOX))

    def _current(self, key):
        """What the field shows: the value being edited, else the saved one, else the default."""
        value = self._price.get(key, self.config_entry.options.get(key, PRICE_DEFAULTS[key]))
        return value if isinstance(value, str) else format_decimal(value) if key in DECIMAL_KEYS else value

    def _read(self, user_input, extra_checks=None):
        """Decimals typed with comma or point; returns (values, errors)."""
        values, errors = dict(user_input), {}
        for key in DECIMAL_KEYS:
            if key in values:
                number = parse_decimal(values[key])
                if number is None or number < 0:
                    errors[key] = "invalid_number"
                else:
                    values[key] = number
        for key in ("transfer_winter_start", "transfer_winter_end"):
            if key in values:
                try:
                    parse_day_month(values[key])
                except (ValueError, TypeError):
                    errors[key] = "invalid_date"
        return values, errors

    async def async_step_pricing(self, user_input=None):
        """Margin, tax and monthly fees: what the HAN's price does not include."""
        if user_input is None:
            self._price = {}
        errors = {}
        if user_input is not None:
            values, errors = self._read(user_input)
            if not errors:
                self._price.update(values)
                return await self.async_step_tariff()
        return self.async_show_form(step_id="pricing", errors=errors, data_schema=vol.Schema({
            vol.Optional("price_margin", default=self._current("price_margin")): self._text(),
            vol.Optional("fee_energy_month", default=self._current("fee_energy_month")): self._text(),
            vol.Optional("electricity_tax", default=self._current("electricity_tax")): self._text(),
            vol.Optional("fee_transfer_month", default=self._current("fee_transfer_month")): self._text(),
        }))

    async def async_step_tariff(self, user_input=None):
        """Which kind of transfer tariff: each choice asks only for what it needs."""
        return self.async_show_menu(step_id="tariff", menu_options=["tariff_flat", "tariff_day_night", "tariff_season"])

    async def _tariff(self, step_id, kind, keys, user_input):
        errors = {}
        if user_input is not None:
            values, errors = self._read(user_input)
            if not errors:
                self._price.update(values, transfer_type=kind)
                if kind == "flat":
                    self._price["transfer_price_other"] = 0.0
                return await self.async_step_limits()
        fields = {}
        for key in keys:
            kind_of = self._hour() if key in ("transfer_day_start", "transfer_day_end") else self._text()
            fields[vol.Optional(key, default=self._current(key))] = kind_of
        return self.async_show_form(step_id=step_id, errors=errors, data_schema=vol.Schema(fields))

    async def async_step_tariff_flat(self, user_input=None):
        return await self._tariff("tariff_flat", "flat", ("transfer_price",), user_input)

    async def async_step_tariff_day_night(self, user_input=None):
        return await self._tariff("tariff_day_night", "day_night", (
            "transfer_price", "transfer_price_other", "transfer_day_start", "transfer_day_end"), user_input)

    async def async_step_tariff_season(self, user_input=None):
        return await self._tariff("tariff_season", "season", (
            "transfer_price", "transfer_price_other", "transfer_day_start", "transfer_day_end",
            "transfer_winter_start", "transfer_winter_end"), user_input)

    async def async_step_limits(self, user_input=None):
        """Cheap hours and the price colours of the dashboard."""
        errors = {}
        if user_input is not None:
            values, errors = self._read(user_input)
            if not errors and values["price_low"] >= values["price_high"]:
                errors["price_high"] = "low_not_below_high"
            if not errors:
                self._price.update(values)
                return self._save(self._price)
        return self.async_show_form(step_id="limits", errors=errors, data_schema=vol.Schema({
            vol.Optional("cheap_hours", default=self._current("cheap_hours")): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=23, step=1, mode=selector.NumberSelectorMode.BOX)),
            vol.Optional("price_low", default=self._current("price_low")): self._text(),
            vol.Optional("price_high", default=self._current("price_high")): self._text(),
        }))

    async def async_step_general(self, user_input=None):
        """Update interval, live stream and entity names."""
        if user_input is not None:
            return self._save(user_input)

        opts = self.config_entry.options
        current_interval = opts.get("update_interval", DEFAULT_INTERVAL)

        return self.async_show_form(
            step_id="general",
            data_schema=vol.Schema({
                vol.Optional(
                    "update_interval",
                    default=current_interval
                ): vol.All(vol.Coerce(int), vol.Range(min=5, max=60)),
                vol.Optional(
                    "prefer_sse",
                    default=opts.get("prefer_sse", DEFAULT_PREFER_SSE)
                ): bool,
                vol.Optional(
                    ENTITY_NAMES,
                    default=opts.get(ENTITY_NAMES, NAMES_ENGLISH)
                ): selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[NAMES_ENGLISH, NAMES_LANGUAGE], translation_key=ENTITY_NAMES,
                    mode=selector.SelectSelectorMode.LIST)),
            })
        )
