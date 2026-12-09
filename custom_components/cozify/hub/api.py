"""Cozify HUB API client."""
from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime
import ipaddress
import json
import logging
import uuid
from collections.abc import Awaitable, Callable, Collection
from typing import Any
from urllib.parse import urlencode

import aiohttp

from .const import (
    API_ENVIRONMENT_DEVELOPMENT,
    API_ENVIRONMENT_PRODUCTION,
    CLOUD_URL,
    CLOUD_URL_DEVELOPMENT,
    CLOUD_URL_LEGACY,
    CLOUD_URL_SINCE,
    COZIFY_LOCAL_API_PORT,
    CONNECTION_MODE_LOCAL,
    DEFAULT_API_VERSION,
    POLL_CLIENT_ID,
)

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)
LOCAL_INFO_TIMEOUT = aiohttp.ClientTimeout(total=5)
# The cloud relay waits for the hub itself: an offline hub is answered with 408 only after 30–45 s. Waiting longer
# than this only holds a poll or an action up; a relay that has not answered by then is treated as not answering.
LOCAL_REQUEST_TIMEOUT_S = 15
RELAY_TIMEOUT_S = 30
# Looking for hubs at the cloud's LAN candidates. Behind a shared public address the cloud lists every hub that
# ever reported from there, oldest first (an office: about 250 rows, the live hubs nearly all at the end). The
# candidates are asked newest first and all at once up to SEARCH_CONCURRENCY, each briefly (a hub on the LAN answers
# in milliseconds), and the whole search ends at a deadline.
SEARCH_CONCURRENCY = 256
SEARCH_PROBE_TIMEOUT = aiohttp.ClientTimeout(total=2)
SEARCH_DEADLINE_S = 5

# Requests that change nothing on the hub although they are not GETs: allowed in read-only mode.
READ_ONLY_SAFE = {("POST", "rules/proposals")}


def _version_parts(version: str | None) -> tuple[int, ...] | None:
    """``"1.14.12.20"`` → ``(1, 14, 12, 20)``; None when it is not a version."""
    try:
        parts = tuple(int(part) for part in str(version).strip().split("."))
    except ValueError:
        return None
    return parts if len(parts) >= 2 else None


def api_version(hub_version: str | None) -> str:
    """The hub API prefix for a firmware version: its first two components (``1.14.12.20`` → ``1.14``)."""
    parts = _version_parts(hub_version)
    return f"{parts[0]}.{parts[1]}" if parts else DEFAULT_API_VERSION


def cloud_urls(hub_version: str | None = None, api_environment: str = API_ENVIRONMENT_PRODUCTION) -> list[str]:
    """The cloud addresses to try for a hub, the one its firmware uses first.

    Before 1.14.15 a hub talks to api.cozify.fi, from 1.14.15 to cloudapi.cozify.io. With no known version the newer
    address comes first. The account and the sign-in are the same on both.
    """
    if api_environment == API_ENVIRONMENT_DEVELOPMENT:
        return [CLOUD_URL_DEVELOPMENT]
    parts = _version_parts(hub_version)
    if parts is not None and parts < CLOUD_URL_SINCE:
        return [CLOUD_URL_LEGACY, CLOUD_URL]
    return [CLOUD_URL, CLOUD_URL_LEGACY]


def hub_key_claims(hub_key: str) -> dict[str, Any]:
    """The claims of a hub key (a JWT): ``hub_id``, ``hub_name``, ``role`` and so on. Read without verifying the
    signature, only to show the account's hubs by name; an unreadable key gives no claims."""
    try:
        payload = str(hub_key).split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError, TypeError):
        return {}
    return claims if isinstance(claims, dict) else {}


