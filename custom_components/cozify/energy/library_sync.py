"""The shared appliance library: read into the learning, merged with the built-in library.

Design: docs/SHARED_LIBRARY.md. Two sources, one list of entries:

- `nilm/library/community.json`, shipped with the integration's releases (no network);
- a newer copy of the same file from the Cozify repository (`library_core.LIBRARY_REPO`), pulled about once a
  day, and only when the user has switched on *Use the shared appliance library* under Configure.

While `LIBRARY_REPO` is empty nothing is requested from the network at all. A file that cannot be read, is too
big or does not pass `library_core.validate` is ignored and the copy kept before stays in use; being offline is
quiet. The entries only add signatures after the built-in ones (nilm/signatures.py `Library.set_community`).
"""
from __future__ import annotations

import json
import logging
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store

from . import library_core as core
from .const import DOMAIN, KIND_ENERGY
from .nilm.signatures import LIB_DIR

_LOGGER = logging.getLogger(__name__)

SHARED_LIBRARY = "appliance_shared_library"      # option of an appliance learning entry, off by default
STORE_VERSION = 1
KEY = "shared_library"


def shipped_entries() -> list[dict]:
    """The entries of the file that comes with the release; none when it is missing or not acceptable."""
    try:
        return core.decode((LIB_DIR / "community.json").read_bytes()) or []
    except OSError:
        return []


class SharedLibrary:
    """The entries in use, the pulled copy and what happened at the last pull. One per Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store = Store(hass, STORE_VERSION, f"{DOMAIN}_library")
        self.data: dict[str, Any] = {}
        self.shipped: list[dict] = []
        self.pulled: list[dict] = []
        self.entries: list[dict] = []
        self._unsub: list = []

    async def async_load(self) -> None:
        self.shipped = await self.hass.async_add_executor_job(shipped_entries)
        stored = await self._store.async_load()
        self.data = stored if isinstance(stored, dict) else {}
        self.pulled = core.validate({"schema": core.SCHEMA, "signatures": self.data.get("signatures")}) or []
        self.refresh()

    def wanted(self) -> bool:
        """The user switched the pull on for an appliance learning entry that is not disabled."""
        return any(e.options.get(SHARED_LIBRARY) for e in self.hass.config_entries.async_entries(DOMAIN)
                   if e.data.get("kind") == KIND_ENERGY and e.disabled_by is None)

    def refresh(self) -> None:
        """What is in use: the pulled copy while the pull is on and there is one, else the shipped file."""
        self.entries = self.pulled if (self.wanted() and self.pulled) else self.shipped
        self._apply()

    def _apply(self) -> None:
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            rt = getattr(getattr(entry, "runtime_data", None), "nilm", None)
            if rt is not None:
                rt.engine.library.set_community(self.entries)

    def status(self) -> dict:
        """For the problem report: numbers and words, never an address."""
        return {"configured": bool(core.LIBRARY_REPO), "pull_on": self.wanted(), "entries": len(self.entries),
                "shipped": len(self.shipped), "pulled": len(self.pulled),
                "state": self.data.get("state", "dormant" if not core.LIBRARY_REPO else "waiting"),
                "checked": self.data.get("checked")}

    async def _get(self, url: str, etag: str | None) -> tuple[int, bytes, str | None]:
        headers = {"If-None-Match": etag} if etag else {}
        async with async_get_clientsession(self.hass).get(url, headers=headers, timeout=10) as resp:
            if resp.status != 200:
                return resp.status, b"", None
            body = bytearray()
            async for chunk in resp.content.iter_chunked(16384):
                body.extend(chunk)
                if len(body) > core.MAX_BYTES:
                    return 413, b"", None
            return 200, bytes(body), resp.headers.get("ETag")

    async def async_pull(self, _now=None) -> str:
        """Read the file once. Returns the state; every failure leaves what was in use as it was."""
        url = core.library_url()
        if url is None:
            return "dormant"                 # no repository set: nothing is requested
        if not self.wanted():
            return "off"
        state = "offline"
        try:
            code, body, etag = await self._get(url, self.data.get("etag"))
            if code == 304:
                state = "current"
            elif code == 404:
                state = "not_published"
            elif code == 200:
                entries = core.decode(body)
                if entries is None:
                    state = "rejected"
                else:
                    self.pulled = entries
                    self.data.update(signatures=entries, etag=etag, version=json.loads(body).get("version"))
                    state = "updated"
        except Exception as err:  # noqa: BLE001  offline, DNS, a timeout: quiet, no repair issue
            _LOGGER.debug("Shared appliance library not read: %s", err)
        self.data["state"] = state
        self.data["checked"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        self._store.async_delay_save(lambda: self.data, 1)
        self.refresh()
        return state

    def start(self) -> None:
        """A random delay after the start, then about once a day. Nothing is scheduled without a repository."""
        if not core.LIBRARY_REPO:
            return
        self._unsub.append(async_call_later(self.hass, random.uniform(120, 1800), self.async_pull))
        self._unsub.append(async_track_time_interval(
            self.hass, self.async_pull, timedelta(hours=24, minutes=random.randint(0, 90))))

    def stop(self) -> None:
        for off in self._unsub:
            off()
        self._unsub = []


def current(hass: HomeAssistant) -> SharedLibrary | None:
    return hass.data.get(DOMAIN, {}).get(KEY)


def community_entries(hass: HomeAssistant) -> list[dict]:
    lib = current(hass)
    return lib.entries if lib is not None else []


async def async_setup_library(hass: HomeAssistant) -> SharedLibrary:
    lib = current(hass)
    if lib is None:
        lib = SharedLibrary(hass)
        await lib.async_load()
        hass.data.setdefault(DOMAIN, {})[KEY] = lib
        lib.start()
    else:
        lib.refresh()
    return lib


def release_library(hass: HomeAssistant, entry_id: str) -> None:
    """Stop the pull when no other appliance learning entry is loaded."""
    lib = current(hass)
    if lib is None:
        return
    others = [e for e in hass.config_entries.async_loaded_entries(DOMAIN)
              if e.data.get("kind") == KIND_ENERGY and e.entry_id != entry_id]
    if not others:
        lib.stop()
        hass.data[DOMAIN].pop(KEY, None)
