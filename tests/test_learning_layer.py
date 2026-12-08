"""Appliance learning is part of the meters, not a device of its own: every Cozify HAN and every 3-phase meter
behind a Cozify HUB learns by itself, on its own device. One meter is the main meter; the others are group
circuits (subtracted from it) or whole-connection duplicates (compared with it)."""
import time

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.const import DOMAIN
from custom_components.cozify.energy import learning as layer

from .common import MockConfigEntry
from .han.conftest import CONFIG, HAN_INFO, HOST, METER, PRICES, mock_han, setup_han  # noqa: F401 - the fixture
from .hub.conftest import DEVICES, HUB_ID, entry_data, hub_api  # noqa: F401 - the fixture

HOST_2 = "192.0.2.11"
HAN_INFO_2 = {**HAN_INFO, "uuid": "00000000-0000-0000-0000-0000000000a2", "serial": "SN-A01-0000",
              "mac": "aa:bb:cc:dd:ee:00"}
METER_3EM = {"name": "Heat pump circuit", "type": "POWER_METER", "manufacturer": "Shelly", "model": "3EM-63",
             "capabilities": {"values": ["MEASURE_POWER", "PHASE_P", "PHASE_I", "PHASE_U"]},
             "state": {"type": "STATE_POWER_METER", "activePower": 900, "phaseP": [100, 300, 500],
                       "phaseI": [0.5, 1.3, 2.2], "phaseU": [230.1, 229.8, 231.0], "reachable": True}}


def _learning_entities(hass, entry_id):
    return [e for e in er.async_entries_for_config_entry(er.async_get(hass), entry_id)
            if "_nilm_" in (e.unique_id or "") or "_appliance_" in (e.unique_id or "")]


async def _second_han(hass, aioclient_mock, options=None):
    for path, body in (("han", HAN_INFO_2), ("meter", METER), ("configuration", CONFIG), ("meter/id", {}),
                       ("prices", PRICES)):
        aioclient_mock.get(f"http://{HOST_2}/{path}", json=body)
    aioclient_mock.get(f"http://{HOST_2}/sse", status=404)
    entry = MockConfigEntry(domain=DOMAIN, data={"kind": "han", "host": HOST_2}, entry_id="han_entry_2",
                            options={"prefer_sse": False, **(options or {})})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _hub(hass, hub_api):  # noqa: F811
    hub_api["get_devices"].return_value = {**DEVICES, "dev-3em": METER_3EM}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), entry_id="hub_entry")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _set_role(hass, entry, role, enabled=True):
    """The meter's options: Appliance learning, then On or off and what the meter measures."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    if result["type"] == "menu" and "learning_menu" in result["menu_options"]:
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "learning_menu"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "learning_role"})
    assert result["step_id"] == "learning_role"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"learning_role": role,
                                                                                   "learning": enabled})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()


def _feed(learning, p):
    """The latest reading a meter's live source passed on."""
    learning.live.latest = (time.monotonic(), list(p), [0.0, 0.0, 0.0])


async def test_a_cozify_han_learns_by_itself_on_its_own_device(hass, mock_han, tmp_path):  # noqa: F811
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    learning = layer.get(hass, han.entry_id)
    assert learning is not None and learning.nilm is not None and learning.live is not None
    assert learning.runtime_data.role == layer.ROLE_MAIN
    # no device of its own: the learning's entities are on the HAN's device, and the HAN has one device
    device, = dr.async_entries_for_config_entry(dr.async_get(hass), han.entry_id)
    assert device.name == f"Cozify HAN {HAN_INFO['serial']}"
    entities = _learning_entities(hass, han.entry_id)
    assert entities and {e.device_id for e in entities} == {device.id}
    assert not [d for e in hass.config_entries.async_entries(DOMAIN)
                for d in dr.async_entries_for_config_entry(dr.async_get(hass), e.entry_id)
                if any(i[1].startswith("energy_") for i in d.identifiers)]
    # the entity ids of Cozify HAN 1.1, whatever the device is named
    switch = hass.states.get("switch.cozify_han_appliance_learning")
    assert switch is not None and switch.state == "on"
    assert hass.states.get("sensor.cozify_han_appliance_learning_status") is not None


