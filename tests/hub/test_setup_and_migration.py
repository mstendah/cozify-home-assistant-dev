"""Setting up a Cozify HUB entry, entity names and ids. Entries of the old cozify_hub integration are
imported (tests/test_takeover.py)."""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.hub.api import CozifyHubAuthError

from ..common import MockConfigEntry
from .conftest import HUB_ID, entry_data

DOMAIN = "cozify"


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities_are_named_once_and_keep_their_ids(hass, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    reg = er.async_get(hass)
    ids = {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}
    # unique ids are what the registry keys on: changing them would make new entities
    expected = {
        "hub_dev-light": ("light", "Ceiling", "on"),
        "hub_dev-plug": ("switch", "Plug", "off"),
        "hub_dev-plug_active_power": ("sensor", "Plug Power", "12.5"),
        "hub_dev-multi_temperature": ("sensor", "Hall sensor Temperature", "21.5"),
        "hub_dev-multi_humidity": ("sensor", "Hall sensor Humidity", "40"),
        "hub_dev-multi_motion": ("binary_sensor", "Hall sensor Motion", "off"),
    }
    assert set(expected) <= set(ids)
    for uid, (domain, name, state) in expected.items():
        st = hass.states.get(ids[uid])
        assert ids[uid].startswith(f"{domain}."), uid
        assert (st.attributes["friendly_name"], st.state) == (name, state), uid


async def test_unload(hass, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_refused_key_starts_reauthentication(hass, hub_api, cloud):
    hub_api["get_devices"].side_effect = CozifyHubAuthError("refused")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_a_poll_without_rooms_keeps_the_rooms(hass, hub_http):
    """A delta holds only what changed: rooms the hub does not mention are still there."""
    hub_http.deltas = True
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    coordinator = entry.runtime_data
    hub_http.push("DEVICE_DELTA", "devices", "dev-plug", {"state": {"activePower": 99.0}})
    await coordinator.async_refresh()
    assert coordinator.data["rooms"]["room-1"]["name"] == "Hall"
    assert coordinator.data["devices"]["dev-plug"]["room_name"] == "Hall"
    assert coordinator.data["devices"]["dev-plug"]["active_power"] == 99.0


async def test_entry_from_a_newer_release_is_refused(hass, hub_api):
    entry = MockConfigEntry(domain=DOMAIN, version=2, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_cloud_connection_entry(hass, aioclient_mock):
    """An entry with the cloud connection reads the hub through the cloud's remote path."""
    from .conftest import HubHttp

    for cloud in ("https://cloudapi.cozify.io", "https://api.cozify.fi"):
        aioclient_mock.get(f"{cloud}/ui/0.2/hub/lan_ip", json=[])  # not found on the local network
    hub = HubHttp(aioclient_mock, base="https://cloudapi.cozify.io/ui/0.2/hub/remote/cc/1.14", version="1.14.15.3")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID,
                            data=entry_data(connection_mode="cloud", hub_host=None))
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    headers = hub.calls("get", "hub/poll")[0][3]
    assert (headers["Authorization"], headers["X-Hub-Key"]) == ("cloud-token", "hub-key")


async def test_entities_no_longer_made_are_removed(hass, hub_api):
    """An entity an older release made for a device the hub still has is removed; others stay."""
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    desk = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "hub_dev-ct")})
    gone = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "hub_dev-unpaired")})
    old = ent_reg.async_get_or_create("sensor", DOMAIN, "hub_dev-ct_temperature", config_entry=entry, device_id=desk.id)
    kept = ent_reg.async_get_or_create("sensor", DOMAIN, "hub_dev-unpaired_power", config_entry=entry, device_id=gone.id)
    disabled = ent_reg.async_get_or_create("sensor", DOMAIN, "hub_dev-ct_rssi", config_entry=entry, device_id=desk.id,
                                           disabled_by=er.RegistryEntryDisabler.USER)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert ent_reg.async_get(old.entity_id) is None
    assert ent_reg.async_get(kept.entity_id) is not None
    assert ent_reg.async_get(disabled.entity_id) is not None
    assert ent_reg.async_get_entity_id("light", DOMAIN, "hub_dev-ct") is not None


async def test_updated_hub_firmware_is_followed_and_remembered(hass, aioclient_mock):
    """The hub was updated while Home Assistant was down: setup reads the new version, uses its prefix, and the
    entry keeps the version for the next start."""
    from .conftest import HUB_IP, HubHttp

    aioclient_mock.get(f"http://{HUB_IP}:8893/cc/1.14/devices", status=410)
    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", json={"hubId": HUB_ID, "version": "1.15.0.1"})
    HubHttp(aioclient_mock, base=f"http://{HUB_IP}:8893/cc/1.15")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(hub_version="1.14.16.2"))
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["hub_version"] == "1.15.0.1"


async def test_entry_without_a_version_gets_one(hass, aioclient_mock):
    """An entry made by 0.1.2 or 0.2.0-rc1 has no version: the first start reads and stores it."""
    from .conftest import HUB_VERSION, HubHttp

    HubHttp(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED and entry.data["hub_version"] == HUB_VERSION


async def test_hub_description_unreadable_at_start_is_not_fatal(hass, aioclient_mock):
    from .conftest import HUB_IP, HubHttp

    aioclient_mock.get(f"http://{HUB_IP}:8893/hub", status=500)
    HubHttp(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED and "hub_version" not in entry.data
