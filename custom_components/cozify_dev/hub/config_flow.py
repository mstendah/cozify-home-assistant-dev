"""Adding a Cozify HUB: the cloud sign-in and the hub on the local network.

The steps are part of the integration's one config flow (../config_flow.py), which mixes HubFlow in.
"""
from __future__ import annotations

from collections.abc import Mapping
from ipaddress import IPv4Address
import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_IGNORE,
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlowResult,
)
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers import selector
from homeassistant.helpers.selector import SelectOptionDict, SelectSelector, SelectSelectorConfig, SelectSelectorMode
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from ..energy.config_flow import LearningOptions
from .api import (
    CozifyHubApiError,
    token_expiry,
    CozifyHubAuth,
    CozifyHubAuthError,
    CozifyHubConnectionError,
    CozifyHubOffline,
    CozifyHubRemoteNotAllowed,
    CozifyHubRemoteRefused,
    hub_key_claims,
    hub_mac,
)
from .const import (
    API_ENVIRONMENT_PRODUCTION,
    CONF_API_ENVIRONMENT,
    CONF_CLOUD_TOKEN,
    CONF_CLOUD_URL,
    CONF_CONNECTION_MODE,
    CONF_EMAIL,
    CONF_HUB_HOST,
    CONF_HUB_ID,
    CONF_HUB_NAME,
    CONF_HUB_TOKEN,
    CONF_ENTITY_NAMES,
    CONF_HUB_VERSION,
    CONF_INVERT_COVERS,
    CONF_READ_ONLY,
    CONNECTION_MODE_CLOUD,
    CONNECTION_MODE_LOCAL,
    NAMES_ENGLISH,
    NAMES_LANGUAGE,
    KIND,
    KIND_HUB,
)
from .connection import async_use_local

_LOGGER = logging.getLogger(__name__)

DEFAULT_NAME = "Cozify HUB"
CONF_HUB_IP = "hub_ip"
CONF_ACCOUNT = "account"