async def test_the_switch_turns_the_learning_of_one_meter_off_and_on(hass, mock_han, tmp_path):  # noqa: F811
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.cozify_han_appliance_learning"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert han.options["learning"] is False and han.state is ConfigEntryState.LOADED
    learning = layer.get(hass, han.entry_id)
    assert learning.nilm is None and learning.live is None
    assert hass.states.get("switch.cozify_han_appliance_learning").state == "off"   # the switch stays
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cozify_han_appliance_learning"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert layer.get(hass, han.entry_id).nilm is not None


async def test_two_hans_the_second_is_a_group_circuit_subtracted_from_the_first(hass, mock_han, aioclient_mock,  # noqa: F811
                                                                                tmp_path):
    mock_han()
    first = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    second = await _second_han(hass, aioclient_mock)
    main, group = layer.get(hass, first.entry_id), layer.get(hass, second.entry_id)
    assert layer.roles(hass) == {first.entry_id: "main", second.entry_id: "group"}
    assert main.runtime_data.role == "main" and group.runtime_data.role == "group"
    # both learn their own loads, each in a database of its own
    assert main.nilm.store.path != group.nilm.store.path
    # the main meter learns from its reading less the group circuit's, phase by phase
    _feed(group, [100.0, 300.0, 500.0])
    assert main.live._adjust([1000.0, 1000.0, 1000.0], None) == ([900.0, 700.0, 500.0], None)
    # a group circuit silent for over 90 s (a hub offline) is not subtracted: the main meter learns on, and says
    # so on its status sensor and in the diagnostics, until the group circuit reports again
    group.live.latest = (time.monotonic() - layer.GROUP_STALE_S - 1, [1.0, 1.0, 1.0], None)
    assert main.live._adjust([1000.0, 1000.0, 1000.0], None) == ([1000.0, 1000.0, 1000.0], None)
    assert list(main.runtime_data.silent_groups) == [second.entry_id]
    for listener in main.nilm.listeners:
        listener.async_write_ha_state()
    status = hass.states.get("sensor.cozify_han_appliance_learning_status")
    assert status.attributes["silent_groups"] == [second.entry_id]
    from custom_components.cozify.diagnostics import learning_diagnostics
    assert learning_diagnostics(hass, first)[0]["silent_groups"] == [second.entry_id]
    _feed(group, [100.0, 300.0, 500.0])
    assert main.live._adjust([1000.0, 1000.0, 1000.0], None) == ([900.0, 700.0, 500.0], None)
    assert main.runtime_data.silent_groups == {}
    # one device each, named for its HAN
    for entry in (first, second):
        assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1


async def test_two_hans_the_second_measures_the_whole_connection_again(hass, mock_han, aioclient_mock,  # noqa: F811
                                                                       tmp_path):
    mock_han()
    first = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    second = await _second_han(hass, aioclient_mock)
    await _set_role(hass, second, "duplicate")
    assert second.options["learning_role"] == "duplicate"
    main, duplicate = layer.get(hass, first.entry_id), layer.get(hass, second.entry_id)
    assert duplicate.runtime_data.role == "duplicate" and duplicate.nilm is not None   # it still learns
    # compared, not subtracted
    _feed(duplicate, [400.0, 300.0, 300.0])
    assert main.live._adjust([350.0, 300.0, 300.0], None) == ([350.0, 300.0, 300.0], None)
    _feed(main, [350.0, 300.0, 300.0])
    assert layer.compare(hass, duplicate) == 50.0
    compare = [e for e in _learning_entities(hass, second.entry_id) if e.unique_id.endswith("_nilm_compare")]
    assert len(compare) == 1
    assert not [e for e in _learning_entities(hass, first.entry_id) if e.unique_id.endswith("_nilm_compare")]


async def test_choosing_a_new_main_meter_makes_the_old_one_a_group_circuit(hass, mock_han, aioclient_mock,  # noqa: F811
                                                                          tmp_path):
    mock_han()
    first = await setup_han(hass, {"prefer_sse": False, "learning_role": "main"}, tmp_path)
    second = await _second_han(hass, aioclient_mock)
    await _set_role(hass, second, "main")
    await hass.async_block_till_done()
    assert layer.roles(hass) == {first.entry_id: "group", second.entry_id: "main"}
    assert first.options["learning_role"] == "group"                 # exactly one main meter
    assert layer.get(hass, first.entry_id).runtime_data.role == "group"
    assert layer.get(hass, second.entry_id).runtime_data.role == "main"


