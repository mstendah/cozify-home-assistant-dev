"""Fixtures for the Cozify HUB entry tests (placeholder data only)."""
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.cozify.hub.api import CozifyHubConnectionError


HUB_ID = "00000000-0000-0000-0000-000000000001"
HUB_IP = "192.0.2.75"
EMAIL = "user@example.com"
HUB_VERSION = "1.14.12.20"

# Placeholder devices in the hub API's shape (GET /cc/1.14/devices), no real installation.
DEVICES = {
    "dev-light": {"name": "Ceiling", "type": "LIGHT", "room": ["room-1"],
                  "capabilities": {"values": ["ON_OFF", "BRIGHTNESS"]},
                  "state": {"type": "STATE_LIGHT", "isOn": True, "brightness": 0.5, "reachable": True}},
    "dev-plug": {"name": "Plug", "type": "POWER_SOCKET", "room": ["room-1"],
                 "capabilities": {"values": ["ON_OFF", "MEASURE_POWER"]},
                 "state": {"type": "STATE_SOCKET", "isOn": False, "activePower": 12.5, "reachable": True}},
    "dev-multi": {"name": "Hall sensor", "type": "MULTI_SENSOR", "room": ["room-1"],
                  "capabilities": {"values": ["TEMPERATURE", "HUMIDITY", "MOTION"]},
                  "state": {"type": "STATE_MULTI_SENSOR", "temperature": 21.5, "humidity": 40, "motion": False,
                            "reachable": True}},
}
# One device per controllable platform, in the firmware's state types and units.
DEVICES.update({
    "dev-thermostat": {"name": "Floor", "type": "THERMOSTAT", "minHeatLimit": 10, "maxHeatLimit": 35,
                       "capabilities": {"type": "SET", "values": ["CONTROL_TEMPERATURE", "TEMPERATURE", "ON_OFF"]},
                       "state": {"type": "STATE_THERMOSTAT", "temperature": 20.5, "targetTemp": 22.0,
                                 "heatingDemand": 0.4, "isOn": True}},
    "dev-shutter": {"name": "Blind", "type": "SHUTTER",
                    "capabilities": {"type": "SET", "values": ["SHUTTER", "LIFT", "TILT"]},
                    "state": {"type": "STATE_SHUTTER", "liftPct": 25, "tiltPct": 10}},
    "dev-vu": {"name": "Ventilation", "type": "VENTILATION",
               "capabilities": {"type": "SET", "values": ["VU", "VU_FN_FIREPLACE", "FAN_MODE", "TEMPERATURE"]},
               "state": {"type": "STATE_VENTILATION", "mode": 3, "fanMode": 3, "fn_fireplace": False,
                         "supplyTemperature": 18.0}},
    "dev-valve": {"name": "Water", "type": "VALVE",
                  "capabilities": {"type": "SET", "values": ["VALVE"]},
                  "state": {"type": "STATE_VALVE", "openPct": 0.75}},
    "dev-ct": {"name": "Desk", "type": "LIGHT",
               "capabilities": {"type": "SET", "values": ["ON_OFF", "BRIGHTNESS", "COLOR_TEMP"]},
               "state": {"type": "STATE_LIGHT", "isOn": True, "brightness": 1.0, "colorMode": "ct",
                         "temperature": 2700, "minTemperature": 2200, "maxTemperature": 4000}},
})
# The other shapes of the same platforms: what a platform offers depends on the device's capabilities.
DEVICES.update({
    "dev-hs": {"name": "Strip", "type": "LIGHT",
               "capabilities": {"type": "SET", "values": ["ON_OFF", "BRIGHTNESS", "COLOR_HS"]},
               "state": {"type": "STATE_LIGHT", "isOn": True, "brightness": 0.2, "colorMode": "hs",
                         "hue": 3.141592653589793, "saturation": 0.5}},
    "dev-onoff": {"name": "Lamp", "type": "LIGHT", "capabilities": {"type": "SET", "values": []},
                  "state": {"type": "STATE_LIGHT", "isOn": False}},
    "dev-radiator": {"name": "Radiator", "type": "THERMOSTAT",
                     "capabilities": {"type": "SET", "values": ["CONTROL_TEMPERATURE", "TEMPERATURE"]},
                     "state": {"type": "STATE_THERMOSTAT", "temperature": 19.0, "targetTemp": 21.0}},
    "dev-awning": {"name": "Awning", "type": "SHUTTER", "capabilities": {"type": "SET", "values": ["SHUTTER"]},
                   "state": {"type": "STATE_SHUTTER", "isOn": True}},
    "dev-fan": {"name": "Exhaust", "type": "VENTILATION", "capabilities": {"type": "SET", "values": ["FAN_MODE"]},
                "state": {"type": "STATE_VENTILATION", "fanMode": 6}},
    "dev-fireplace": {"name": "Fireplace unit", "type": "VENTILATION",
                      "capabilities": {"type": "SET", "values": ["VU", "VU_FN_FIREPLACE"]},
                      "state": {"type": "STATE_VENTILATION", "mode": 3, "fn_fireplace": True}},
    "dev-away": {"name": "Away plug", "type": "POWER_SOCKET", "capabilities": {"values": ["ON_OFF"]},
                 "state": {"type": "STATE_SOCKET", "isOn": True, "reachable": False}},
})
ROOMS = {"room-1": {"id": "room-1", "name": "Hall"}}


