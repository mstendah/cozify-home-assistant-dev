"""How a Cozify HUB entry reaches its hub: local first, the cloud relay as the fallback.

- A local entry (``connection_mode`` local) polls the hub's local API at ``hub_host``. When that address stops
  answering, the entry stays local: its entities go unavailable (setup retries, or the coordinator's unreachable
  state), and the address is updated by the hub's mDNS announcement (config_flow) or by adding the hub again with the
  new address. It never turns remote by itself: a glitch on the local network would otherwise move every poll to the
  cloud, and remote use is a paid feature that may not be there.
- A remote entry (``connection_mode`` cloud, made when the hub was not found on the network and the user chose the
  relay) keeps looking for the hub on the local network: at every setup, every LOCAL_SEARCH_INTERVAL while loaded,
  and whenever the hub announces itself over mDNS. As soon as a local address answers as the hub, the entry turns
  local with that address and reloads.
- The relay's refusals, no remote use (402) and no role or an inactive hub (403), are a repair issue, and the relay
  is asked again only after REMOTE_REFUSED_FIRST, doubling up to REMOTE_REFUSED_MAX. The count is kept per entry
  in hass.data, so it carries over setup retries (each makes a new coordinator). From Home Assistant 2026.12 the
  setup retry waits that long itself (ConfigEntryNotReady retry_after); before, a retry before the wait is over only
  looks for the hub locally. Unloading a loaded entry forgets the refusals: the next setup asks at once.
- The cloud token and the hub key expire (28 days on the classic cloud). While an entry is loaded, at setup and every
  SESSION_CHECK_INTERVAL, a token or key that expires within SESSION_RENEW_BEFORE is renewed: a new cloud token from
  ``/user/refreshsession``, then the account's hub keys again. Every hub entry of the same account takes the new
  token and its own new key. A failure is logged and tried again at the next check; it never stops the polling, and
  reauthentication starts only when the hub or the relay itself refuses an expired key.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

import aiohttp
from datetime import datetime, timedelta
import inspect
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .api import CozifyHubApiError, CozifyHubAuth, CozifyHubAuthError, token_expiry
from .const import (
    API_ENVIRONMENT_PRODUCTION,
    CONF_API_ENVIRONMENT,
    CONF_CLOUD_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_EMAIL,
    CONF_HUB_HOST,
    CONF_HUB_ID,
    CONF_HUB_NAME,
    CONF_HUB_TOKEN,
    CONF_HUB_VERSION,
    CONNECTION_MODE_LOCAL,
    DOMAIN,
    KIND,
    KIND_HUB,
)

_LOGGER = logging.getLogger(__name__)

LOCAL_SEARCH_INTERVAL = timedelta(minutes=10)
SESSION_CHECK_INTERVAL = timedelta(hours=12)
SESSION_RENEW_BEFORE = timedelta(days=7)
SESSION_SETUP_TIMEOUT_S = 10  # how long setup waits for a renewal before going on with the stored sign-in
# per cloud address during setup: the new token, then the hub keys, each from every cloud at once, fit the budget
SESSION_SETUP_CLOUD_TIMEOUT = aiohttp.ClientTimeout(total=4)

RENEWED, FRESH, FAILED, REFUSED = "renewed", "fresh", "failed", "refused"
# After the relay refuses (402/403): 10 min, 20, 40, then every hour. It only changes when remote use is turned on
# for the hub, and the entry turns local by itself as soon as the hub is found.
REMOTE_REFUSED_FIRST = timedelta(minutes=10)
REMOTE_REFUSED_MAX = timedelta(hours=1)
# ConfigEntryNotReady takes retry_after from Home Assistant 2026.12; before that setup retries follow Home
# Assistant's own backoff (at most 10 min), and a retry before the wait is over does not ask the relay.
RETRY_AFTER_HONOURED = "retry_after" in inspect.signature(ConfigEntryNotReady.__init__).parameters
# the repair issues of the relay's refusals (api.CozifyHubRemoteRefused.reason)
REMOTE_ISSUES = ("remote_not_allowed", "remote_refused")


async def async_find_local(hass: HomeAssistant, entry: ConfigEntry) -> tuple[str, dict[str, Any]] | None:
    """The hub's local address, if one of the cloud's LAN candidates answers as this entry's hub."""
    hub_id = entry.data.get(CONF_HUB_ID) or entry.unique_id
    token = entry.data.get(CONF_CLOUD_TOKEN)
    if not hub_id or not token:
        return None
    auth = CozifyHubAuth(async_get_clientsession(hass), entry.data.get(CONF_API_ENVIRONMENT, API_ENVIRONMENT_PRODUCTION),
                         hub_version=entry.data.get(CONF_HUB_VERSION))
    found = (await auth.find_hubs(token, wanted={hub_id})).get(hub_id)
    _LOGGER.debug("Looking for the hub on the local network: %s", "found" if found else "not found")
    return found