async def test_a_hub_three_phase_meter_is_a_group_circuit_of_the_han(hass, mock_han, hub_api, tmp_path):  # noqa: F811
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    hub = await _hub(hass, hub_api)
    key = "hub_dev-3em"
    assert layer.roles(hass) == {han.entry_id: "main", key: "group"}
    meter = layer.get(hass, key)
    assert meter is not None and meter.host_id == hub.entry_id and meter.nilm is not None
    # the hub's plugs and lights are not learning meters
    assert [l.key for l in layer.registered(hass)] == [han.entry_id, key]
    # on the meter's own device, not one of its own
    device = layer.meter_device(hass, meter)
    entities = _learning_entities(hass, hub.entry_id)
    assert device is not None and entities and {e.device_id for e in entities} == {device.id}
    # subtracted from the HAN's reading
    await hass.async_block_till_done()
    main = layer.get(hass, han.entry_id)
    assert main.runtime_data.role == "main"
    _feed(meter, [100.0, 300.0, 500.0])
    assert main.live._adjust([1000.0, 1000.0, 1000.0], None) == ([900.0, 700.0, 500.0], None)


async def test_without_a_han_the_hub_meter_is_the_main_meter(hass, hub_api, tmp_path):  # noqa: F811
    hass.config.config_dir = str(tmp_path)
    await _hub(hass, hub_api)
    meter = layer.get(hass, "hub_dev-3em")
    assert layer.roles(hass) == {"hub_dev-3em": "main"} and meter.runtime_data.role == "main"


async def test_a_hub_without_a_meter_learns_nothing(hass, hub_api, tmp_path):  # noqa: F811
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert layer.registered(hass) == [] and _learning_entities(hass, entry.entry_id) == []


@pytest.mark.parametrize("role", ["group", "duplicate"])
async def test_a_hub_meter_role_and_switch_are_its_own(hass, hub_api, mock_han, role, tmp_path):  # noqa: F811
    mock_han()
    await setup_han(hass, {"prefer_sse": False}, tmp_path)
    hub = await _hub(hass, hub_api)
    await _set_role(hass, hub, role, enabled=role == "group")
    await hass.async_block_till_done()
    assert hub.options["meters"]["dev-3em"]["learning_role"] == role
    meter = layer.get(hass, "hub_dev-3em")
    assert meter.enabled is (role == "group") and (meter.nilm is not None) is (role == "group")


async def test_the_learning_stands_in_for_a_config_entry(hass, tmp_path):
    """What the learning code reads from a config entry comes from the host entry."""
    from homeassistant.helpers.device_registry import DeviceInfo

    hass.config.config_dir = str(tmp_path)
    host = MockConfigEntry(domain=DOMAIN, data={"kind": "han", "host": HOST}, entry_id="host")
    host.add_to_hass(hass)
    learning = layer.han_learning(host)                     # not set up: identified by the entry id
    assert layer.identifiers_of(learning.device_info) == ((DOMAIN, "host"),)
    assert layer.identifiers_of({"identifiers": {("x", "y")}}) == (("x", "y"),) and layer.identifiers_of(None) == ()
    assert learning.domain == DOMAIN and learning.disabled_by is None and learning.enabled
    unloads = []
    learning.async_on_unload(lambda: unloads.append(1))
    assert host.update_listeners == [] and unloads == []
    # no meter yet: only its switch, and a warning
    other = layer.Learning(host, "nowhere", {"source": "hub", "meter_entry": "gone", "meter_device": "x"},
                           DeviceInfo(identifiers={(DOMAIN, "nowhere")}), "Nowhere", "Nowhere")
    await layer.async_start(hass, other)
    assert other.runtime_data.meter is None and other.nilm is None
    assert layer.meter_device(hass, other) is None
    await layer.async_stop(hass, other)
    await layer.async_stop(hass, other)                     # twice: nothing left to stop
    never = layer.Learning(host, "never", {}, DeviceInfo(identifiers=set()), "Never", "Never")
    await layer.async_stop(hass, never)                     # never started


