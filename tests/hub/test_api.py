"""The API client against the hub and the Cozify cloud at the HTTP level: URLs, headers, bodies, and how
each failure is reported (a refused key is an authentication error, everything else a connection error)."""
import aiohttp
import pytest

from custom_components.cozify.hub.api import (
    CozifyHubApi,
    CozifyHubAuth,
    CozifyHubAuthError,
    CozifyHubConnectionError,
    api_version,
    cloud_urls,
    hub_key_claims,
    hub_mac,
    token_expiry,
)

from .conftest import HUB_IP, HUB_URL, jwt

CLOUD = "https://cloudapi.cozify.io/ui/0.2"
CLOUD_LEGACY = "https://api.cozify.fi/ui/0.2"
TEST_CLOUD = "https://testapi.cozify.fi/ui/0.2"


@pytest.fixture
async def session(hass, aioclient_mock):
    session = aioclient_mock.create_session(hass.loop)
    yield session
    await session.close()


def local(session):
    return CozifyHubApi(session, hub_token="hub-key", hub_host=HUB_IP)


# ── hub: reads ──

async def test_local_read(session, aioclient_mock):
    aioclient_mock.get(f"{HUB_URL}/devices", json={"dev-1": {"name": "One"}})
    assert await local(session).get_devices() == {"dev-1": {"name": "One"}}
    _, url, body, headers = aioclient_mock.mock_calls[0]
    assert str(url) == f"{HUB_URL}/devices" and body is None
    assert headers["Authorization"] == "hub-key"