@callback
def async_use_local(hass: HomeAssistant, entry: ConfigEntry, host: str, info: dict[str, Any]) -> None:
    """Turn the entry local with the address found (the caller reloads it, or is setting it up)."""
    _LOGGER.info("Cozify HUB found on the local network: switching from the cloud relay to the local connection")
    version = info.get("version")
    hass.config_entries.async_update_entry(entry, data={
        **entry.data, CONF_CONNECTION_MODE: CONNECTION_MODE_LOCAL, CONF_HUB_HOST: host,
        **({CONF_HUB_VERSION: version} if version else {}),
    })
    async_clear_refusal(hass, entry)


@dataclass
class Refusal:
    """The relay's refusals in a row for one entry, and when it may be asked again."""

    reason: str
    count: int
    not_before: datetime


def _refusals(hass: HomeAssistant) -> dict[str, Refusal]:
    return hass.data.setdefault(DOMAIN, {}).setdefault("hub_refusals", {})


def refusal_wait(count: int) -> timedelta:
    """The wait after the count-th refusal in a row (count from 1)."""
    return min(REMOTE_REFUSED_FIRST * 2 ** min(max(count - 1, 0), 8), REMOTE_REFUSED_MAX)


@callback
def async_record_refusal(hass: HomeAssistant, entry: ConfigEntry, reason: str) -> timedelta:
    """One more refusal: the repair issue, and the wait before the relay is asked again."""
    previous = _refusals(hass).get(entry.entry_id)
    count = (previous.count if previous else 0) + 1
    wait = refusal_wait(count)
    _refusals(hass)[entry.entry_id] = Refusal(reason, count, dt_util.utcnow() + wait)
    async_raise_remote_issue(hass, entry, reason)
    return wait


@callback
def async_refusal(hass: HomeAssistant, entry: ConfigEntry) -> Refusal | None:
    """The refusal still waited out, if any."""
    refusal = _refusals(hass).get(entry.entry_id)
    return refusal if refusal is not None and dt_util.utcnow() < refusal.not_before else None