async def test_a_hub_meter_chosen_as_main_is_demoted_by_a_new_main(hass):
    hub = MockConfigEntry(domain=DOMAIN, data={"kind": "hub"}, options={"meters": {
        "a": {"learning_role": "main"}, "b": {"learning_role": "duplicate"}}})
    assert layer._demoted(hub, "hub_b")["meters"] == {"a": {"learning_role": "group"},
                                                      "b": {"learning_role": "duplicate"}}
    assert layer._demoted(hub, "hub_a") is None             # the new main meter itself is left as it is


async def test_a_group_circuit_of_one_total_power_is_not_subtracted(hass):
    from types import SimpleNamespace

    hass.data.setdefault(DOMAIN, {})["learnings"] = {
        "single": SimpleNamespace(key="single", runtime_data=SimpleNamespace(
            role="group", live=SimpleNamespace(latest=(time.monotonic(), [500.0], None)),
            meter=SimpleNamespace(phases=1)))}
    adjust = layer._subtract_groups(hass, "main")
    assert adjust([1000.0, 1000.0, 1000.0], None) == ([1000.0, 1000.0, 1000.0], None)


# --- an appliance learning entry of a release candidate ---------------------------------------------------

RC_ID = "rc_learning"
RC_ENTITIES = {("sensor", "nilm_status"): "sensor.cozify_han_appliance_learning_status",
               ("select", "nilm_pick"): "select.cozify_han_event_to_name",
               ("binary_sensor", "appliance_sauna"): "binary_sensor.cozify_han_sauna"}


def _rc_entry(hass, tmp_path, data, options=None):
    """A 1.0.0 release candidate's learning entry, its entities and its database, as an update leaves them."""
    from custom_components.cozify.energy.nilm.signatures import Cycle
    from custom_components.cozify.energy.nilm.store import Store

    old = MockConfigEntry(domain=DOMAIN, entry_id=RC_ID, title="Appliance learning",
                          data={"kind": "energy", **data},
                          options={"household_heating": "electric", "setup_done": True, **(options or {})})
    old.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=RC_ID, identifiers={(DOMAIN, f"energy_{RC_ID}")})
    reg = er.async_get(hass)
    for (domain, suffix), entity_id in RC_ENTITIES.items():
        reg.async_get_or_create(domain, DOMAIN, f"{RC_ID}_{suffix}", config_entry=old, device_id=dev.id,
                                suggested_object_id=entity_id.split(".", 1)[1])
    db = tmp_path / ".storage" / f"cozify_appliances_{RC_ID}.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(db)
    store.add_cycle(Cycle(1000.0, 2000.0, [2000.0, 2000.0, 2000.0]), label="Sauna", label_src="user", status="labeled")
    store.close()
    return old


def _labels(learning):
    return [tuple(r) for r in learning.nilm.store.db.execute("SELECT label FROM cycles")]


@pytest.mark.parametrize("meter_first", [True, False])
async def test_a_release_candidate_s_han_learning_comes_to_the_han(hass, mock_han, tmp_path, meter_first):  # noqa: F811
    """What the release candidate's entry learned (database, entities with their ids, settings) comes to the
    HAN's own learning, whichever of the two is set up first; the old entry is removed with a notice."""
    from homeassistant.const import CONF_HOST
    from homeassistant.helpers import issue_registry as ir

    hass.config.config_dir = str(tmp_path)
    mock_han()
    han = MockConfigEntry(domain=DOMAIN, data={"kind": "han", CONF_HOST: HOST}, entry_id="han_entry",
                          options={"prefer_sse": False})
    han.add_to_hass(hass)
    # the HAN's device, as the release candidate left it
    dr.async_get(hass).async_get_or_create(config_entry_id="han_entry", identifiers={(DOMAIN, HAN_INFO["uuid"])},
                                           name=f"Cozify HAN {HAN_INFO['serial']}")
    old = _rc_entry(hass, tmp_path, {"source": "han", "meter_entry": "han_entry"})
    for entry in (han, old) if meter_first else (old, han):
        if hass.config_entries.async_get_entry(entry.entry_id) is not None and entry.state is ConfigEntryState.NOT_LOADED:
            await hass.config_entries.async_setup(entry.entry_id)     # the first sets up both
            await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(RC_ID) is None
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"learning_moved_{RC_ID}")
    assert issue is not None and issue.translation_key == "learning_moved"
    learning = layer.get(hass, han.entry_id)
    assert learning.nilm.store.path.endswith("cozify_appliances_han_entry.db") and _labels(learning) == [("Sauna",)]
    reg = er.async_get(hass)
    device, = dr.async_entries_for_config_entry(dr.async_get(hass), han.entry_id)
    for (domain, suffix), entity_id in RC_ENTITIES.items():
        e = reg.async_get(entity_id)
        assert e.config_entry_id == han.entry_id and e.unique_id == f"han_entry_{suffix}", entity_id
        assert e.device_id == device.id
    assert all(reg.async_get(f"{entity_id}_2") is None for entity_id in RC_ENTITIES.values())   # no second copies
    assert han.options["household_heating"] == "electric" and han.options["prefer_sse"] is False