async def test_cloud_read_goes_through_the_remote_path_with_both_keys(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/hub/remote/cc/1.14/rooms", json={})
    api = CozifyHubApi(session, hub_token="hub-key", connection_mode="cloud", cloud_token="cloud-token")
    assert await api.get_rooms() == {}
    headers = aioclient_mock.mock_calls[0][3]
    assert (headers["Authorization"], headers["X-Hub-Key"]) == ("cloud-token", "hub-key")


async def test_cloud_environment_and_unknown_environment(session, aioclient_mock):
    aioclient_mock.get(f"{TEST_CLOUD}/hub/remote/cc/1.14/scenes", json={"s": {}})
    aioclient_mock.get(f"{CLOUD}/hub/remote/cc/1.14/scenes", json={})
    dev = CozifyHubApi(session, hub_token="k", connection_mode="cloud", cloud_token="t", api_environment="development")
    assert await dev.get_scenes() == {"s": {}}
    other = CozifyHubApi(session, hub_token="k", connection_mode="cloud", cloud_token="t", api_environment="nope")
    assert await other.get_scenes() == {}  # unknown environment falls back to production


@pytest.mark.parametrize(("answer", "expected"), [
    ({"text": ""}, {}),
    ({"text": "not json"}, "not json"),
    ({"json": [1, 2]}, [1, 2]),
])
async def test_answer_bodies(session, aioclient_mock, answer, expected):
    aioclient_mock.get(f"{HUB_URL}/groups", **answer)
    assert await local(session).get_groups() == expected


@pytest.mark.parametrize(("answer", "error"), [
    ({"status": 401}, CozifyHubAuthError),
    ({"status": 403}, CozifyHubAuthError),
    ({"status": 408}, CozifyHubConnectionError),  # cloud: the hub is not connected
    ({"status": 500}, CozifyHubConnectionError),
    ({"status": 404}, CozifyHubConnectionError),
    ({"exc": TimeoutError()}, CozifyHubConnectionError),
    ({"exc": aiohttp.ClientConnectionError()}, CozifyHubConnectionError),
])
async def test_hub_failures(session, aioclient_mock, answer, error):
    aioclient_mock.get(f"{HUB_URL}/alarms", **answer)
    with pytest.raises(error):
        await local(session).get_alarms()


# ── hub: commands, in the firmware's terms ──

def _cmd(device_id, **state):
    return [{"id": device_id, "type": "CMD_DEVICE", "state": state}]


@pytest.mark.parametrize(("method", "args", "kwargs", "body"), [
    ("turn_on", ("d",), {}, [{"id": "d", "type": "CMD_DEVICE_ON"}]),
    ("turn_off", ("d",), {}, [{"id": "d", "type": "CMD_DEVICE_OFF"}]),
    ("set_brightness", ("d", 0.5), {}, _cmd("d", type="STATE_LIGHT", brightness=0.5)),
    ("set_color_hs", ("d", 1.0, 0.25), {}, _cmd("d", type="STATE_LIGHT", colorMode="hs", hue=1.0, saturation=0.25)),
    ("set_color_hs", ("d", 1.0, 0.25, 0.75), {},
     _cmd("d", type="STATE_LIGHT", colorMode="hs", hue=1.0, saturation=0.25, brightness=0.75)),
    ("set_color_temperature", ("d", 2700), {}, _cmd("d", type="STATE_LIGHT", colorMode="ct", temperature=2700)),
    ("set_color_temperature", ("d", 2700, 0.1), {},
     _cmd("d", type="STATE_LIGHT", colorMode="ct", temperature=2700, brightness=0.1)),
    ("set_target_temperature", ("d", 21.5), {}, _cmd("d", type="STATE_THERMOSTAT", targetTemp=21.5)),
    ("set_shutter_lift", ("d", 100), {}, _cmd("d", type="STATE_SHUTTER", liftPct=100)),
    ("set_shutter_tilt", ("d", 45), {}, _cmd("d", type="STATE_SHUTTER", tiltPct=45)),
    ("set_shutter_open", ("d", True), {}, _cmd("d", type="STATE_SHUTTER", isOn=True)),
    ("set_ventilation", ("d",), {"mode": 2}, _cmd("d", type="STATE_VENTILATION", mode=2)),
    ("set_ventilation", ("d",), {"mode": 4, "fan_mode": 5, "fireplace": False},
     _cmd("d", type="STATE_VENTILATION", mode=4, fanMode=5, fn_fireplace=False)),
    ("set_valve_position", ("d", 0.25), {}, _cmd("d", type="STATE_VALVE", openPct=0.25)),
])
async def test_device_commands(session, aioclient_mock, method, args, kwargs, body):
    aioclient_mock.put(f"{HUB_URL}/devices/command")
    await getattr(local(session), method)(*args, **kwargs)
    assert aioclient_mock.mock_calls[0][2] == body


async def test_scene_command(session, aioclient_mock):
    aioclient_mock.put(f"{HUB_URL}/scenes/command")
    await local(session).activate_scene("s")
    assert aioclient_mock.mock_calls[0][2] == [{"id": "s", "type": "CMD_SCENE_ON"}]


# ── cloud sign-in ──

async def test_sign_in(session, aioclient_mock):
    aioclient_mock.post(f"{CLOUD}/user/requestlogin", text="")
    aioclient_mock.post(f"{CLOUD}/user/emaillogin", text='"cloud-token"\n')
    aioclient_mock.get(f"{CLOUD}/user/hubkeys", json={"hub-1": "key-1"})
    auth = CozifyHubAuth(session)
    await auth.request_otp("user+tag@example.com")
    assert await auth.verify_otp("user@example.com", "123456") == "cloud-token"
    assert await auth.get_hub_keys("cloud-token") == {"hub-1": "key-1"}
    (_, otp_url, _, _), (_, _, login_body, login_headers), (_, _, _, keys_headers) = aioclient_mock.mock_calls
    assert otp_url.query["email"] == "user+tag@example.com"  # encoded, not pasted into the URL
    assert login_body == "email=user%40example.com&password=123456"
    assert login_headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert keys_headers["Authorization"] == "cloud-token"


@pytest.mark.parametrize("answer", [{"status": 401}, {"status": 403}, {"status": 404}, {"status": 408},
                                    {"status": 503}, {"exc": TimeoutError()}, {"exc": aiohttp.ClientConnectionError()}])
async def test_the_fallback_address_is_tried_when_the_main_one_refuses_or_fails(session, aioclient_mock, answer):
    aioclient_mock.get(f"{CLOUD}/user/hubkeys", **answer)
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/hubkeys", json={"hub-1": "key-1"})
    auth = CozifyHubAuth(session)
    assert await auth.get_hub_keys("t") == {"hub-1": "key-1"}
    assert auth._urls[0] == CLOUD_LEGACY  # the cloud that answered stays first


async def test_both_clouds_failing_is_a_connection_error(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/user/hubkeys", exc=aiohttp.ClientConnectionError())
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/hubkeys", status=503)
    with pytest.raises(CozifyHubConnectionError):
        await CozifyHubAuth(session).get_hub_keys("t")


@pytest.mark.parametrize(("answer", "error"), [
    ({"status": 400}, CozifyHubAuthError),
    ({"status": 401}, CozifyHubAuthError),
    ({"status": 403}, CozifyHubAuthError),
    ({"status": 404}, CozifyHubConnectionError),
    ({"status": 500}, CozifyHubConnectionError),
    ({"exc": TimeoutError()}, CozifyHubConnectionError),
    ({"exc": aiohttp.ClientConnectionError()}, CozifyHubConnectionError),
])
async def test_cloud_failures(session, aioclient_mock, answer, error):
    aioclient_mock.post(f"{TEST_CLOUD}/user/emaillogin", **answer)  # the test cloud has no fallback
    with pytest.raises(error):
        await CozifyHubAuth(session, "development").verify_otp("user@example.com", "000000")


async def test_cloud_main_address_refuses_and_fallback_fails(session, aioclient_mock):
    aioclient_mock.post(f"{CLOUD}/user/requestlogin", status=404)
    aioclient_mock.post(f"{CLOUD_LEGACY}/user/requestlogin", status=401)
    with pytest.raises(CozifyHubAuthError):
        await CozifyHubAuth(session).request_otp("user@example.com")


# ── the hub's own description ──

async def test_local_hub_info(session, aioclient_mock):
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"hubId": "hub-1", "name": "Cozify HUB"})
    info = await CozifyHubAuth(session).get_hub_info_local(HUB_IP)
    assert info == {"online": True, "reachable": True, "hubId": "hub-1", "name": "Cozify HUB"}
    assert "Authorization" not in (aioclient_mock.mock_calls[0][3] or {})  # no key needed