@callback
def async_clear_refusal(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The hub answers (or is local, or gone): forget the refusals and their issues."""
    _refusals(hass).pop(entry.entry_id, None)
    async_clear_remote_issues(hass, entry)


def remote_not_ready(refusal: Refusal) -> ConfigEntryNotReady:
    """Setup waits for the refusal's time; Home Assistant honours the delay where it can."""
    left = max((refusal.not_before - dt_util.utcnow()).total_seconds(), 0)
    message = f"The Cozify cloud refused remote use ({refusal.reason}); asking again in {round(left / 60)} min"
    if RETRY_AFTER_HONOURED:
        return ConfigEntryNotReady(message, retry_after=left)
    return ConfigEntryNotReady(message)


def _issue_id(reason: str, entry: ConfigEntry) -> str:
    return f"{reason}_{entry.entry_id}"


@callback
def async_raise_remote_issue(hass: HomeAssistant, entry: ConfigEntry, reason: str) -> None:
    """The relay refused (no remote use, or no role / an inactive hub): tell the user once, as a repair issue."""
    for other in REMOTE_ISSUES:
        if other != reason:
            ir.async_delete_issue(hass, DOMAIN, _issue_id(other, entry))
    ir.async_create_issue(
        hass, DOMAIN, _issue_id(reason, entry), is_fixable=False, severity=ir.IssueSeverity.WARNING,
        translation_key=reason,
        translation_placeholders={"hub_name": entry.data.get(CONF_HUB_NAME) or entry.title},
    )


@callback
def async_clear_remote_issues(hass: HomeAssistant, entry: ConfigEntry) -> None:
    for reason in REMOTE_ISSUES:
        ir.async_delete_issue(hass, DOMAIN, _issue_id(reason, entry))


def _account(entry: ConfigEntry) -> str:
    return str(entry.data.get(CONF_EMAIL) or "").strip().lower()


def same_account_entries(hass: HomeAssistant, entry: ConfigEntry) -> list[ConfigEntry]:
    """The hub entries signed in with the same account as this one (by e-mail), this one included."""
    account = _account(entry)
    return [e for e in hass.config_entries.async_entries(DOMAIN)
            if e.data.get(KIND) == KIND_HUB and (e.entry_id == entry.entry_id or (account and _account(e) == account))]


def _use_tokens(entry: ConfigEntry, token: str | None, key: str | None) -> None:
    """Give a loaded entry's running client the token and key (an entry still setting up has none yet)."""
    if (runtime := getattr(entry, "runtime_data", None)) is not None and hasattr(runtime, "api"):
        runtime.api.set_tokens(token, key)


def _expires_soon(token: str | None, now) -> bool:
    expiry = token_expiry(token)
    return expiry is not None and expiry - now < SESSION_RENEW_BEFORE


def hub_key_expired(entry: ConfigEntry) -> bool:
    """Whether the entry's stored hub key is past its expiry (by its ``exp``; a key without one never is)."""
    expiry = token_expiry(entry.data.get(CONF_HUB_TOKEN))
    return expiry is not None and expiry <= dt_util.utcnow()


async def async_keep_session(hass: HomeAssistant, entry: ConfigEntry,
                             timeout: aiohttp.ClientTimeout | None = None) -> str:
    """Renew the entry's cloud token and hub key if either expires within SESSION_RENEW_BEFORE.

    Returns RENEWED, FRESH (nothing due), FAILED (the cloud did not answer; tried again at the next check) or
    REFUSED (the cloud refused the token). Failures are logged: local polling needs neither until the hub refuses
    its key. What was renewed is saved at once, also when the caller cancels this at its deadline: the new token
    as soon as it comes, the hub keys as each cloud answers.
    """
    lock = hass.data.setdefault(DOMAIN, {}).setdefault("hub_session_locks", {}).setdefault(
        _account(entry) or entry.entry_id, asyncio.Lock())
    async with lock:  # entries of one account renew once; the others then see the new token
        token, key = entry.data.get(CONF_CLOUD_TOKEN), entry.data.get(CONF_HUB_TOKEN)
        # another entry of the account may have renewed this one's data before its client existed: use it
        _use_tokens(entry, token, key)
        now = dt_util.utcnow()
        if not token or not (_expires_soon(token, now) or _expires_soon(key, now)):
            return FRESH
        auth = CozifyHubAuth(async_get_clientsession(hass),
                             entry.data.get(CONF_API_ENVIRONMENT, API_ENVIRONMENT_PRODUCTION),
                             hub_version=entry.data.get(CONF_HUB_VERSION), **({"timeout": timeout} if timeout else {}))
        try:
            token = await auth.refresh_session(token)
        except CozifyHubAuthError as err:
            _LOGGER.warning("The Cozify cloud refused to renew the sign-in: %s", err)
            return REFUSED
        except CozifyHubApiError as err:
            _LOGGER.warning("Renewing the Cozify sign-in failed, trying again in %s: %s", SESSION_CHECK_INTERVAL, err)
            return FAILED
        accounts = same_account_entries(hass, entry)
        _save(hass, accounts, token, {})  # the new token is kept even if the keys do not come
        hub_ids = {e.data.get(CONF_HUB_ID) or e.unique_id for e in accounts} - {None}
        keys: dict[str, str] = {}
        try:
            keys.update(await auth.get_all_hub_keys(token, into=keys, wanted=hub_ids))
        finally:  # also when cancelled at a deadline: the keys that came are kept
            _save(hass, accounts, token, keys)
        missing = len(hub_ids - keys.keys())
        if missing:
            _LOGGER.warning("The renewed hub keys did not include %d hub(s) of this account; their keys are kept", missing)
        _LOGGER.info("Cozify sign-in renewed for %d hub entr%s", len(accounts), "y" if len(accounts) == 1 else "ies")
        return RENEWED


@callback
def _save(hass: HomeAssistant, entries: list[ConfigEntry], token: str, keys: dict[str, str]) -> None:
    for other in entries:
        hub_id = other.data.get(CONF_HUB_ID) or other.unique_id
        new_key = keys.get(hub_id) if hub_id else None
        hass.config_entries.async_update_entry(other, data={
            **other.data, CONF_CLOUD_TOKEN: token, **({CONF_HUB_TOKEN: new_key} if new_key else {})})
        _use_tokens(other, token, new_key)