async def test_a_release_candidate_s_hub_meter_learning_comes_to_the_hub_meter(hass, hub_api, tmp_path):  # noqa: F811
    hass.config.config_dir = str(tmp_path)
    hub = await _hub(hass, hub_api)
    assert await hass.config_entries.async_unload(hub.entry_id)
    await hass.async_block_till_done()
    # as a release candidate left it: the meter's readings, no learning of its own
    for e in _learning_entities(hass, hub.entry_id):
        er.async_get(hass).async_remove(e.entity_id)
    (tmp_path / ".storage" / "cozify_appliances_hub_dev-3em.db").unlink()
    old = _rc_entry(hass, tmp_path, {"source": "hub", "meter_entry": "hub_entry", "meter_device": "dev-3em",
                                     "price": "sensor.my_price"}, {"appliance_learning": False})
    await hass.config_entries.async_setup(hub.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_setup(old.entry_id)
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(RC_ID) is None
    meter = hub.options["meters"]["dev-3em"]
    assert meter["household_heating"] == "electric" and meter["learning"] is False      # it was off: stays off
    assert meter["price"] == "sensor.my_price"
    assert await hass.config_entries.async_reload(hub.entry_id)
    await hass.async_block_till_done()
    assert layer.get(hass, "hub_dev-3em").data["price"] == "sensor.my_price"   # the learning's price
    e = er.async_get(hass).async_get(RC_ENTITIES[("select", "nilm_pick")])
    assert e.config_entry_id == hub.entry_id and e.unique_id == "hub_dev-3em_nilm_pick"
    assert e.device_id == layer.meter_device(hass, layer.get(hass, "hub_dev-3em")).id
    assert not (tmp_path / ".storage" / f"cozify_appliances_{RC_ID}.db").exists()


async def test_a_release_candidate_s_learning_of_a_meter_that_learns_no_more_is_removed(hass, tmp_path):
    from homeassistant.helpers import issue_registry as ir

    hass.config.config_dir = str(tmp_path)
    old = _rc_entry(hass, tmp_path, {"source": "hub", "meter_entry": "gone", "meter_device": "dev-1"})
    await hass.config_entries.async_setup(old.entry_id)
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(RC_ID) is None
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"learning_moved_{RC_ID}")
    assert issue is not None and issue.translation_key == "learning_ended"


async def test_a_reader_behind_the_hub_learns_until_it_is_set_up_as_a_cozify_han(hass, hub_api, tmp_path):  # noqa: F811
    """A HAN the hub reads learns as a meter behind the hub until the same HAN is a Cozify HAN entry: then the
    HAN entry learns it, and the hub does not subtract the whole connection from it."""
    from .hub.test_han_link import HAN_READER, HAN_UUID, SERIAL

    hass.config.config_dir = str(tmp_path)
    hub_api["get_devices"].return_value = {**DEVICES, "dev-han": HAN_READER}
    hub = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), entry_id="hub_entry")
    hub.add_to_hass(hass)
    await hass.config_entries.async_setup(hub.entry_id)
    await hass.async_block_till_done()
    assert layer.roles(hass) == {"hub_dev-han": "main"}
    # the hub suggests adding the HAN directly: faster, more accurate readings
    from homeassistant.helpers import issue_registry as ir
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "han_direct_hub_entry_dev-han")
    assert issue is not None and issue.translation_key == "han_direct" and not issue.is_fixable
    assert issue.translation_placeholders["serial"] == SERIAL
    # the same reader set up as a Cozify HAN (not on the network here: only its entry and device)
    han = MockConfigEntry(domain=DOMAIN, unique_id=HAN_UUID, data={"kind": "han", "host": "192.0.2.80"},
                          options={"learning": False})
    han.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(config_entry_id=han.entry_id, identifiers={(DOMAIN, HAN_UUID)},
                                           name="Cozify HAN", serial_number=SERIAL)
    await hass.async_block_till_done()
    assert layer.get(hass, "hub_dev-han") is None
    assert "hub_dev-han" not in layer.roles(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "han_direct_hub_entry_dev-han") is None   # done
    # the hub removed: nothing of it is left behind
    await hass.config_entries.async_remove(han.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "han_direct_hub_entry_dev-han") is not None
    await hass.config_entries.async_remove(hub.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "han_direct_hub_entry_dev-han") is None