def full_delta(timestamp, **kinds):
    """The hub's answer to a poll that holds everything: one change per kind (devices, rooms, scenes ...)."""
    names = {"devices": "DEVICE_DELTA", "rooms": "ROOM_DELTA", "scenes": "SCENE_DELTA", "groups": "GROUP_DELTA",
             "alarms": "ALARM_DELTA", "rules": "RULE_DELTA"}
    return {"type": "POLL_DELTA", "timestamp": timestamp, "full": True,
            "polls": [{"type": names[kind], kind: value} for kind, value in kinds.items()]}


@pytest.fixture
def hub_api():
    """The hub's local API, answering with the placeholder devices.

    ``poll`` reports the whole state each time, from what ``get_devices``, ``get_rooms`` ... answer, so a test
    steers the hub through those mocks (the delta handling has its own tests, at the HTTP level).
    """
    mocks = dict(
        get_devices=AsyncMock(return_value=DEVICES),
        get_rooms=AsyncMock(return_value=ROOMS),
        get_scenes=AsyncMock(return_value={}),
        get_groups=AsyncMock(return_value={}),
        get_alarms=AsyncMock(return_value={}),
        turn_on=AsyncMock(), turn_off=AsyncMock(), set_brightness=AsyncMock(),
        set_color_temperature=AsyncMock(), set_target_temperature=AsyncMock(), set_shutter_lift=AsyncMock(),
        set_shutter_tilt=AsyncMock(), set_ventilation=AsyncMock(), set_valve_position=AsyncMock(),
        set_color_hs=AsyncMock(), set_shutter_open=AsyncMock(), activate_scene=AsyncMock(),
        device_command=AsyncMock(), scene_command=AsyncMock(), rule_command=AsyncMock(), set_light=AsyncMock(),
        refresh_version=AsyncMock(return_value=None),
    )
    async def poll(timestamp=0):
        return full_delta(timestamp + 1, devices=await mocks["get_devices"](), rooms=await mocks["get_rooms"](),
                          scenes=await mocks["get_scenes"](), groups=await mocks["get_groups"](),
                          alarms=await mocks["get_alarms"]())

    mocks["poll"] = AsyncMock(side_effect=poll)
    with patch.multiple("custom_components.cozify.hub.api.CozifyHubApi", **mocks):
        yield mocks


@pytest.fixture
def cloud():
    """The Cozify cloud sign-in: code accepted, one hub on the account, the hub found at HUB_IP."""
    mocks = dict(
        request_otp=AsyncMock(),
        verify_otp=AsyncMock(return_value="cloud-token"),
        get_hub_keys=AsyncMock(return_value={HUB_ID: "hub-key"}),
        get_all_hub_keys=AsyncMock(return_value={HUB_ID: "hub-key"}),
        get_lan_addresses=AsyncMock(return_value=[]),  # nothing found on the network unless a test says so
        get_hub_info_local=AsyncMock(return_value={"reachable": True, "online": True, "hubId": HUB_ID,
                                                   "name": "Cozify HUB", "version": HUB_VERSION}),
        # the cloud relay does not reach the hub unless a test says so
        get_hub_info_remote=AsyncMock(side_effect=CozifyHubConnectionError("no relay")),
        refresh_session=AsyncMock(return_value="renewed-token"),
    )
    with patch.multiple("custom_components.cozify.hub.api.CozifyHubAuth", **mocks):
        yield mocks


