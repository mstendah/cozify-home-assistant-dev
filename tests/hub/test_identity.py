"""Existing Cozify HUB entities keep their unique ids, entity ids, names and devices.

The registry keys an entity on its unique id, and ``_remove_entities_no_longer_made`` removes what a setup
does not make again: a changed id would silently delete a user's entity and its history link. So every
entity, device and name that a release made is recorded in ``fixtures/entity_baseline.json`` (taken from
the table-driven platforms before the entity model moved to the curated definitions), and every later release
must still make all of them, unchanged. New entities may be added to the file's set; none may change or go.

To record the file again after a deliberate addition (never to hide a change): ``COZIFY_RECORD_BASELINE=1
pytest tests/hub/test_identity.py``; the diff must show only added lines.
"""
import json
import os
from pathlib import Path

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID, entry_data

DOMAIN = "cozify"
BASELINE = Path(__file__).parent / "fixtures" / "entity_baseline.json"

# More device shapes than the common fixture: one for every sensor and binary sensor the hub can show.
EXTRA_DEVICES = {
    "dev-air": {"name": "Air quality", "type": "MULTI_SENSOR", "room": ["room-1"], "manufacturer": "Acme",
                "model": "AQ-1",
                "capabilities": {"values": ["TEMPERATURE", "HUMIDITY", "PRESSURE", "LUX", "CO2", "VOC", "RSSI"]},
                "state": {"type": "STATE_MULTI_SENSOR", "temperature": 22.5, "humidity": 35.5, "pressure": 101300,
                          "lux": 120, "co2Ppm": 650, "vocPpm": 12, "rssi": -71, "battery": 88, "batteryV": 2.9,
                          "batteryLow": False, "reachable": True}},
    "dev-meter": {"name": "House meter", "type": "POWER_METER", "room": ["room-1"],
                  "capabilities": {"values": ["MEASURE_POWER", "ACTIVE_POWER", "PHASE_P", "PHASE_I", "PHASE_U"]},
                  "state": {"type": "STATE_POWER_METER", "activePower": 900, "power": 905, "totalPower": 1234.5,
                            "powerToday": 3.5, "phaseP": [100, 300, 500], "phaseI": [0.5, 1.3, 2.2],
                            "phaseU": [230.1, 229.8, 231.0], "reachable": True}},
    "dev-water": {"name": "Water meter", "type": "WATER_METER",
                  "capabilities": {"values": ["FLOW", "FLOW_VOLUME", "FLOW_TEMPERATURE"]},
                  "state": {"type": "STATE_WATER_METER", "flow": 4.5, "volume": 1200.0, "flowTemp": 41.5,
                            "reachable": True}},
    "dev-door": {"name": "Door", "type": "CONTACT_SENSOR", "room": ["room-1"],
                 "capabilities": {"values": ["CONTACT", "BATTERY_U", "TWILIGHT"]},
                 "state": {"type": "STATE_CONTACT", "open": True, "twilight": False, "batteryLow": True,
                           "batteryV": 3.0, "reachable": True}},
    "dev-alarm": {"name": "Alarm", "type": "ALARM_SENSOR",
                  "capabilities": {"values": ["SMOKE", "MOISTURE", "SIREN", "LOW_TEMP", "CO"]},
                  "state": {"type": "STATE_ALARM", "alert": False, "moisture": False, "sirenOn": False,
                            "lowTemp": False, "coDetected": False, "reachable": True}},
    "dev-heatrecovery": {"name": "Heat recovery", "type": "VENTILATION",
                         "capabilities": {"type": "SET", "values": ["VU", "FAN_MODE"]},
                         "state": {"type": "STATE_VENTILATION", "mode": 2, "fanMode": 1, "freshTemperature": 5.5,
                                   "supplyTemperature": 19.5, "extractTemperature": 21.0, "reachable": True}},
    "dev-light-sensor": {"name": "Lamp sensor", "type": "LIGHT",
                         "capabilities": {"values": ["ON_OFF", "BRIGHTNESS", "COLOR_TEMP", "TEMPERATURE"]},
                         "state": {"type": "STATE_LIGHT", "isOn": True, "brightness": 0.3, "colorMode": "ct",
                                   "temperature": 3000, "reachable": True}},
}
SCENES = {"scene-1": {"id": "scene-1", "name": "Evening"}, "scene-2": {"id": "scene-2", "name": "Night"}}