async def test_a_group_circuit_s_own_readings_are_what_the_main_meter_subtracts(hass, mock_han, hub_api, tmp_path):  # noqa: F811
    """The group circuit's readings come from its own meter, through its live source: each update of the hub."""
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    hub = await _hub(hass, hub_api)
    group, main = layer.get(hass, "hub_dev-3em"), layer.get(hass, han.entry_id)
    state = {**METER_3EM["state"], "phaseP": [150, 250, 350]}
    hub_api["get_devices"].return_value = {**DEVICES, "dev-3em": {**METER_3EM, "state": state}}
    group.live.last = 0.0                   # the next reading is taken at once
    await hub.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert group.live.latest is not None and group.live.latest[1] == [150.0, 250.0, 350.0]
    assert main.live._adjust([1000.0, 1000.0, 1000.0], None) == ([850.0, 750.0, 650.0], None)


async def test_the_main_meter_stays_until_another_is_chosen(hass, mock_han, tmp_path):  # noqa: F811
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    result = await hass.config_entries.options.async_init(han.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "learning_menu"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "learning_role"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"learning_role": "group"})
    assert result["type"] == "form" and result["errors"] == {"learning_role": "main_needed"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"learning_role": "main",
                                                                                   "learning": True})
    assert result["type"] == "create_entry" and layer.roles(hass) == {han.entry_id: "main"}


async def test_a_group_meter_s_rooms_are_kept_before_it_starts(hass):
    """Rooms a hub meter has taken count while the hub is not set up yet: the HAN does not follow their devices."""
    from homeassistant.helpers import area_registry as ar

    from custom_components.cozify.energy.houses import claimed_by_others, excluded_areas

    sauna = ar.async_get(hass).async_create("Sauna").id
    han = MockConfigEntry(domain=DOMAIN, data={"kind": "han", "host": HOST}, entry_id="han")
    hub = MockConfigEntry(domain=DOMAIN, data=entry_data(), options={"meters": {"dev-3em": {
        "appliance_areas": [sauna]}}}, entry_id="hub")
    for entry in (han, hub):
        entry.add_to_hass(hass)
    learning = layer.han_learning(han)
    assert claimed_by_others(hass, learning) == {sauna} and sauna in excluded_areas(hass, learning)


async def test_actions_without_a_meter_go_to_the_main_meter_only(hass, mock_han, hub_api, tmp_path):  # noqa: F811
    """The main meter's learning is off: an action without entry_id says learning is not running, rather than
    acting on a group circuit's events."""
    from homeassistant.exceptions import ServiceValidationError

    mock_han()
    await setup_han(hass, {"prefer_sse": False, "learning": False}, tmp_path)
    await _hub(hass, hub_api)
    assert layer.get(hass, "hub_dev-3em").nilm is not None
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "export_cycles", {}, blocking=True, return_response=True)
    result = await hass.services.async_call(DOMAIN, "export_cycles", {"entry_id": "hub_dev-3em"}, blocking=True,
                                            return_response=True)
    assert "rows" in result