def token_expiry(token: str | None) -> datetime | None:
    """When a cloud token or a hub key (a JWT) expires: its ``exp`` claim (seconds), read without verifying the
    signature. None when it has none."""
    exp = hub_key_claims(token or "").get("exp")
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        try:
            return datetime.fromtimestamp(exp, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    return None


def hub_mac(hub_id: str | None) -> str | None:
    """The hub's MAC address (12 lowercase hex digits) from its id, or None.

    A hub id is a version 1 UUID whose node field is the hub's network MAC address (``...-f8dc7a000000``),
    so a hub seen on the network can be matched with its id.
    """
    try:
        parsed = uuid.UUID(str(hub_id))
    except ValueError:
        return None
    return f"{parsed.node:012x}" if parsed.version == 1 else None


def _ipv4(value: Any) -> str | None:
    """The address as a string if it is an IPv4 address, else None."""
    try:
        return str(ipaddress.IPv4Address(str(value).strip())) if isinstance(value, str) else None
    except ValueError:
        return None


class CozifyHubApiError(Exception):
    """Base exception for Cozify HUB API errors."""


class CozifyHubAuthError(CozifyHubApiError):
    """Authentication error."""


class CozifyHubReadOnlyError(CozifyHubApiError):
    """A write was refused because the entry is in read-only mode (nothing was sent)."""


class CozifyHubConnectionError(CozifyHubApiError):
    """Connection error."""


class CozifyHubOffline(CozifyHubConnectionError):
    """The cloud relay answered that the hub is not connected to it (400 "is not presently connected", 408)."""


class CozifyHubNotConnected(CozifyHubOffline):
    """The relay answered at once that the hub is not connected to this cloud (400): it may be on the other one."""


class CozifyHubRemoteRefused(CozifyHubApiError):
    """The cloud relay refused to reach the hub: no role on it, or the hub is inactive (403).

    Not a connection error: asking again does not help until something changes on the account.
    """

    reason = "remote_refused"


class CozifyHubRemoteNotAllowed(CozifyHubRemoteRefused):
    """The hub lacks the remote use feature (REMOTE_USAGE, a paid feature): the relay answers 402."""

    reason = "remote_not_allowed"


async def _raise_for_relay(resp: aiohttp.ClientResponse) -> None:
    """The cloud relay's refusals as their own errors; the same codes on the classic cloud and on One.

    401 is the cloud token (sign in again), 402 a hub without remote use, 403 no role or an inactive hub, 400 with
    "not presently connected" and 408 a hub that is not connected to this cloud.
    """
    if resp.status == 401:
        raise CozifyHubAuthError("The Cozify cloud refused the sign-in (401)")
    if resp.status == 402:
        raise CozifyHubRemoteNotAllowed("Remote use is not available for this hub (402)")
    if resp.status == 403:
        raise CozifyHubRemoteRefused("The Cozify cloud refused remote use of this hub (403)")
    if resp.status == 408:
        raise CozifyHubOffline("Hub not connected to the Cozify cloud (408)")
    if resp.status == 400:
        text = await resp.text()
        if "not presently connected" in text:
            raise CozifyHubNotConnected("Hub not connected to this Cozify cloud (400)")
        raise CozifyHubConnectionError("The Cozify cloud relay answered 400")


class _ApiVersionGone(Exception):
    """The hub answered 410: its firmware no longer serves the API prefix used."""


class CozifyHubApi:
    """Cozify HUB API client supporting local and cloud connection modes."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        hub_token: str,
        connection_mode: str = CONNECTION_MODE_LOCAL,
        cloud_token: str | None = None,
        hub_host: str | None = None,
        api_environment: str = API_ENVIRONMENT_PRODUCTION,
        hub_version: str | None = None,
        cloud_url: str | None = None,
        read_only: bool = False,
    ) -> None:
        self._session = session
        self.read_only = read_only
        self._hub_token = hub_token
        self._connection_mode = connection_mode
        self._cloud_token = cloud_token
        self._hub_host = hub_host
        self._api_environment = api_environment
        self.hub_version = hub_version
        self.hub_info: dict[str, Any] = {}  # the hub's last description (GET /hub): hubId, name, version, ...
        # The relay goes to the cloud the hub is connected to: the one that last answered for it (kept in the entry),
        # else the one its firmware version implies. Only a known cloud address of the environment is taken.
        self._cloud_pinned = cloud_url in cloud_urls(None, api_environment)
        self._cloud_base_url = cloud_url if self._cloud_pinned else cloud_urls(hub_version, api_environment)[0]
        self._api_version = api_version(hub_version)

    @property
    def is_local(self) -> bool:
        """Whether the hub is reached on the local network (else through the Cozify cloud)."""
        return self._connection_mode == CONNECTION_MODE_LOCAL

    @property
    def features(self) -> list[int]:
        """The feature codes the hub reports (``spec.feature_name``), empty until its description is read."""
        features = self.hub_info.get("features")
        return [f for f in features if isinstance(f, int)] if isinstance(features, list) else []

    @property
    def connection_mode(self) -> str:
        return self._connection_mode

    @property
    def cloud_url(self) -> str:
        """The cloud address the relay goes to."""
        return self._cloud_base_url

    @property
    def _timeout_s(self) -> int:
        return LOCAL_REQUEST_TIMEOUT_S if self._connection_mode == CONNECTION_MODE_LOCAL else RELAY_TIMEOUT_S

    def _set_hub_version(self, hub_version: str | None) -> None:
        self.hub_version = hub_version
        self._api_version = api_version(hub_version)
        if not self._cloud_pinned:
            self._cloud_base_url = cloud_urls(hub_version, self._api_environment)[0]

    def set_tokens(self, cloud_token: str | None, hub_token: str | None) -> None:
        """Use a renewed cloud token and hub key from now on (connection.py renews them before they expire)."""
        if cloud_token:
            self._cloud_token = cloud_token
        if hub_token:
            self._hub_token = hub_token

    async def _on_any_cloud(self, call: Callable[[str | None], Awaitable[Any]]) -> Any:
        """Through the relay: when this cloud answers that the hub is not connected to it, try the other cloud
        addresses once, and keep the one that answers (a hub moves to the newer cloud with its firmware).

        Each request keeps the clouds it tried to itself and only a cloud that answered is published, so a poll and
        an action running at the same time never take each other's half-done attempt for their own.
        """
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            return await call(None)
        first = self._cloud_base_url
        try:
            return await call(first)
        except CozifyHubNotConnected as not_connected:
            for base in cloud_urls(self.hub_version, self._api_environment):
                if base == first:
                    continue
                try:
                    result = await call(base)
                except CozifyHubNotConnected:
                    continue
                if self._cloud_base_url != base:
                    _LOGGER.info("Cozify HUB answers through %s now", base)
                    self._cloud_base_url = base
                self._cloud_pinned = True
                return result
            raise not_connected

    @property
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            headers["Authorization"] = self._hub_token
        else:
            headers["Authorization"] = self._cloud_token
            headers["X-Hub-Key"] = self._hub_token
        return headers

    def _build_url(self, endpoint: str, cloud: str | None) -> str:
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            return f"http://{self._hub_host}:{COZIFY_LOCAL_API_PORT}/cc/{self._api_version}/{endpoint}"
        return f"{cloud or self._cloud_base_url}/hub/remote/cc/{self._api_version}/{endpoint}"

    async def get_hub_info(self) -> dict[str, Any]:
        """The hub's own description (id, name, version): local ``/hub`` needs no key, the relay needs both."""
        return await self._on_any_cloud(self._get_hub_info_once)

    async def _get_hub_info_once(self, cloud: str | None) -> dict[str, Any]:
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            url = f"http://{self._hub_host}:{COZIFY_LOCAL_API_PORT}/hub"
            kwargs: dict = {}
        else:
            url = f"{cloud or self._cloud_base_url}/hub/remote/hub"
            kwargs = {"headers": self._headers, "ssl": True}
        try:
            async with asyncio.timeout(self._timeout_s):
                async with self._session.get(url, **kwargs) as resp:
                    if self._connection_mode != CONNECTION_MODE_LOCAL:
                        await _raise_for_relay(resp)
                    resp.raise_for_status()
                    return await resp.json(content_type=None)
        except TimeoutError as err:
            raise CozifyHubConnectionError("Timeout reading the hub's description") from err
        except aiohttp.ClientError as err:
            raise CozifyHubConnectionError(f"Reading the hub's description: {type(err).__name__}") from err

    async def refresh_version(self) -> str | None:
        """Read the hub's firmware version again and use the API prefix and cloud it implies."""
        info = await self.get_hub_info()
        if isinstance(info, dict):
            self.hub_info = info
        version = info.get("version") if isinstance(info, dict) else None
        if version and version != self.hub_version:
            _LOGGER.info("Cozify HUB firmware %s → %s: hub API %s", self.hub_version, version, api_version(version))
            self._set_hub_version(version)
        return self.hub_version

    async def _request(self, method: str, endpoint: str, data: Any = None, params: dict | None = None) -> Any:
        if self.read_only and method.upper() != "GET" and (method.upper(), endpoint) not in READ_ONLY_SAFE:
            # the one place every write passes
            raise CozifyHubReadOnlyError(f"{method} {endpoint} not sent: read-only mode")
        # a command the relay could not deliver ("not connected") was not carried out, so another cloud may take it
        return await self._on_any_cloud(lambda cloud: self._request_versioned(method, endpoint, data, params, cloud))

    async def _request_versioned(self, method: str, endpoint: str, data: Any, params: dict | None,
                                 cloud: str | None) -> Any:
        try:
            return await self._request_once(method, endpoint, data, params, cloud)
        except _ApiVersionGone:
            # The hub was updated and no longer serves this prefix: read its version and try once more.
            await self.refresh_version()
            try:
                return await self._request_once(method, endpoint, data, params, cloud)
            except _ApiVersionGone as err:
                raise CozifyHubConnectionError(f"The hub does not serve API {self._api_version} (410)") from err

    async def _request_once(self, method: str, endpoint: str, data: Any, params: dict | None,
                            cloud: str | None) -> Any:
        url = self._build_url(endpoint, cloud)
        # Local mode uses HTTP — no SSL needed. Cloud uses HTTPS with SSL.
        kwargs: dict = {"headers": self._headers, "json": data}
        if params:
            kwargs["params"] = params
        if self._connection_mode != CONNECTION_MODE_LOCAL:
            kwargs["ssl"] = True
        try:
            async with asyncio.timeout(self._timeout_s):
                async with self._session.request(method, url, **kwargs) as resp:
                    _LOGGER.debug("%s %s: %s", method, endpoint, resp.status)
                    if self._connection_mode != CONNECTION_MODE_LOCAL:
                        await _raise_for_relay(resp)
                    if resp.status in (401, 403):
                        raise CozifyHubAuthError(f"The hub refused the key ({resp.status})")
                    if resp.status == 408:
                        raise CozifyHubConnectionError("Hub not connected to cloud (408)")
                    if resp.status == 410:
                        raise _ApiVersionGone
                    resp.raise_for_status()
                    text = await resp.text()
                    if not text:
                        return {}
                    try:
                        parsed = await resp.json(content_type=None)
                        if isinstance(parsed, str):
                            # the relay may hand the hub's answer on as a JSON text holding the JSON: read it once more
                            try:
                                return json.loads(parsed, strict=False)
                            except ValueError:
                                pass
                        return parsed
                    except ValueError as err:
                        try:
                            # raw control characters inside a text (a line break in a name or a rule) are
                            # refused by the strict reader; the answer is otherwise fine
                            return json.loads(text, strict=False)
                        except ValueError:
                            pass
                        # the answer looks like JSON but does not parse: say where, never what (support needs the cause)
                        _LOGGER.debug("%s %s: %d characters, not valid JSON: %s", method, endpoint, len(text), err)
                        return text
        except TimeoutError as err:
            raise CozifyHubConnectionError(f"Timeout: {method} {endpoint}") from err
        except aiohttp.ClientError as err:
            raise CozifyHubConnectionError(f"{method} {endpoint}: {type(err).__name__}") from err

    # ── Reading the hub ──

    async def poll(self, timestamp: int = 0) -> dict[str, Any]:
        """What changed on the hub since ``timestamp`` (0: everything), as the hub's delta: ``timestamp`` to
        poll with next, ``full`` when it is the whole state, and ``polls``, a list of objects like
        ``{"type": "DEVICE_DELTA", "devices": {id: device}}``; an object that is None was removed."""
        return await self._request("GET", "hub/poll", params={"ts": timestamp, "cozify_uuid": POLL_CLIENT_ID})

    async def get_devices(self) -> dict[str, Any]:
        return await self._request("GET", "devices")

    async def get_rooms(self) -> dict[str, Any]:
        return await self._request("GET", "rooms")

    async def get_scenes(self) -> dict[str, Any]:
        return await self._request("GET", "scenes")

    async def get_groups(self) -> dict[str, Any]:
        return await self._request("GET", "groups")

    async def get_alarms(self) -> dict[str, Any]:
        return await self._request("GET", "alarms")

    # ── Device Commands ──

    async def device_command(self, commands: list[dict[str, Any]]) -> None:
        """Send commands as they are (``CMD_DEVICE`` with a partial state, ``CMD_DEVICE_ON`` ...)."""
        await self._request("PUT", "devices/command", commands)

    async def turn_on(self, device_id: str) -> None:
        await self.device_command([{"id": device_id, "type": "CMD_DEVICE_ON"}])

    async def turn_off(self, device_id: str) -> None:
        await self.device_command([{"id": device_id, "type": "CMD_DEVICE_OFF"}])

    async def set_light(self, device_id: str, *, is_on: bool | None = None, transition_ms: int | None = None,
                        **state: Any) -> None:
        """A light's state (``STATE_LIGHT``) in one command: brightness 0.0–1.0, colour, and how long the
        change takes (``transitionMsec``); ``is_on`` only when it is part of the change."""
        full: dict[str, Any] = {"type": "STATE_LIGHT", **state}
        if is_on is not None:
            full["isOn"] = is_on
        if transition_ms is not None:
            full["transitionMsec"] = transition_ms
        await self._set_state(device_id, full)

    async def set_brightness(self, device_id: str, brightness: float, transition_ms: int | None = None) -> None:
        """Set brightness 0.0–1.0."""
        await self.set_light(device_id, transition_ms=transition_ms, brightness=brightness)

    async def set_color_hs(self, device_id: str, hue_rad: float, saturation: float,
                            brightness: float | None = None, transition_ms: int | None = None) -> None:
        """Set color. hue in radians (0–2π), saturation 0.0–1.0."""
        state: dict[str, Any] = {"colorMode": "hs", "hue": hue_rad, "saturation": saturation}
        if brightness is not None:
            state["brightness"] = brightness
        await self.set_light(device_id, transition_ms=transition_ms, **state)

    async def set_color_temperature(self, device_id: str, kelvin: int,
                                     brightness: float | None = None, transition_ms: int | None = None) -> None:
        """Set color temperature in Kelvin."""
        state: dict[str, Any] = {"colorMode": "ct", "temperature": kelvin}
        if brightness is not None:
            state["brightness"] = brightness
        await self.set_light(device_id, transition_ms=transition_ms, **state)

    async def _set_state(self, device_id: str, state: dict[str, Any]) -> None:
        """CMD_DEVICE with a partial state. The hub ignores a state without its ``type``."""
        await self.device_command([{"id": device_id, "type": "CMD_DEVICE", "state": state}])

    async def set_target_temperature(self, device_id: str, temperature: float) -> None:
        """Thermostat setpoint in °C."""
        await self._set_state(device_id, {"type": "STATE_THERMOSTAT", "targetTemp": temperature})

    async def set_shutter_lift(self, device_id: str, lift_pct: int) -> None:
        """Shutter lift 0–100, 0 = open, 100 = closed."""
        await self._set_state(device_id, {"type": "STATE_SHUTTER", "liftPct": lift_pct})

    async def set_shutter_tilt(self, device_id: str, tilt_pct: int) -> None:
        """Shutter tilt 0–100."""
        await self._set_state(device_id, {"type": "STATE_SHUTTER", "tiltPct": tilt_pct})

    async def set_shutter_open(self, device_id: str, is_open: bool) -> None:
        """Open or close a shutter that has no position (isOn means open)."""
        await self._set_state(device_id, {"type": "STATE_SHUTTER", "isOn": is_open})

    async def set_ventilation(self, device_id: str, *, mode: int | None = None, fan_mode: int | None = None,
                              fireplace: bool | None = None) -> None:
        """Ventilation unit: mode TRAVELING 1, AWAY 2, HOME 3, BOOST 4; fanMode MIN 1 … MAX 5, AUTO 6;
        the fireplace function on or off."""
        state: dict[str, Any] = {"type": "STATE_VENTILATION"}
        if mode is not None:
            state["mode"] = mode
        if fan_mode is not None:
            state["fanMode"] = fan_mode
        if fireplace is not None:
            state["fn_fireplace"] = fireplace
        await self._set_state(device_id, state)

    async def set_valve_position(self, device_id: str, fraction: float) -> None:
        """Valve opening as a fraction 0–1."""
        await self._set_state(device_id, {"type": "STATE_VALVE", "openPct": fraction})

    # ── Scene Commands ──

    async def scene_command(self, scene_id: str, on: bool = True) -> None:
        """Switch a scene on or off in the hub."""
        await self._request("PUT", "scenes/command",
                            [{"id": scene_id, "type": "CMD_SCENE_ON" if on else "CMD_SCENE_OFF"}])

    async def activate_scene(self, scene_id: str) -> None:
        await self.scene_command(scene_id, True)

    # ── Rule Commands ──

    async def rules(self) -> dict[str, Any]:
        return await self._request("GET", "rules")

    async def rule_command(self, rule_id: str, on: bool) -> None:
        """Enable or disable a rule in the hub."""
        await self._request("PUT", "rules/command",
                            [{"id": rule_id, "type": "RULE_ON_COMMAND" if on else "RULE_OFF_COMMAND"}])

    async def delete_rule(self, rule_id: str) -> None:
        await self._request("DELETE", "rules", params={"ruleId": rule_id})

    async def rule_templates(self) -> Any:
        return await self._request("GET", "rules/templates")

    async def install_rule_template(self, source: str) -> Any:
        """Install a custom rule. Installing a type that exists DELETES its instances (see ``rules.py``)."""
        return await self._request("POST", "rules/template", params={"ruleLogic": source})

    async def rule_log(self, rule_type: str | None = None) -> Any:
        return await self._request("GET", "rules/log", params={"ruleType": rule_type} if rule_type else None)

    async def rule_proposals(self, device_ids: list[str], room: str | None, max_num: int = 5) -> Any:
        """The rules the hub suggests for some devices (a POST that changes nothing on the hub)."""
        command: dict[str, Any] = {"type": "CMD_GET_PROPOSALS", "deviceIds": device_ids, "maxNum": max_num}
        if room:
            command["room"] = room
        return await self._request("POST", "rules/proposals", [command])

    async def save_rule(self, config: dict[str, Any], on_config: dict[str, Any] | None = None) -> Any:
        body = {"rules": [config], "onConfiguration": on_config or {"type": "RULE_ON_CFG", "scenes": [], "timers": []}}
        return await self._request("PUT", "rules", body)


class CozifyHubAuth:
    """Sign in to the Cozify cloud and get the hubs' keys."""

    def __init__(self, session: aiohttp.ClientSession,
                 api_environment: str = API_ENVIRONMENT_PRODUCTION, hub_version: str | None = None,
                 timeout: aiohttp.ClientTimeout = TIMEOUT) -> None:
        self._session = session
        self._urls = cloud_urls(hub_version, api_environment)
        self._timeout = timeout  # per cloud address; shorter where a caller has a budget (setup)
        self.all_keys_answered = True  # whether every cloud address answered the last get_all_hub_keys

    async def _call(self, method: str, path: str, *, data: str | None = None,
                    headers: dict | None = None, as_json: bool = False,
                    accept: Callable[[Any], bool] | None = None) -> Any:
        """Call the cloud, trying the other address if the first refuses the path, fails or does not answer
        (the account and the sign-in are the same on both); the one that answers stays first."""
        urls = list(self._urls)
        error: CozifyHubConnectionError | None = None
        for base in urls:
            last = base == urls[-1]
            try:
                async with self._session.request(method, f"{base}{path}", data=data,
                                                 headers=headers or {}, timeout=self._timeout) as resp:
                    status = resp.status
                    if status in (401, 403, 404, 408) or status >= 500:
                        if not last:
                            continue
                    if status in (400, 401, 403):
                        raise CozifyHubAuthError(f"The Cozify cloud refused the request ({status})")
                    resp.raise_for_status()
                    answer = await resp.json(content_type=None) if as_json else await resp.text()
                    if accept is not None and not accept(answer):   # 200, but not the answer: try the other
                        raise ValueError("an answer of the wrong shape")
                    self._urls = [base] + [url for url in urls if url != base]
                    return answer
            except TimeoutError as err:
                error = CozifyHubConnectionError("Timeout calling the Cozify cloud")
                error.__cause__ = err
            except aiohttp.ClientResponseError as err:
                error = CozifyHubConnectionError(f"The Cozify cloud answered {err.status}")
                error.__cause__ = err
            except aiohttp.ClientError as err:
                error = CozifyHubConnectionError(f"Cozify cloud: {type(err).__name__}")
                error.__cause__ = err
            except ValueError as err:   # an empty or garbled body where JSON was expected
                error = CozifyHubConnectionError("The Cozify cloud answered something unreadable")
                error.__cause__ = err
            _LOGGER.debug("Cozify cloud %s: %s", base, error)
        raise error or CozifyHubConnectionError("No Cozify cloud address answered")

    async def request_otp(self, email: str) -> None:
        """Ask the cloud to mail a one-time sign-in code."""
        await self._call("POST", f"/user/requestlogin?{urlencode({'email': email})}")

    async def verify_otp(self, email: str, otp: str) -> str:
        """Sign in with the one-time code; returns the cloud token."""
        token = await self._call(
            "POST", "/user/emaillogin",
            data=urlencode({"email": email, "password": otp}),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        return token.strip().strip('"')

    async def refresh_session(self, cloud_token: str) -> str:
        """A new cloud token for a valid one (``GET /user/refreshsession``; the classic cloud and One alike).

        Every cloud address is asked at once and the first new token wins (the others are cancelled), so a cloud
        that does not answer costs no more than one timeout. Raises CozifyHubAuthError when a cloud refuses the
        token and none gives a new one.
        """
        async def ask(base: str) -> str:
            try:
                async with self._session.get(f"{base}/user/refreshsession", headers={"Authorization": cloud_token},
                                             timeout=self._timeout) as resp:
                    if resp.status in (400, 401, 403):
                        raise CozifyHubAuthError(f"The Cozify cloud refused the sign-in ({resp.status})")
                    resp.raise_for_status()
                    token = (await resp.text()).strip().strip('"')
            except TimeoutError as err:
                raise CozifyHubConnectionError("Timeout calling the Cozify cloud") from err
            except aiohttp.ClientError as err:
                raise CozifyHubConnectionError(f"Cozify cloud: {type(err).__name__}") from err
            if token.count(".") != 2:
                raise CozifyHubConnectionError("The Cozify cloud answered something that is not a token")
            return token

        tasks = [asyncio.create_task(ask(base)) for base in self._urls]
        pending: set[asyncio.Task] = set(tasks)
        errors: list[BaseException] = []
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task.exception() is None:
                        return task.result()
                    errors.append(task.exception())
        finally:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in tasks:
                if task.done() and not task.cancelled():
                    task.exception()
        raise next((e for e in errors if isinstance(e, CozifyHubAuthError)), None) or errors[0]

    async def get_hub_keys(self, cloud_token: str) -> dict[str, str]:
        """The account's hubs: hub id → hub key."""
        answer = await self._call("GET", "/user/hubkeys", headers={"Authorization": cloud_token}, as_json=True,
                                  accept=lambda a: isinstance(a, dict))
        return {k: v for k, v in answer.items() if isinstance(k, str) and isinstance(v, str) and v}

    async def get_all_hub_keys(self, cloud_token: str, into: dict[str, str] | None = None,
                               wanted: Collection[str] | None = None) -> dict[str, str]:
        """The account's hub keys from every cloud address, merged: each cloud lists the hubs that talk to it.
        An address that fails is skipped.

        The addresses are asked at once. Keys go into ``into`` as each address answers, so a caller cancelled at
        its deadline keeps what had come. With ``wanted`` the call ends as soon as every wanted hub has a key.
        """
        keys: dict[str, str] = {} if into is None else into
        wanted = set(wanted or ())
        self.all_keys_answered = True

        async def ask(base: str) -> None:
            try:
                async with self._session.get(f"{base}/user/hubkeys", headers={"Authorization": cloud_token},
                                             timeout=self._timeout) as resp:
                    if resp.status < 400:
                        answer = await resp.json(content_type=None)
                        if not isinstance(answer, dict):  # null, a list, a number: not an answer
                            raise ValueError("not a key list")
                        for hub_id, key in answer.items():
                            if isinstance(hub_id, str) and isinstance(key, str) and key:
                                keys.setdefault(hub_id, key)
                    else:
                        self.all_keys_answered = False
            except (TimeoutError, aiohttp.ClientError, ValueError) as err:
                _LOGGER.debug("Hub keys from %s: %s", base, err)
                self.all_keys_answered = False

        tasks = [asyncio.create_task(ask(base)) for base in self._urls]
        pending: set[asyncio.Task] = set(tasks)
        try:
            while pending and not (wanted and wanted <= keys.keys()):
                _, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        return keys

    async def get_lan_addresses(self, cloud_token: str) -> list[str]:
        """Candidate LAN addresses of hubs, from every cloud address, merged (``GET /hub/lan_ip``).

        The cloud answers with the LAN addresses the hubs behind the caller's public address last reported, without
        saying which hub is which or whose it is: each address must be identified with the hub's local /hub. Only
        IPv4 addresses are kept; an address that fails or answers something else adds nothing.
        """
        found: list[str] = []
        for base in self._urls:
            try:
                async with self._session.get(f"{base}/hub/lan_ip", headers={"Authorization": cloud_token},
                                             timeout=TIMEOUT) as resp:
                    if resp.status >= 400:
                        # One answers 401 here with a user's token: no candidates from it
                        _LOGGER.debug("LAN addresses from %s: none (%s)", base, resp.status)
                        continue
                    answer = await resp.json(content_type=None)
            except (TimeoutError, aiohttp.ClientError, ValueError) as err:
                _LOGGER.debug("LAN addresses from %s: none (%s)", base, type(err).__name__)
                continue
            addresses = [a for a in (_ipv4(v) for v in (answer if isinstance(answer, list) else [])) if a]
            _LOGGER.debug("LAN addresses from %s: %d candidate(s)", base, len(addresses))
            found.extend(a for a in addresses if a not in found)
        return found

    # where the last search that hit its deadline stopped, per set of hubs looked for: the next one starts there
    _search_resume: dict[frozenset[str], int] = {}

    async def find_hubs(self, cloud_token: str, wanted: Collection[str] | None = None,
                        ) -> dict[str, tuple[str, dict[str, Any]]]:
        """The hubs answering at the cloud's candidate LAN addresses: hub id → (address, its local /hub answer).

        The candidates are asked who they are newest first (the end of the cloud's list), up to SEARCH_CONCURRENCY at
        a time, each for at most SEARCH_PROBE_TIMEOUT, and the search ends after SEARCH_DEADLINE_S. With ``wanted``
        it ends as soon as every wanted hub has answered. A search that hits the deadline leaves the candidates it did
        not start for the next search of the same hubs to start with. For a hub that answers at several addresses,
        the newest is kept.
        """
        addresses = await self.get_lan_addresses(cloud_token)
        wanted = set(wanted or ())
        key = frozenset(wanted)
        order = addresses[::-1]
        resume = CozifyHubAuth._search_resume.pop(key, 0) % len(order) if order else 0
        order = order[resume:] + order[:resume]
        answers: dict[str, dict[str, Any]] = {}
        started: set[str] = set()
        all_found = asyncio.Event()
        gate = asyncio.Semaphore(SEARCH_CONCURRENCY)

        async def probe(address: str) -> None:
            async with gate:
                if all_found.is_set():
                    return
                started.add(address)
                info = await self.get_hub_info_local(address, timeout=SEARCH_PROBE_TIMEOUT)
            answers[address] = info
            if hub_id := info.get("hubId"):
                _LOGGER.debug("Candidate %s: hub %s", address, hub_id)
            else:
                _LOGGER.debug("Candidate %s: not a hub (%s)", address,
                              "something else answers" if info.get("reachable") else "no answer")
            if wanted and wanted <= {i.get("hubId") for i in answers.values()}:
                all_found.set()

        if order:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + SEARCH_DEADLINE_S
            probes = [asyncio.create_task(probe(address)) for address in order]
            stop = asyncio.create_task(all_found.wait())
            pending: set[asyncio.Task] = set(probes)
            try:
                while pending and not all_found.is_set() and (left := deadline - loop.time()) > 0:
                    _, pending = await asyncio.wait({*pending, stop}, timeout=left,
                                                    return_when=asyncio.FIRST_COMPLETED)
                    pending.discard(stop)
            finally:
                rest = [task for task in (*probes, stop) if not task.done()]
                for task in rest:
                    task.cancel()
                await asyncio.gather(*rest, return_exceptions=True)
            deadline_hit = not all_found.is_set() and len(answers) < len(order)
            if deadline_hit and len(started) < len(order):
                CozifyHubAuth._search_resume[key] = (resume + len(started)) % len(order)
            _LOGGER.debug("Asked %d of %d candidate(s)%s", len(answers), len(order),
                          ": deadline reached" if deadline_hit else
                          ": the hub looked for answered" if len(answers) < len(order) else "")
        found: dict[str, tuple[str, dict[str, Any]]] = {}
        for address in addresses[::-1]:
            info = answers.get(address)
            if info and (hub_id := info.get("hubId")):
                found.setdefault(hub_id, (address, info))
        return found

    async def get_hub_info_remote(self, cloud_token: str, hub_key: str) -> tuple[str, dict[str, Any]]:
        """The hub's own description through the cloud relay (``GET …/hub/remote/hub``), asking every cloud address
        at once: a hub is connected to one of them. Returns (the cloud address that answered, its answer) as soon as
        one names a hub; the others are cancelled.

        When none does, raises the most telling refusal: no remote use (402) before no role or an inactive hub (403),
        before a hub not connected (400/408), before a cloud that does not answer.
        """
        headers = {"Authorization": cloud_token, "X-Hub-Key": hub_key, "Accept": "application/json"}

        async def ask(base: str) -> dict[str, Any]:
            try:
                async with asyncio.timeout(RELAY_TIMEOUT_S):
                    async with self._session.get(f"{base}/hub/remote/hub", headers=headers) as resp:
                        await _raise_for_relay(resp)
                        resp.raise_for_status()
                        info = await resp.json(content_type=None)
            except TimeoutError as err:
                raise CozifyHubOffline("Timeout through the Cozify cloud relay") from err
            except aiohttp.ClientError as err:
                raise CozifyHubConnectionError(f"Cozify cloud relay: {type(err).__name__}") from err
            except ValueError as err:
                raise CozifyHubConnectionError("The Cozify cloud relay answered something unreadable") from err
            if not isinstance(info, dict) or not isinstance(info.get("hubId"), str):
                raise CozifyHubConnectionError("The Cozify cloud relay did not answer as a hub")
            return info

        tasks = {asyncio.create_task(ask(base)): base for base in self._urls}
        pending: set[asyncio.Task] = set(tasks)
        errors: list[BaseException] = []
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if (error := task.exception()) is None:
                        _LOGGER.debug("Relay through %s: hub %s", tasks[task], task.result()["hubId"])
                        return tasks[task], task.result()
                    _LOGGER.debug("Relay through %s: %s", tasks[task], error)
                    errors.append(error)
        finally:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in tasks:  # a failure that finished alongside the answer is not left unretrieved
                if task.done() and not task.cancelled():
                    task.exception()
        for kind in (CozifyHubRemoteNotAllowed, CozifyHubRemoteRefused, CozifyHubAuthError, CozifyHubOffline):
            if refusal := next((e for e in errors if isinstance(e, kind)), None):
                raise refusal
        if refusal := next((e for e in errors if isinstance(e, CozifyHubApiError)), None):
            raise refusal
        raise errors[0] if errors else CozifyHubConnectionError("No Cozify cloud address answered")

    async def get_hub_info_local(self, hub_host: str, timeout: aiohttp.ClientTimeout = LOCAL_INFO_TIMEOUT,
                                 ) -> dict[str, Any]:
        """The hub's own description from its local /hub endpoint (no key needed)."""
        url = f"http://{hub_host}:{COZIFY_LOCAL_API_PORT}/hub"
        try:
            async with self._session.get(url, timeout=timeout) as resp:
                if resp.status < 400:
                    data = await resp.json(content_type=None)
                    if isinstance(data, dict):
                        if not isinstance(data.get("hubId"), str):  # another service may answer at a candidate
                            data.pop("hubId", None)
                        return {"online": True, "reachable": True, **data}
                return {"online": False, "reachable": True}  # something answers, but not as a hub
        except ValueError:
            return {"online": False, "reachable": True}
        except (TimeoutError, aiohttp.ClientError):
            return {"online": False, "reachable": False}