def _snapshot(hass, entry) -> dict:
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    entities = {}
    for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        state = hass.states.get(e.entity_id)
        entities[e.unique_id] = {
            "platform": e.domain,
            "entity_id": e.entity_id,
            "original_name": e.original_name,
            "friendly_name": state.attributes.get("friendly_name") if state else None,
            "state": state.state if state else None,
            "device_class": e.original_device_class,
            "entity_category": e.entity_category.value if e.entity_category else None,
            "disabled": bool(e.disabled_by),
            "unit": e.unit_of_measurement,
            "device": next(iter(sorted(i for d, i in dev_reg.async_get(e.device_id).identifiers)), None)
            if e.device_id else None,
        }
    devices = {}
    for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        ident = sorted(i for domain, i in d.identifiers if domain == DOMAIN)[0]
        via = dev_reg.async_get(d.via_device_id) if d.via_device_id else None
        devices[ident] = {
            "name": d.name, "manufacturer": d.manufacturer, "model": d.model,
            "via": sorted(i for _, i in via.identifiers)[0] if via else None,
            "area": d.area_id,
        }
    return {"entities": dict(sorted(entities.items())), "devices": dict(sorted(devices.items()))}


@pytest.fixture
async def made(hass, hub_http):
    hub_http.answers["devices"] = {**DEVICES, **EXTRA_DEVICES}
    hub_http.answers["scenes"] = SCENES
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), title="Cozify HUB")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_the_baseline_has_every_platform_of_the_hub():
    base = json.loads(BASELINE.read_text())
    assert {e["platform"] for e in base["entities"].values()} == {
        "light", "switch", "sensor", "binary_sensor", "climate", "cover", "fan", "valve", "scene"}
    assert len(base["entities"]) > 60 and len(base["devices"]) > 15
    # the unique id scheme: hub_{device id}[_{key}], hub_scene_{id}, devices hub_{id}
    for uid, e in base["entities"].items():
        assert uid.startswith("hub_"), uid
        assert e["device"] is None or e["device"].startswith("hub_")


async def test_every_recorded_entity_and_device_is_still_made_unchanged(hass, made):
    now = _snapshot(hass, made)
    if os.environ.get("COZIFY_RECORD_BASELINE"):
        BASELINE.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
    base = json.loads(BASELINE.read_text())
    gone = sorted(set(base["entities"]) - set(now["entities"]))
    assert not gone, f"entities removed: {gone}"
    changed = {uid: (before, now["entities"][uid]) for uid, before in base["entities"].items()
               if before != now["entities"][uid]}
    assert not changed, changed
    missing = sorted(set(base["devices"]) - set(now["devices"]))
    assert not missing, f"devices removed: {missing}"
    assert {k: now["devices"][k] for k in base["devices"]} == base["devices"]


async def test_a_reload_keeps_every_entity(hass, made):
    """The cleanup after setup removes what this setup did not make: nothing recorded may fall to it."""
    before = _snapshot(hass, made)
    assert await hass.config_entries.async_reload(made.entry_id)
    await hass.async_block_till_done()
    after = _snapshot(hass, made)
    assert after["entities"] == before["entities"] and after["devices"] == before["devices"]
    base = json.loads(BASELINE.read_text())
    assert set(base["entities"]) <= set(after["entities"])


async def test_a_registered_entity_of_an_earlier_release_is_not_removed(hass, hub_http):
    """The registry holds ids from an earlier release (as after an update): the setup keeps and reuses them."""
    hub_http.answers["devices"] = {**DEVICES, **EXTRA_DEVICES}
    hub_http.answers["scenes"] = SCENES
    entry = MockConfigEntry(domain=DOMAIN, unique_id=HUB_ID, data=entry_data(), title="Cozify HUB")
    entry.add_to_hass(hass)
    base = json.loads(BASELINE.read_text())
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    devices = {ident: dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, ident)},
                                                  name=d["name"]) for ident, d in base["devices"].items()}
    for uid, e in base["entities"].items():
        if e["platform"] == "scene":
            continue
        device = devices.get(e["device"])
        ent_reg.async_get_or_create(e["platform"], DOMAIN, uid, config_entry=entry, device_id=device.id if device else None,
                                    suggested_object_id=e["entity_id"].split(".", 1)[1])
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    now = _snapshot(hass, entry)
    for uid, e in base["entities"].items():
        assert uid in now["entities"], uid
        assert now["entities"][uid]["entity_id"] == e["entity_id"], uid