async def test_a_learning_that_was_off_stays_off_also_when_nothing_moves(hass, tmp_path):
    """A release candidate's learning entry that never learned (off: no database, no entities): its settings
    still come, so it does not turn on; and its price sensor becomes the meter's."""
    from homeassistant.const import CONF_HOST

    from custom_components.cozify.energy import takeover

    hass.config.config_dir = str(tmp_path)
    han = MockConfigEntry(domain=DOMAIN, data={"kind": "han", CONF_HOST: HOST}, entry_id="han_entry",
                          options={"prefer_sse": False})
    han.add_to_hass(hass)
    old = MockConfigEntry(domain=DOMAIN, entry_id=RC_ID, data={"kind": "energy", "source": "han",
                                                               "meter_entry": "han_entry", "price": "sensor.my_price"},
                          options={"appliance_learning": False})
    old.add_to_hass(hass)
    assert await takeover.async_adopt(hass, old) is True
    assert han.options["learning"] is False and han.options["price"] == "sensor.my_price"
    assert han.options["prefer_sse"] is False
    assert layer.han_learning(han).data["price"] == "sensor.my_price"
    assert await takeover.async_adopt(hass, old) is True          # again: nothing changes
    assert han.options["learning"] is False


async def test_two_moves_of_the_same_learning_at_once_do_it_once(hass, tmp_path):
    """The meter's setup and the old entry's setup at the same time: the moves run one after the other, and
    the second finds the database moved."""
    import asyncio

    from homeassistant.const import CONF_HOST

    from custom_components.cozify.energy import takeover

    hass.config.config_dir = str(tmp_path)
    han = MockConfigEntry(domain=DOMAIN, data={"kind": "han", CONF_HOST: HOST}, entry_id="han_entry")
    han.add_to_hass(hass)
    old = _rc_entry(hass, tmp_path, {"source": "han", "meter_entry": "han_entry"})
    assert await asyncio.gather(takeover.async_adopt(hass, old), takeover.async_adopt(hass, old)) == [True, True]
    assert (tmp_path / ".storage" / "cozify_appliances_han_entry.db").exists()
    assert not (tmp_path / ".storage" / f"cozify_appliances_{RC_ID}.db").exists()
    # a database moved away from under a move is a move done, not an error
    (tmp_path / "a.db").write_bytes(b"x")
    with patch_replace():
        assert takeover.move_db([str(tmp_path / "a.db")], str(tmp_path / "b.db")) == str(tmp_path / "a.db")


def patch_replace():
    from unittest.mock import patch
    return patch("custom_components.cozify.energy.takeover.os.replace", side_effect=FileNotFoundError)


async def test_disabling_the_main_han_makes_the_next_one_the_main_meter(hass, mock_han, aioclient_mock,  # noqa: F811
                                                                        tmp_path):
    from homeassistant.config_entries import ConfigEntryDisabler

    mock_han()
    first = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    second = await _second_han(hass, aioclient_mock)
    assert layer.get(hass, second.entry_id).runtime_data.role == "group"
    await hass.config_entries.async_set_disabled_by(first.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert layer.get(hass, second.entry_id).runtime_data.role == "main"      # started again as the main meter
    await hass.config_entries.async_set_disabled_by(first.entry_id, None)
    await hass.async_block_till_done()
    assert layer.get(hass, first.entry_id).runtime_data.role == "main"
    assert layer.get(hass, second.entry_id).runtime_data.role == "group"


async def test_stopping_home_assistant_reloads_nothing(hass, mock_han, aioclient_mock, tmp_path):  # noqa: F811
    from unittest.mock import patch

    from homeassistant.core import CoreState

    mock_han()
    first = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    await _second_han(hass, aioclient_mock)
    from homeassistant.config_entries import ConfigEntryDisabler

    hass.set_state(CoreState.stopping)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.config_entries.async_set_disabled_by(first.entry_id, ConfigEntryDisabler.USER)
        await hass.async_block_till_done()
    reload.assert_not_called()          # the roles changed, but Home Assistant is stopping
    hass.set_state(CoreState.running)


async def test_the_options_work_on_the_running_learning(hass, mock_han, tmp_path):  # noqa: F811
    """A problem report from the options has the readings, appliances and events: the options flow works on the
    running learning, not on a copy without them."""
    mock_han()
    han = await setup_han(hass, {"prefer_sse": False}, tmp_path)
    result = await hass.config_entries.options.async_init(han.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "learning_menu"})
    flow = hass.config_entries.options._progress[result["flow_id"]]
    assert flow._learning() is layer.get(hass, han.entry_id) and flow._learning().nilm is not None
    hass.config_entries.options.async_abort(result["flow_id"])
    # not set up: the options still open, on the meter's settings
    assert await hass.config_entries.async_unload(han.entry_id)
    result = await hass.config_entries.options.async_init(han.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "learning_menu"})
    flow = hass.config_entries.options._progress[result["flow_id"]]
    assert flow._learning().key == han.entry_id and flow._learning().runtime_data is None
    hass.config_entries.options.async_abort(result["flow_id"])