class HubFlow:
    """The config flow steps of a Cozify HUB (mixed into the integration's config flow).

    1. With other hubs set up, the accounts they are signed in with are offered first (by e-mail; the token is never
       shown): one of them signs in with its stored token, without a code. Another account, or a stored token the
       cloud refuses, goes on with the e-mail. Otherwise: e-mail of the Cozify account; the cloud mails a one-time
       code.
    2. The code; the cloud returns the account's hub keys. Both cloud addresses are asked and their lists merged:
       each lists the hubs that talk to it, and the account and the sign-in are the same on both.
    3. The hubs on the account that are not set up yet (by hub id, the entry's unique id) are looked for on the local
       network: the cloud names candidate LAN addresses, and each is identified by the hub's local ``GET /hub``.
       With several hubs the user picks one; with one, it is used.
    4. A hub with no address found: the cloud relay is asked for the hub (``GET …/hub/remote/hub``). When it answers
       with the chosen hub, the user may use the remote connection through the Cozify cloud (a paid feature of the
       hub; the entry switches to local as soon as the hub is found on the network) or enter its local IP address.
       When the relay refuses (no remote use, the hub offline) or does not answer, the address is asked for, saying
       why.

    Before a local entry is made, the hub's local ``GET /hub`` must answer with the chosen hub's id; before a remote
    one, the relay must.

    Found on the network, over mDNS (``_cozify._tcp``) or DHCP (a host name starting with ``Cozify`` and the
    vendor's MAC prefix), the hub is identified by its local ``GET /hub`` first, so both paths make one discovery
    per hub (its id is the flow's unique id), and steps 1–2 follow with that hub and address chosen: steps 3–4 are
    skipped unless the address stops answering as the hub. A hub set up already takes the address instead
    (discovery-update-info): mDNS by the hub id, DHCP by the MAC address a hub id carries (``hub_mac``) or by the
    address it had; a remote entry turns local when the hub answers there.
    Re-authentication runs steps 1–2 again and replaces the keys of the existing entry.
    """

    def _hub_init(self) -> None:
        self._email: str | None = None
        self._cloud_token: str | None = None
        self._otp_used: str | None = None   # the code that gave _cloud_token
        self._hub_keys: dict[str, str] = {}
        self._hub_version: str | None = None
        self._auth_client: CozifyHubAuth | None = None
        self._hub_id: str | None = None  # the hub chosen
        self._found: dict[str, tuple[str, dict[str, Any]]] = {}  # hub id → (LAN address, its /hub answer)
        self._discovered_host: str | None = None  # the address of a hub found on the network (mDNS or DHCP)
        self._remote_info: dict[str, Any] | None = None  # the chosen hub's /hub answer through the cloud relay
        self._remote_cloud: str | None = None  # the cloud whose relay gave it
        self._hub_ip_error: str | None = None  # why the address is asked for, shown with the empty form
        self._account_asked = False  # the signed-in accounts were offered (or there were none)

    def _auth(self) -> CozifyHubAuth:
        """One client for the whole flow, so every step talks to the cloud address that answered first."""
        if self._auth_client is None:
            self._auth_client = CozifyHubAuth(
                async_get_clientsession(self.hass), API_ENVIRONMENT_PRODUCTION, hub_version=self._hub_version
            )
        return self._auth_client

    async def _has_key_for(self, hub_id: str) -> bool:
        """Whether the account has the hub's key, asking every cloud address if the first one did not list it."""
        if hub_id not in self._hub_keys and self._cloud_token:
            self._hub_keys = {**await self._auth().get_all_hub_keys(self._cloud_token), **self._hub_keys}
        return hub_id in self._hub_keys

    def _not_on_account(self) -> str:
        """The reason a hub's key is missing: not on the account, or a cloud address that did not answer."""
        return "hub_not_on_account" if self._auth().all_keys_answered else "cloud_incomplete"

    def _configured_ids(self) -> set[str]:
        """Hub ids already set up: the unique ids of every Cozify HUB entry, ignored and disabled too."""
        return {e.unique_id for e in self._async_current_entries(include_ignore=True)
                if e.unique_id and (e.data.get(KIND) == KIND_HUB or e.source == SOURCE_IGNORE)}

    def _set_up_ids(self) -> set[str]:
        """Hub ids with an entry that is in use (disabled ones too): an address entered for one updates that entry.
        An ignored hub is left out: the user chose not to set it up."""
        return {e.unique_id for e in self._async_current_entries(include_ignore=False)
                if e.unique_id and e.data.get(KIND) == KIND_HUB}

    def _hub_name(self, hub_id: str, info: Mapping[str, Any] | None = None) -> str:
        """The hub's name: from its own /hub if read, else from its key, else a generic one."""
        name = (info or {}).get("name") or hub_key_claims(self._hub_keys.get(hub_id, "")).get("hub_name")
        return str(name) if name else DEFAULT_NAME

    # ── found on the network ──

    async def _async_hub_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """A hub candidate announced over mDNS: identified by its own /hub, never by the TXT record alone."""
        host = next((str(address) for address in discovery_info.ip_addresses
                     if isinstance(address, IPv4Address) and not address.is_link_local), None)
        if host is None:  # the local API is reached at http://<IPv4>:8893
            return self.async_abort(reason="not_a_hub")
        return await self._async_hub_found(host)

    async def _async_hub_found(self, host: str) -> ConfigFlowResult:
        """A hub candidate at an address (mDNS or DHCP): the hub's own /hub decides which hub it is, if any."""
        info = await CozifyHubAuth(async_get_clientsession(self.hass)).get_hub_info_local(host)
        hub_id = info.get("hubId")
        if not hub_id:
            return self.async_abort(reason="not_a_hub")
        await self.async_set_unique_id(hub_id)
        # set up already (or ignored): follow a changed address instead of asking again
        # (a remote entry turns local here: see connection.py)
        self._abort_if_unique_id_configured(updates={CONF_HUB_HOST: host, CONF_CONNECTION_MODE: CONNECTION_MODE_LOCAL})
        self._hub_version = info.get("version") or None  # before the first _auth(): the version picks the cloud
        self._hub_id = hub_id
        self._found[hub_id] = (host, info)
        self._discovered_host = host
        self.context["title_placeholders"] = {"name": f"{DEFAULT_NAME} ({self._hub_name(hub_id, info)})"}
        return await self.async_step_hub()

    async def async_step_hub_discovery(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 1 for a hub found on the network: the same e-mail step, saying which hub was found."""
        return await self.async_step_hub(user_input)

    async def async_step_hub_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """A Cozify HUB showed up on the network (DHCP). A hub that is set up follows its new address (a remote one
        turns local when it answers there as itself); a new one goes the way of a hub found over mDNS."""
        mac = format_mac(discovery_info.macaddress).replace(":", "")
        ip = discovery_info.ip
        for entry in self._async_current_entries(include_ignore=True):
            if entry.source == SOURCE_IGNORE:
                if hub_mac(entry.unique_id) == mac:
                    return self.async_abort(reason="already_configured")  # the user chose not to set this hub up
                continue
            if entry.data.get(KIND) != KIND_HUB:
                continue
            hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id
            current = entry.data.get(CONF_HUB_HOST)
            if hub_mac(hub_id) == mac or current == ip:
                if entry.data.get(CONF_CONNECTION_MODE, CONNECTION_MODE_LOCAL) == CONNECTION_MODE_LOCAL:
                    if current != ip:
                        self.hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_HUB_HOST: ip})
                        self._reload_if_running(entry)
                else:
                    info = await CozifyHubAuth(async_get_clientsession(self.hass)).get_hub_info_local(ip)
                    if hub_id and info.get("hubId") == hub_id:
                        async_use_local(self.hass, entry, ip, info)  # local first (connection.py)
                        self._reload_if_running(entry)
                return self.async_abort(reason="already_configured")
        hostname = (discovery_info.hostname or "").strip()
        if not hostname.lower().startswith("cozify"):
            return self.async_abort(reason="not_a_hub")
        return await self._async_hub_found(ip)

    def _reload_if_running(self, entry: ConfigEntry) -> None:
        """A changed address or connection is used at once, as discovery-update-info does for the mDNS path."""
        if entry.state in (ConfigEntryState.LOADED, ConfigEntryState.SETUP_RETRY):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)


    # ── 1–2: signing in ──

    def _signed_in_accounts(self) -> dict[str, str]:
        """The accounts other Cozify HUB entries are signed in with: e-mail → its newest cloud token."""
        accounts: dict[str, str] = {}
        for entry in self._async_current_entries(include_ignore=False):
            email, token = entry.data.get(CONF_EMAIL), entry.data.get(CONF_CLOUD_TOKEN)
            if entry.data.get(KIND) != KIND_HUB or not isinstance(email, str) or not email or not token:
                continue
            known = accounts.get(email)
            newest = token_expiry(token)
            if known is None or (newest is not None and newest > (token_expiry(known) or newest)):
                accounts[email] = token
        return accounts

    async def _send_code(self, email: str, errors: dict[str, str]) -> ConfigFlowResult | None:
        """Ask the cloud to mail a sign-in code; the code step, or None with the error set."""
        try:
            await self._auth().request_otp(email)
        except CozifyHubAuthError:
            errors["base"] = "invalid_email"
        except CozifyHubConnectionError as err:
            _LOGGER.debug("Requesting the sign-in code failed: %s", err)
            errors["base"] = "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected error requesting the sign-in code")
            errors["base"] = "unknown"
        else:
            self._email = email
            return await self.async_step_otp()
        return None

    async def async_step_hub_account(self, user_input: dict[str, Any] | None = None, error: str | None = None,
                                     ) -> ConfigFlowResult:
        """Step 1 when other hubs are set up: an account signed in already (no code needed), or another one."""
        accounts = self._signed_in_accounts()
        errors: dict[str, str] = {"base": error} if error else {}
        if user_input is not None:
            if email := user_input.get(CONF_EMAIL, "").strip():
                if (result := await self._send_code(email, errors)) is not None:
                    return result
            elif (account := user_input.get(CONF_ACCOUNT)) in accounts:
                if (result := await self._use_account(account, accounts[account])) is not None:
                    return result
                # the stored sign-in is no longer valid: the e-mail step for that address
                self._email = account
                return await self.async_step_hub(error="account_signed_out")
            else:
                errors["base"] = "no_choice"
        discovered = self._discovered_host is not None and self._hub_id is not None
        return self.async_show_form(
            step_id="hub_discovery_account" if discovered else "hub_account",
            data_schema=vol.Schema({
                vol.Optional(CONF_ACCOUNT): SelectSelector(SelectSelectorConfig(
                    options=[SelectOptionDict(value=email, label=email) for email in sorted(accounts)],
                    mode=SelectSelectorMode.LIST)),
                vol.Optional(CONF_EMAIL): str,
            }),
            errors=errors,
            description_placeholders={"hub_name": self._hub_name(self._hub_id, self._found[self._hub_id][1]),
                                      "host": self._discovered_host} if discovered else None,
        )

    async def async_step_hub_discovery_account(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self.async_step_hub_account(user_input)

    async def _use_account(self, email: str, token: str) -> ConfigFlowResult | None:
        """Sign in with a stored cloud token: the account's hub keys, then on as after a code. None when the cloud
        refuses the token (it expired or was revoked)."""
        auth = self._auth()
        try:
            self._hub_keys = await auth.get_hub_keys(token) or {}
        except CozifyHubAuthError:
            _LOGGER.debug("The stored sign-in of an account was refused")
            return None
        except CozifyHubConnectionError as err:
            _LOGGER.debug("Reading the hub keys failed: %s", err)
            return await self.async_step_hub_account(error="cannot_connect")
        self._email, self._cloud_token = email, token
        self._hub_keys = {**await auth.get_all_hub_keys(token), **self._hub_keys}
        if self._hub_keys:
            return await self._after_sign_in()
        return await self.async_step_hub_account(error="cloud_incomplete" if not auth.all_keys_answered else "no_hubs")

    async def async_step_hub(self, user_input: dict[str, Any] | None = None, error: str | None = None,
                             ) -> ConfigFlowResult:
        """Step 1: the account's e-mail address (after the signed-in accounts, if other hubs are set up)."""
        errors: dict[str, str] = {"base": error} if error else {}
        reauth = self.source == SOURCE_REAUTH
        if user_input is None and not reauth and not self._account_asked:
            self._account_asked = True
            if self._signed_in_accounts():
                return await self.async_step_hub_account()
        if user_input is not None:
            if (result := await self._send_code(user_input[CONF_EMAIL].strip(), errors)) is not None:
                return result

        default = self._email or (self._get_reauth_entry().data.get(CONF_EMAIL, "") if reauth else "")
        discovered = not reauth and self._discovered_host is not None and self._hub_id is not None
        return self.async_show_form(
            step_id="reauth_confirm" if reauth else "hub_discovery" if discovered else "hub",
            data_schema=vol.Schema({vol.Required(CONF_EMAIL, default=default): str}),
            errors=errors,
            description_placeholders={"hub_name": self._hub_name(self._hub_id, self._found[self._hub_id][1]),
                                      "host": self._discovered_host} if discovered else None,
        )

    async def async_step_otp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 2: the one-time code; fetch the account's hub keys."""
        errors: dict[str, str] = {}
        if user_input is not None:
            auth = self._auth()
            otp = user_input["otp"].strip()
            try:
                if not (self._cloud_token and otp == self._otp_used):
                    # a code works once: sent again (the cloud failed after it), the session it gave is reused
                    self._cloud_token = None
                    self._cloud_token = await auth.verify_otp(self._email or "", otp)
                    self._otp_used = otp
                self._hub_keys = await auth.get_hub_keys(self._cloud_token) or {}
            except CozifyHubAuthError:
                errors["base"] = "invalid_auth"
            except CozifyHubConnectionError as err:
                _LOGGER.debug("Signing in failed: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error signing in")
                errors["base"] = "unknown"
            else:
                if self.source == SOURCE_REAUTH:
                    if self._hub_keys:
                        return await self._finish_reauth()
                else:
                    # every hub on the account: the first cloud address lists only the hubs that talk to it
                    self._hub_keys = {**await auth.get_all_hub_keys(self._cloud_token), **self._hub_keys}
                    if self._hub_keys:
                        return await self._after_sign_in()
                    if not auth.all_keys_answered:
                        errors["base"] = "cloud_incomplete"
                errors.setdefault("base", "no_hubs")

        return self.async_show_form(
            step_id="otp",
            data_schema=vol.Schema({vol.Required("otp"): str}),
            errors=errors,
            description_placeholders={"email": self._email or ""},
        )

    # ── 3–4: which hub, and where ──

    async def _after_sign_in(self) -> ConfigFlowResult:
        if self._discovered_host is not None and self._hub_id is not None:
            # found on the network: only that hub, if it is on the account; its address is checked again before the entry
            if not await self._has_key_for(self._hub_id):
                return self.async_abort(reason=self._not_on_account())
            return await self._use_chosen()
        configured = self._configured_ids()
        new = [hub_id for hub_id in self._hub_keys if hub_id not in configured]
        if not new:
            # every hub on the account is set up: an address entered by hand updates the hub's entry
            return await self.async_step_hub_ip()
        await self._discover(set(new))
        if len(new) == 1 and not self._set_up_ids() and self._auth().all_keys_answered:
            # the first hub, the only one: no question. With a hub set up already the list is shown, since
            # its address field is the way to update that hub's address; with a cloud that did not answer
            # the list may be missing the hub meant
            self._hub_id = new[0]
            return await self._use_chosen()
        return await self.async_step_pick_hub()

    async def _discover(self, hub_ids: set[str]) -> None:
        """Find the LAN addresses of the given hubs: the cloud's candidates, each identified by its local /hub."""
        for hub_id, found in (await self._auth().find_hubs(self._cloud_token or "", wanted=hub_ids)).items():
            if hub_id in hub_ids and hub_id not in self._found:
                self._found[hub_id] = found

    async def _use_chosen(self) -> ConfigFlowResult:
        """The chosen hub: made into an entry at the address found, or its address asked for."""
        assert self._hub_id is not None
        if self._hub_id in self._found:
            result = await self._create_verified(self._hub_id, self._found[self._hub_id][0])
            if result is not None:
                return result
        if self._discovered_host is None:
            return await self._offer_remote()
        return await self.async_step_hub_ip()  # found on the network: the hub is on this network, so stay local

    async def _offer_remote(self) -> ConfigFlowResult:
        """The chosen hub was not found on this network: offer the cloud relay if it reaches the hub, else ask for
        the address, saying why the relay cannot be used."""
        assert self._hub_id is not None
        try:
            cloud, info = await self._auth().get_hub_info_remote(self._cloud_token or "", self._hub_keys[self._hub_id])
        except CozifyHubRemoteNotAllowed:
            self._hub_ip_error = "remote_not_allowed"
        except CozifyHubRemoteRefused:
            self._hub_ip_error = "remote_refused"
        except CozifyHubOffline:
            self._hub_ip_error = "hub_offline"
        except CozifyHubApiError as err:
            _LOGGER.debug("The cloud relay did not reach the hub: %s", err)
        else:
            if info.get("hubId") == self._hub_id:
                self._remote_info, self._remote_cloud = info, cloud
                return await self.async_step_hub_remote()
            _LOGGER.debug("The cloud relay answered for another hub")
        return await self.async_step_hub_ip()

    async def async_step_hub_remote(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Not found on this network, reachable through the cloud: remote connection, or the local address."""
        assert self._hub_id is not None
        return self.async_show_menu(
            step_id="hub_remote",
            menu_options=["hub_remote_use", "hub_ip"],
            description_placeholders={"hub_name": self._hub_name(self._hub_id, self._remote_info)},
        )

    async def async_step_hub_remote_use(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The remote connection chosen: the entry reads the hub through the cloud relay."""
        assert self._hub_id is not None and self._remote_info is not None
        return await self._create_entry(self._hub_id, None, self._remote_info)

    async def async_step_pick_hub(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 3: the account's hubs that are not set up yet; the user picks one."""
        configured = self._configured_ids()
        new = [hub_id for hub_id in self._hub_keys if hub_id not in configured]
        errors: dict[str, str] = {}
        if user_input is not None:
            if hub_ip := user_input.get(CONF_HUB_IP, "").strip():
                # an address instead of a choice: any hub of the account, e.g. one set up already whose address changed
                self._hub_id = None
                return await self.async_step_hub_ip({CONF_HUB_IP: hub_ip})
            if user_input.get(CONF_HUB_ID) in new:  # the form allows only the hubs offered
                self._hub_id = user_input[CONF_HUB_ID]
                return await self._use_chosen()
            errors["base"] = "no_choice"

        new.sort(key=lambda hub_id: hub_id not in self._found)  # the hubs found on this network first
        labels = {hub_id: self._hub_name(hub_id, self._found.get(hub_id, ("", {}))[1]) for hub_id in new}
        options = []
        for hub_id in new:
            label = labels[hub_id]
            if list(labels.values()).count(label) > 1:  # two hubs of the same name: tell them apart by id
                label = f"{label} ({hub_id})"
            if hub_id in self._found:
                label = f"{label} – {self._found[hub_id][0]}"
            options.append(SelectOptionDict(value=hub_id, label=label))
        return self.async_show_form(
            step_id="pick_hub",
            data_schema=vol.Schema({
                vol.Optional(CONF_HUB_ID): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST)
                ),
                vol.Optional(CONF_HUB_IP): str,
            }),
            errors=errors,
        )

    async def async_step_hub_ip(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 4: the hub's local IP address, entered by hand."""
        errors: dict[str, str] = {}
        hub_ip = ""
        if user_input is None and self._hub_ip_error:
            errors["base"], self._hub_ip_error = self._hub_ip_error, None
        if user_input is not None:
            hub_ip = user_input[CONF_HUB_IP].strip()
            info = await self._auth().get_hub_info_local(hub_ip)
            hub_id = info.get("hubId", "")
            if not info.get("reachable"):
                errors["base"] = "hub_not_found"
            elif not hub_id:
                errors["base"] = "not_a_hub"
            elif self._hub_id and hub_id != self._hub_id and hub_id not in self._set_up_ids():
                # a hub set up already may answer instead: its address changed, and its entry takes the new one
                errors["base"] = "wrong_hub"
            elif not await self._has_key_for(hub_id):
                # checked before any entry changes: only a hub on the signed-in account may be updated or added
                errors["base"] = self._not_on_account()
            else:
                # a hub set up already aborts here with its entry updated; an ignored one is set up instead
                return await self._create_entry(hub_id, hub_ip, info)

        return self.async_show_form(
            step_id="hub_ip",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HUB_IP): str}), {CONF_HUB_IP: hub_ip} if hub_ip else {}
            ),
            errors=errors,
            description_placeholders={"hub_name": self._hub_name(self._hub_id, self._found.get(self._hub_id, ("", {}))[1])
                                       if self._hub_id else DEFAULT_NAME},
        )

    async def _create_verified(self, hub_id: str, host: str) -> ConfigFlowResult | None:
        """The entry for the hub at the address, if the address answers with that hub's id; else None."""
        info = await self._auth().get_hub_info_local(host)
        if info.get("hubId") != hub_id:
            _LOGGER.debug("The address found for the hub no longer answers as that hub")
            return None
        return await self._create_entry(hub_id, host, info)

    async def _create_entry(self, hub_id: str, host: str | None, info: Mapping[str, Any]) -> ConfigFlowResult:
        """The entry: local at the address, or remote through the cloud relay when there is no address."""
        version = info.get("version")
        mode = CONNECTION_MODE_LOCAL if host else CONNECTION_MODE_CLOUD
        await self.async_set_unique_id(hub_id, raise_on_progress=False)
        # an address entered for a hub set up already becomes its address, and a remote entry turns local with it
        self._abort_if_unique_id_configured(
            updates={CONF_HUB_HOST: host, CONF_CONNECTION_MODE: CONNECTION_MODE_LOCAL,
                     **({CONF_HUB_VERSION: version} if version else {})} if host else None
        )
        name = self._hub_name(hub_id, info)
        return self.async_create_entry(
            title=name,
            data={
                KIND: KIND_HUB,
                CONF_CONNECTION_MODE: mode,
                CONF_API_ENVIRONMENT: API_ENVIRONMENT_PRODUCTION,
                CONF_EMAIL: self._email,
                CONF_CLOUD_TOKEN: self._cloud_token,
                CONF_HUB_ID: hub_id,
                CONF_HUB_TOKEN: self._hub_keys[hub_id],
                CONF_HUB_NAME: name,
                CONF_HUB_HOST: host,
                CONF_HUB_VERSION: version,
                **({CONF_CLOUD_URL: self._remote_cloud} if mode == CONNECTION_MODE_CLOUD else {}),
            },
        )

    # ── re-authentication ──

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The hub or the cloud refused the stored key: sign in again."""
        self._hub_version = entry_data.get(CONF_HUB_VERSION)
        host = entry_data.get(CONF_HUB_HOST)
        if host:  # the hub may have been updated since: its version picks the cloud to sign in to
            info = await CozifyHubAuth(async_get_clientsession(self.hass)).get_hub_info_local(host)
            self._hub_version = info.get("version") or self._hub_version
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Re-authentication, step 1: the account's e-mail address."""
        return await self.async_step_hub(user_input)

    async def _finish_reauth(self) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id
        if not await self._has_key_for(hub_id):
            return self.async_abort(reason=self._not_on_account())
        return self.async_update_reload_and_abort(
            entry,
            data_updates={
                CONF_EMAIL: self._email,
                CONF_CLOUD_TOKEN: self._cloud_token,
                CONF_HUB_TOKEN: self._hub_keys[hub_id],
                **({CONF_HUB_VERSION: self._hub_version} if self._hub_version else {}),
            },
        )