@pytest.mark.parametrize(("answer", "expected"), [
    ({"status": 503}, {"online": False, "reachable": True}),
    ({"exc": TimeoutError()}, {"online": False, "reachable": False}),
    ({"exc": aiohttp.ClientConnectionError()}, {"online": False, "reachable": False}),
    ({"text": "<html>a router</html>"}, {"online": False, "reachable": True}),  # answers, but not as a hub
    ({"json": ["not", "a", "hub"]}, {"online": False, "reachable": True}),
    ({"json": {"hubId": ["x"], "name": "a service"}}, {"online": True, "reachable": True, "name": "a service"}),
])
async def test_local_hub_info_failures(session, aioclient_mock, answer, expected):
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", **answer)
    assert await CozifyHubAuth(session).get_hub_info_local(HUB_IP) == expected


# ── firmware version: hub API prefix and cloud ──

@pytest.mark.parametrize(("version", "prefix", "first"), [
    ("1.14.9.3", "1.14", CLOUD_LEGACY),
    ("1.14.12.20", "1.14", CLOUD_LEGACY),
    ("1.14.15.0", "1.14", CLOUD),
    ("1.15.1", "1.15", CLOUD),
    ("2.0", "2.0", CLOUD),
    (None, "1.14", CLOUD),
    ("garbage", "1.14", CLOUD),
    ("7", "1.14", CLOUD),
])
def test_version_picks_the_api_prefix_and_the_cloud(version, prefix, first):
    assert api_version(version) == prefix
    urls = cloud_urls(version)
    assert urls[0] == first and set(urls) == {CLOUD, CLOUD_LEGACY}
    assert cloud_urls(version, "development") == [TEST_CLOUD]


async def test_local_requests_use_the_prefix_of_the_hub_version(session, aioclient_mock):
    aioclient_mock.get(f"http://{HUB_IP}:8893/cc/1.15/devices", json={"d": {}})
    api = CozifyHubApi(session, hub_token="k", hub_host=HUB_IP, hub_version="1.15.2.1")
    assert await api.get_devices() == {"d": {}}