def entry_data(**over):
    data = {"kind": "hub", "connection_mode": "local", "api_environment": "production", "email": EMAIL,
            "cloud_token": "cloud-token", "hub_id": HUB_ID, "hub_token": "hub-key",
            "hub_name": "Cozify HUB", "hub_host": HUB_IP}
    data.update(over)
    return data


def jwt(claims):
    """A token in the shape of the cloud's (header.payload.signature) with these claims, not signed."""
    import base64
    import json

    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJub25lIn0.{body}.signature"


HUB_URL = f"http://{HUB_IP}:8893/cc/1.14"
SCENES = {"scene-1": {"id": "scene-1", "name": "Evening"}}


class HubHttp:
    """The hub's local API at the HTTP level: the real client runs, and every command it sends is kept."""

    def __init__(self, aioclient_mock, base=HUB_URL, version=HUB_VERSION):
        self.mock = aioclient_mock
        self.base = base
        # the hub's description: local /hub, or /hub/remote/hub through the cloud
        aioclient_mock.get(f"{base.rsplit('/cc/', 1)[0]}/hub", json={"hubId": HUB_ID, "name": "Home hub",
                                                                         "version": version})
        self.answers = {"devices": DEVICES, "rooms": ROOMS, "scenes": SCENES, "groups": {}, "alarms": {}}
        self.status = {}  # endpoint -> HTTP status to answer with
        self.exc = {}  # endpoint -> exception to raise instead of answering
        self.timestamp = 1000
        self.deltas = False  # True: a poll after the first answers with the queued changes, not the whole state
        self.pending = []  # the changes the next poll reports in that case: kinds of delta
        for endpoint in self.answers:
            aioclient_mock.get(f"{base}/{endpoint}", side_effect=self._answer(endpoint))
        aioclient_mock.get(f"{base}/hub/poll", side_effect=self._poll)
        for endpoint in ("devices/command", "scenes/command", "rules/command"):
            aioclient_mock.put(f"{base}/{endpoint}", side_effect=self._answer(endpoint))

    async def _poll(self, method, url, data):
        """The delta poll: the whole state (always, or for the first poll only when ``deltas`` is set; then
        what a test queued with ``push``)."""
        from ..common import AiohttpClientMockResponse

        if "hub/poll" in self.exc:
            raise self.exc["hub/poll"]
        status = self.status.get("hub/poll", 200)
        self.timestamp += 1
        if not self.deltas or str(url.query.get("ts")) == "0":
            body = full_delta(self.timestamp, **self.answers)
        else:
            body, self.pending = {"type": "POLL_DELTA", "timestamp": self.timestamp, "full": False,
                                  "polls": self.pending}, []
        return AiohttpClientMockResponse(method, url, status=status, json=body)

    def push(self, kind, key, object_id, value):
        """Queue one change for the next poll, for example ``push("DEVICE_DELTA", "devices", id, {"state": {...}})``."""
        self.pending.append({"type": kind, key: {object_id: value}})

    def _answer(self, endpoint):
        from ..common import AiohttpClientMockResponse

        async def answer(method, url, data):
            if endpoint in self.exc:
                raise self.exc[endpoint]
            status = self.status.get(endpoint, 200)
            return AiohttpClientMockResponse(method, url, status=status, json=self.answers.get(endpoint))
        return answer

    def calls(self, method, endpoint):
        return [c for c in self.mock.mock_calls if c[0].lower() == method and str(c[1]).split("?")[0] == f"{self.base}/{endpoint}"]

    def commands(self, endpoint="devices/command"):
        """The bodies of the commands sent, oldest first."""
        return [c[2] for c in self.calls("put", endpoint)]


@pytest.fixture
def hub_http(aioclient_mock):
    return HubHttp(aioclient_mock)


async def hub_form(hass):
    """The integration's menu, then the Cozify HUB sign-in form (the email address)."""
    from homeassistant.config_entries import SOURCE_USER

    from custom_components.cozify.const import DOMAIN

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "hub"})
    # with a hub set up already, its account is offered first; the form takes another e-mail address too
    assert result["step_id"] in ("hub", "hub_account")
    return result


@pytest.fixture
def han_offline():
    """Cozify HAN entries set up without a HAN on the network (they only need to be there)."""
    from custom_components.cozify import han

    async def setup(hass, entry):
        return True

    async def unload(hass, entry):
        return True

    with patch.object(han, "async_setup_entry", setup), patch.object(han, "async_unload_entry", unload):
        yield