class HubOptionsFlow(LearningOptions, config_entries.OptionsFlow):
    """The options of a Cozify HUB: its address, read-only mode, how entities are named and the direction of
    curtains; the appliance learning of each 3-phase meter behind it (LearningOptions). An entry that never had
    options behaves as the defaults here say."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose what to do: change the settings, the appliance learning of a meter, or report a problem."""
        from ..energy.learning import hub_learnings
        from .report import PROBLEM_REPORT

        menu = ["hub_settings", *(["learning_menu"] if hub_learnings(self.config_entry) else []),
                *(["hub_report"] if PROBLEM_REPORT else [])]
        if menu == ["hub_settings"]:
            return await self.async_step_hub_settings(user_input)
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_learning_menu(self, user_input=None):
        """The appliance learning of a meter behind the hub: which meter first, when there are several."""
        return await self.async_step_hub_meter()

    async def async_step_hub_meter(self, user_input=None):
        """Which meter (asked only when the hub has several)."""
        from ..energy.learning import hub_learnings

        found = {learning.device_id: learning for learning in hub_learnings(self.config_entry)}
        if not found:
            return self.async_abort(reason="no_meters")
        if user_input is not None or len(found) == 1:
            self._chosen = found.get((user_input or {}).get("meter")) or next(iter(found.values()))
            return self._learning_menu("learning_menu")
        return self.async_show_form(step_id="hub_meter", data_schema=vol.Schema({
            vol.Required("meter", default=next(iter(found))): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[selector.SelectOptionDict(value=k, label=v.name) for k, v in found.items()]))}))

    async def async_step_hub_report(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Report a problem: what it is about and what happened, in the user's own words."""
        from . import report

        if user_input is not None:
            self._report = await report.async_build(
                self.hass, self.config_entry, user_input["report_area"], user_input["report_when"],
                user_input.get("report_text") or "")
            return await self.async_step_report_send()
        pick = lambda key, values: selector.SelectSelector(selector.SelectSelectorConfig(  # noqa: E731
            options=list(values), translation_key=key, mode=selector.SelectSelectorMode.DROPDOWN))
        return self.async_show_form(step_id="hub_report", data_schema=vol.Schema({
            vol.Required("report_area", default="devices"): pick("hub_report_area", report.AREAS),
            vol.Required("report_when", default="day"): pick("report_when", report.WHENS),
            vol.Optional("report_text"): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
        }), description_placeholders={"address": report.SUPPORT})

    async def async_step_report_send(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The finished mail and the file. Nothing is sent from here: the user's mail app does it."""
        from . import report

        if user_input is not None:      # nothing changed: closing must not reload the integration
            return self.async_create_entry(title="", data=dict(self.config_entry.options))
        made = self._report
        return self.async_show_form(step_id="report_fits", data_schema=vol.Schema({}),
                                    description_placeholders={"mailto": made["mailto"], "file": made["file_url"],
                                                              "address": report.SUPPORT, "subject": made["subject"]})

    async_step_report_fits = async_step_report_send

    async def async_step_hub_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self.config_entry
        options, data = entry.options, entry.data
        local = data.get(CONF_CONNECTION_MODE, CONNECTION_MODE_LOCAL) == CONNECTION_MODE_LOCAL
        coordinator = getattr(entry, "runtime_data", None)
        has_covers = bool(options.get(CONF_INVERT_COVERS)) or (
            coordinator is not None and any("LIFT" in coordinator.capabilities(d) for d in coordinator.devices))
        errors: dict[str, str] = {}
        if user_input is not None:
            host = (user_input.get(CONF_HUB_HOST) or "").strip()
            if local and host and host != data.get(CONF_HUB_HOST):
                errors = await self._check_host(host)
            if not errors:
                new_options = {
                    **options,
                    CONF_READ_ONLY: bool(user_input[CONF_READ_ONLY]),
                    CONF_ENTITY_NAMES: user_input[CONF_ENTITY_NAMES],
                    **({CONF_INVERT_COVERS: bool(user_input[CONF_INVERT_COVERS])} if has_covers else {}),
                }
                if local and host and host != data.get(CONF_HUB_HOST):
                    # the address is part of the entry's data: change both at once, so the entry reloads once
                    # (changed options reload it; with the same options the new address does)
                    same_options = new_options == dict(options)
                    self.hass.config_entries.async_update_entry(
                        entry, data={**data, CONF_HUB_HOST: host}, options=new_options)
                    if same_options:
                        self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_create_entry(data=new_options)

        schema: dict[Any, Any] = {}
        if local:
            schema[vol.Required(CONF_HUB_HOST, default=data.get(CONF_HUB_HOST) or "")] = str
        schema[vol.Required(CONF_READ_ONLY, default=bool(options.get(CONF_READ_ONLY, False)))] = bool
        schema[vol.Required(CONF_ENTITY_NAMES, default=options.get(CONF_ENTITY_NAMES, NAMES_ENGLISH))] = SelectSelector(
            SelectSelectorConfig(options=[NAMES_ENGLISH, NAMES_LANGUAGE], translation_key=CONF_ENTITY_NAMES,
                                 mode=SelectSelectorMode.LIST))
        if has_covers:
            schema[vol.Required(CONF_INVERT_COVERS, default=bool(options.get(CONF_INVERT_COVERS, False)))] = bool
        return self.async_show_form(step_id="hub_settings", data_schema=vol.Schema(schema), errors=errors)

    async def _check_host(self, host: str) -> dict[str, str]:
        """Errors when the address does not answer as this entry's hub (nothing is saved before it does)."""
        info = await CozifyHubAuth(async_get_clientsession(self.hass)).get_hub_info_local(host)
        hub_id = info.get("hubId", "")
        if not info.get("reachable"):
            return {"base": "hub_not_found"}
        if not hub_id:
            return {"base": "not_a_hub"}
        if hub_id != (self.config_entry.data.get(CONF_HUB_ID) or self.config_entry.unique_id):
            return {"base": "wrong_hub"}
        return {}