async def test_cloud_relay_of_an_older_hub_goes_to_its_cloud(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD_LEGACY}/hub/remote/cc/1.14/rooms", json={"r": {}})
    api = CozifyHubApi(session, hub_token="k", connection_mode="cloud", cloud_token="t", hub_version="1.14.12.20")
    assert await api.get_rooms() == {"r": {}}


async def test_gone_rereads_the_version_and_retries(session, aioclient_mock):
    aioclient_mock.get(f"{HUB_URL}/devices", status=410)
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"hubId": "h", "version": "1.15.0.4"})
    aioclient_mock.get(f"http://{HUB_IP}:8893/cc/1.15/devices", json={"d": {}})
    api = local(session)
    assert await api.get_devices() == {"d": {}}
    assert api.hub_version == "1.15.0.4"


async def test_gone_again_is_a_connection_error(session, aioclient_mock):
    aioclient_mock.get(f"{HUB_URL}/devices", status=410)
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"hubId": "h", "version": "1.14.16.0"})
    with pytest.raises(CozifyHubConnectionError, match="410"):
        await local(session).get_devices()


@pytest.mark.parametrize("answer", [{"status": 500}, {"exc": aiohttp.ClientError()}, {"exc": TimeoutError()}])
async def test_gone_and_the_description_unreadable(session, aioclient_mock, answer):
    aioclient_mock.get(f"{HUB_URL}/devices", status=410)
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", **answer)
    with pytest.raises(CozifyHubConnectionError):
        await local(session).get_devices()


