"""Cozify HUB API client."""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import logging
import uuid
from collections.abc import Callable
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


def token_expiry(token: str | None) -> float | None:
    """The ``exp`` claim (seconds since the epoch) of a cloud token or hub key, or None when it has none."""
    exp = hub_key_claims(token or "").get("exp")
    try:
        return float(exp) if exp is not None and not isinstance(exp, bool) else None
    except (TypeError, ValueError):
        return None


def hub_mac(hub_id: str | None) -> str | None:
    """The hub's MAC address (12 lowercase hex digits) from its id, or None.

    A hub id is a version 1 UUID whose node field is the hub's network MAC address (``...-f8dc7a35d42b``),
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
        self._cloud_base_url = cloud_urls(hub_version, api_environment)[0]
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

    def update_credentials(self, *, hub_token: str | None = None, cloud_token: str | None = None) -> None:
        """Use a renewed hub key and/or cloud token from now on."""
        if hub_token:
            self._hub_token = hub_token
        if cloud_token and self._connection_mode != CONNECTION_MODE_LOCAL:
            self._cloud_token = cloud_token

    def _set_hub_version(self, hub_version: str | None) -> None:
        self.hub_version = hub_version
        self._api_version = api_version(hub_version)
        self._cloud_base_url = cloud_urls(hub_version, self._api_environment)[0]

    @property
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            headers["Authorization"] = self._hub_token
        else:
            headers["Authorization"] = self._cloud_token
            headers["X-Hub-Key"] = self._hub_token
        return headers

    def _build_url(self, endpoint: str) -> str:
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            return f"http://{self._hub_host}:{COZIFY_LOCAL_API_PORT}/cc/{self._api_version}/{endpoint}"
        return f"{self._cloud_base_url}/hub/remote/cc/{self._api_version}/{endpoint}"

    async def get_hub_info(self) -> dict[str, Any]:
        """The hub's own description (id, name, version): local ``/hub`` needs no key, the relay needs both."""
        if self._connection_mode == CONNECTION_MODE_LOCAL:
            url = f"http://{self._hub_host}:{COZIFY_LOCAL_API_PORT}/hub"
            kwargs: dict = {}
        else:
            url = f"{self._cloud_base_url}/hub/remote/hub"
            kwargs = {"headers": self._headers, "ssl": True}
        try:
            async with asyncio.timeout(15):
                async with self._session.get(url, **kwargs) as resp:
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
        try:
            return await self._request_once(method, endpoint, data, params)
        except _ApiVersionGone:
            # The hub was updated and no longer serves this prefix: read its version and try once more.
            await self.refresh_version()
            try:
                return await self._request_once(method, endpoint, data, params)
            except _ApiVersionGone as err:
                raise CozifyHubConnectionError(f"The hub does not serve API {self._api_version} (410)") from err

    async def _request_once(self, method: str, endpoint: str, data: Any = None, params: dict | None = None) -> Any:
        url = self._build_url(endpoint)
        # Local mode uses HTTP — no SSL needed. Cloud uses HTTPS with SSL.
        kwargs: dict = {"headers": self._headers, "json": data}
        if params:
            kwargs["params"] = params
        if self._connection_mode != CONNECTION_MODE_LOCAL:
            kwargs["ssl"] = True
        try:
            async with asyncio.timeout(15):
                async with self._session.request(method, url, **kwargs) as resp:
                    _LOGGER.debug("%s %s: %s", method, endpoint, resp.status)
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
                        return await resp.json(content_type=None)
                    except ValueError:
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
                 api_environment: str = API_ENVIRONMENT_PRODUCTION, hub_version: str | None = None) -> None:
        self._session = session
        self._urls = cloud_urls(hub_version, api_environment)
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
                                                 headers=headers or {}, timeout=TIMEOUT) as resp:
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
        """A new cloud token for a session that is about to expire; the old token is signed out."""
        answer = await self._call("GET", "/user/refreshsession", headers={"Authorization": cloud_token})
        token = answer.strip().strip('"')
        if not token or token.startswith("{"):
            raise CozifyHubAuthError("The Cozify cloud did not renew the session")
        try:
            await self._call("PUT", "/user/logout", headers={"Authorization": cloud_token})
        except CozifyHubApiError as err:  # the new token is already valid
            _LOGGER.debug("The old cloud token could not be signed out: %s", err)
        return token

    async def get_hub_keys(self, cloud_token: str) -> dict[str, str]:
        """The account's hubs: hub id → hub key."""
        answer = await self._call("GET", "/user/hubkeys", headers={"Authorization": cloud_token}, as_json=True,
                                  accept=lambda a: isinstance(a, dict))
        return {k: v for k, v in answer.items() if isinstance(k, str) and isinstance(v, str) and v}

    async def get_all_hub_keys(self, cloud_token: str) -> dict[str, str]:
        """The account's hub keys from every cloud address, merged: each cloud lists the hubs that talk to it.
        An address that fails is skipped."""
        keys: dict[str, str] = {}
        self.all_keys_answered = True
        for base in self._urls:
            try:
                async with self._session.get(f"{base}/user/hubkeys", headers={"Authorization": cloud_token},
                                             timeout=TIMEOUT) as resp:
                    if resp.status < 400:
                        answer = await resp.json(content_type=None)
                        if not isinstance(answer, dict):  # null, a list, a number: not an answer
                            raise ValueError("not a key list")
                        keys.update({k: v for k, v in answer.items() if isinstance(k, str) and isinstance(v, str) and v})
                    else:
                        self.all_keys_answered = False
            except (TimeoutError, aiohttp.ClientError, ValueError) as err:
                _LOGGER.debug("Hub keys from %s: %s", base, err)
                self.all_keys_answered = False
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
                        _LOGGER.debug("LAN addresses from %s: %s", base, resp.status)
                        continue
                    answer = await resp.json(content_type=None)
            except (TimeoutError, aiohttp.ClientError, ValueError) as err:
                _LOGGER.debug("LAN addresses from %s: %s", base, err)
                continue
            for value in answer if isinstance(answer, list) else []:
                address = _ipv4(value)
                if address and address not in found:
                    found.append(address)
        return found

    async def get_hub_info_local(self, hub_host: str) -> dict[str, Any]:
        """The hub's own description from its local /hub endpoint (no key needed)."""
        url = f"http://{hub_host}:{COZIFY_LOCAL_API_PORT}/hub"
        try:
            async with self._session.get(url, timeout=LOCAL_INFO_TIMEOUT) as resp:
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