async def test_a_han_that_learned_behind_the_hub_keeps_what_it_learned_when_added_directly(
        hass, mock_han, hub_api, tmp_path):  # noqa: F811
    """Following the hub's notice loses nothing: the database, the settings and the learning entities (same
    entity ids) of the hub's learning of the reader move to the Cozify HAN entry."""
    from homeassistant.const import CONF_HOST

    from custom_components.cozify.energy.nilm.signatures import Cycle
    from .hub.test_han_link import HAN_READER

    hass.config.config_dir = str(tmp_path)
    mock_han()
    reader = {**HAN_READER, "uuid": HAN_INFO["uuid"]}
    hub_api["get_devices"].return_value = {**DEVICES, "dev-han": reader}
    hub = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), entry_id="hub_entry",
                          options={"meters": {"dev-han": {"household_heating": "electric"}}})
    hub.add_to_hass(hass)
    await hass.config_entries.async_setup(hub.entry_id)
    await hass.async_block_till_done()
    behind = layer.get(hass, "hub_dev-han")
    await hass.async_add_executor_job(lambda: behind.nilm.store.add_cycle(
        Cycle(1000.0, 2000.0, [2000.0, 2000.0, 2000.0]), label="Sauna", label_src="user", status="labeled"))
    ids = {e.unique_id[len("hub_dev-han_"):]: e.entity_id for e in _learning_entities(hass, hub.entry_id)}
    assert ids["nilm_status"]

    han = MockConfigEntry(domain=DOMAIN, unique_id=HAN_INFO["uuid"], data={"kind": "han", CONF_HOST: HOST},
                          entry_id="han_entry", options={"prefer_sse": False})
    han.add_to_hass(hass)
    assert await hass.config_entries.async_setup(han.entry_id)
    await hass.async_block_till_done()

    assert layer.get(hass, "hub_dev-han") is None                    # the hub learns it no more
    learning = layer.get(hass, han.entry_id)
    assert _labels(learning) == [("Sauna",)]
    assert han.options["household_heating"] == "electric" and "dev-han" not in hub.options.get("meters", {})
    reg = er.async_get(hass)
    device, = dr.async_entries_for_config_entry(dr.async_get(hass), han.entry_id)
    for suffix, entity_id in ids.items():
        e = reg.async_get(entity_id)
        assert e is not None and e.config_entry_id == han.entry_id, entity_id
        assert e.unique_id == f"han_entry_{suffix}" and e.device_id == device.id
        assert reg.async_get(f"{entity_id}_2") is None
    assert hass.states.get(ids["nilm_status"]).state != "unavailable"


async def test_a_hub_s_second_meter_as_the_main_meter_starts_once(hass, hub_api, tmp_path):  # noqa: F811
    """Without a HAN, a hub's meters are registered together before their roles are decided: choosing the second
    one as the main meter does not start the hub again and again."""
    from unittest.mock import patch

    hass.config.config_dir = str(tmp_path)
    second = {**METER_3EM, "name": "Main board"}
    hub_api["get_devices"].return_value = {**DEVICES, "dev-a": {**METER_3EM, "name": "Annex"}, "dev-b": second}
    hub = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), entry_id="hub_entry",
                          options={"meters": {"dev-b": {"learning_role": "main"}}})
    hub.add_to_hass(hass)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.config_entries.async_setup(hub.entry_id)
        await hass.async_block_till_done()
    reload.assert_not_called()
    assert layer.roles(hass) == {"hub_dev-a": "group", "hub_dev-b": "main"}
    assert layer.get(hass, "hub_dev-a").runtime_data.role == "group"
    assert layer.get(hass, "hub_dev-b").runtime_data.role == "main"