async def test_hub_description_through_the_relay(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/hub/remote/hub", json={"hubId": "h", "version": "1.14.15.2"})
    api = CozifyHubApi(session, hub_token="hub-key", connection_mode="cloud", cloud_token="cloud-token")
    assert await api.refresh_version() == "1.14.15.2"
    headers = aioclient_mock.mock_calls[0][3]
    assert (headers["Authorization"], headers["X-Hub-Key"]) == ("cloud-token", "hub-key")


async def test_sign_in_stays_on_the_cloud_that_answered(session, aioclient_mock):
    aioclient_mock.post(f"{CLOUD}/user/requestlogin", status=404)
    aioclient_mock.post(f"{CLOUD_LEGACY}/user/requestlogin", text="")
    aioclient_mock.post(f"{CLOUD_LEGACY}/user/emaillogin", text="tok")
    auth = CozifyHubAuth(session)
    await auth.request_otp("user@example.com")
    assert await auth.verify_otp("user@example.com", "123") == "tok"
    assert [str(call[1]).split("/ui/")[0] for call in aioclient_mock.mock_calls] == [
        "https://cloudapi.cozify.io", "https://api.cozify.fi", "https://api.cozify.fi"]


async def test_sign_in_for_an_older_hub_starts_on_its_cloud(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/hubkeys", json={"h": "k"})
    assert await CozifyHubAuth(session, hub_version="1.14.9.1").get_hub_keys("t") == {"h": "k"}


# ── finding hubs: key claims, LAN addresses, every cloud's keys ──

def test_hub_key_claims():
    import base64
    import json
    claims = {"hub_id": "00000000-0000-0000-0000-000000000001", "hub_name": "Home", "role": 32}
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    assert hub_key_claims(f"eyJhbGciOiJIUzUxMiJ9.{payload}.c2ln") == claims
    assert hub_key_claims("not-a-jwt") == {}
    assert hub_key_claims("a.!!!.c") == {}
    assert hub_key_claims("a.WzFd.c") == {}  # [1]: not claims
    assert hub_key_claims(None) == {}


async def test_lan_addresses_from_both_clouds_merged(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/hub/lan_ip", json=["192.0.2.10", None, "fe80::1", "garbage", 7, " 192.0.2.11 "])
    aioclient_mock.get(f"{CLOUD_LEGACY}/hub/lan_ip", json=["192.0.2.11", "192.0.2.12"])
    found = await CozifyHubAuth(session).get_lan_addresses("cloud-token")
    assert found == ["192.0.2.10", "192.0.2.11", "192.0.2.12"]
    assert all(call[3]["Authorization"] == "cloud-token" for call in aioclient_mock.mock_calls)


@pytest.mark.parametrize("legacy", [{"status": 404}, {"exc": aiohttp.ClientConnectionError()}, {"text": "nope"},
                                    {"json": {"not": "a list"}}])
async def test_lan_addresses_a_cloud_that_fails_adds_nothing(session, aioclient_mock, legacy):
    aioclient_mock.get(f"{CLOUD}/hub/lan_ip", json=["192.0.2.10"])
    aioclient_mock.get(f"{CLOUD_LEGACY}/hub/lan_ip", **legacy)
    assert await CozifyHubAuth(session).get_lan_addresses("cloud-token") == ["192.0.2.10"]


@pytest.mark.parametrize(("legacy", "answered"), [
    ({"json": {"hub-2": "key-2"}}, True),
    ({"status": 500}, False),
    ({"exc": aiohttp.ClientConnectionError()}, False),
    ({"json": ["not", "keys"]}, False),
    ({"json": None}, False),
    ({"json": 0}, False),
    ({"json": {"hub-2": "key-2", "hub-3": ["not a key"]}}, True),
])
async def test_every_clouds_keys_and_whether_all_answered(session, aioclient_mock, legacy, answered):
    aioclient_mock.get(f"{CLOUD}/user/hubkeys", json={"hub-1": "key-1"})
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/hubkeys", **legacy)
    auth = CozifyHubAuth(session)
    keys = await auth.get_all_hub_keys("cloud-token")
    assert keys == ({"hub-1": "key-1", "hub-2": "key-2"} if answered else {"hub-1": "key-1"})
    assert auth.all_keys_answered is answered


@pytest.mark.parametrize(("answer", "expected"), [
    ({"json": {"hub-1": "key-1", "hub-2": None, "hub-3": "", "hub-4": 5}}, {"hub-1": "key-1"}),
    ({"json": ["not", "keys"]}, CozifyHubConnectionError),
    ({"json": None}, CozifyHubConnectionError),
    ({"text": "<html>maintenance</html>"}, CozifyHubConnectionError),
])
async def test_a_key_list_is_checked(session, aioclient_mock, answer, expected):
    aioclient_mock.get(f"{CLOUD}/user/hubkeys", **answer)
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/hubkeys", **answer)   # an unreadable answer tries the other cloud
    if isinstance(expected, dict):
        assert await CozifyHubAuth(session).get_hub_keys("t") == expected
    else:
        with pytest.raises(expected):
            await CozifyHubAuth(session).get_hub_keys("t")


@pytest.mark.parametrize("answer", [{"json": None}, {"json": ["a", "list"]}, {"text": "<html>maintenance</html>"}])
async def test_a_malformed_key_list_tries_the_other_cloud(session, aioclient_mock, answer):
    aioclient_mock.get(f"{CLOUD}/user/hubkeys", **answer)
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/hubkeys", json={"hub-1": "key-1"})
    assert await CozifyHubAuth(session).get_hub_keys("t") == {"hub-1": "key-1"}


# ── delta poll, credentials, the hub's MAC address ──

async def test_poll_asks_for_what_changed_since_a_timestamp(session, aioclient_mock):
    aioclient_mock.get(f"{HUB_URL}/hub/poll", json={"timestamp": 5, "full": False, "polls": []})
    assert await local(session).poll(1234) == {"timestamp": 5, "full": False, "polls": []}
    _, url, _, headers = aioclient_mock.mock_calls[0]
    assert url.path == "/cc/1.14/hub/poll" and dict(url.query) == {"ts": "1234", "cozify_uuid": "home-assistant"}
    assert headers["Authorization"] == "hub-key"
    await local(session).poll()
    assert aioclient_mock.mock_calls[1][1].query["ts"] == "0"  # no timestamp: everything


async def test_poll_through_the_cloud_relay(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/hub/remote/cc/1.14/hub/poll", json={"polls": []})
    api = CozifyHubApi(session, hub_token="hub-key", connection_mode="cloud", cloud_token="cloud-token")
    assert await api.poll(7) == {"polls": []}
    assert aioclient_mock.mock_calls[0][1].query["ts"] == "7"


async def test_a_poll_the_hub_does_not_serve_any_more_is_read_again_with_the_new_version(session, aioclient_mock):
    aioclient_mock.get(f"{HUB_URL}/hub/poll", status=410)
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"version": "1.15.0.1"})
    aioclient_mock.get(f"http://{HUB_IP}:8893/cc/1.15/hub/poll", json={"polls": [], "timestamp": 2})
    assert (await local(session).poll(1))["timestamp"] == 2
    assert aioclient_mock.mock_calls[-1][1].query["ts"] == "1"  # the query is kept on the second try


def test_hub_mac_comes_from_a_version_1_hub_id():
    assert hub_mac("a1b2c3d4-0000-11ef-8000-020000000001") == "020000000001"
    assert hub_mac("00000000-0000-4000-8000-000000000001") is None  # a version 4 id carries no address
    assert hub_mac("not-a-uuid") is None and hub_mac(None) is None


def test_token_expiry_is_read_from_the_claims():
    assert token_expiry(jwt({"exp": 123, "hub_name": "X"})) == 123.0
    assert token_expiry(jwt({"exp": "456"})) == 456.0
    for token in (jwt({}), jwt({"exp": "soon"}), jwt({"exp": True}), "garbage", "", None):
        assert token_expiry(token) is None


async def test_features_and_renewed_credentials(session, aioclient_mock):
    api = local(session)
    assert api.features == []  # nothing read yet
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"hubId": "h", "version": "1.14.12.20", "features": [2, "x", 20]})
    await api.refresh_version()
    assert api.features == [2, 20]
    api.hub_info["features"] = "none"
    assert api.features == []
    aioclient_mock.get(f"{HUB_URL}/devices", json={})
    api.update_credentials(hub_token="renewed", cloud_token="ignored in local mode")
    await api.get_devices()
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "renewed"
    api.update_credentials()  # nothing to change
    await api.get_devices()
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "renewed"


async def test_cloud_token_renewal_applies_in_cloud_mode(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/hub/remote/cc/1.14/devices", json={})
    api = CozifyHubApi(session, hub_token="hub-key", connection_mode="cloud", cloud_token="old")
    api.update_credentials(cloud_token="new")
    await api.get_devices()
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == "new"


async def test_the_session_is_renewed_and_the_old_token_signed_out(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/user/refreshsession", text='"new-token"')
    aioclient_mock.put(f"{CLOUD}/user/logout", text="")
    assert await CozifyHubAuth(session).refresh_session("old-token") == "new-token"
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == "old-token"
    assert aioclient_mock.mock_calls[1][3]["Authorization"] == "old-token"  # the old session is the one signed out


async def test_a_new_token_is_kept_even_when_signing_the_old_one_out_fails(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/user/refreshsession", text="new-token")
    aioclient_mock.put(f"{CLOUD}/user/logout", status=500)
    aioclient_mock.put(f"{CLOUD_LEGACY}/user/logout", status=500)
    assert await CozifyHubAuth(session).refresh_session("old-token") == "new-token"


@pytest.mark.parametrize("answer", ["", '""', '{"error": "no"}'])
async def test_a_session_the_cloud_does_not_renew_is_an_authentication_error(session, aioclient_mock, answer):
    aioclient_mock.get(f"{CLOUD}/user/refreshsession", text=answer)
    with pytest.raises(CozifyHubAuthError):
        await CozifyHubAuth(session).refresh_session("old-token")


async def test_a_refused_session_renewal_is_an_authentication_error(session, aioclient_mock):
    aioclient_mock.get(f"{CLOUD}/user/refreshsession", status=401)
    aioclient_mock.get(f"{CLOUD_LEGACY}/user/refreshsession", status=401)
    with pytest.raises(CozifyHubAuthError):
        await CozifyHubAuth(session).refresh_session("old-token")
