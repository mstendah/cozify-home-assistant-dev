"""Moving from the official Cozify HAN 1.0.14 must keep every entity as it was.

tests/han/data/entities_1_0_14.json was recorded from the official 1.0.14 with the same mocked HAN:
unique id -> entity id, name, device class, unit and state class, and the device. Imported into this
integration, an entry 1.0.14 made must give the same values for all of them, so history and the Energy
dashboard carry over.
"""
import importlib.util
import json
from pathlib import Path

from homeassistant.const import CONF_HOST
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from ..common import MockConfigEntry

from custom_components.cozify.han.const import DOMAIN
from custom_components.cozify import takeover
from custom_components.cozify.const import OLD_HAN_DOMAIN

from .conftest import HAN_INFO, HOST

ROOT = Path(__file__).resolve().parents[2]
_BUILD = ROOT / "tools" / "make_production.py"   # only in the dev copy
if _BUILD.exists():
    _spec = importlib.util.spec_from_file_location("make_production", _BUILD)
    make_production = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(make_production)
    rename = make_production.rename
else:   # the production repository already has the production names
    def rename(text):
        return text


async def test_every_1_0_14_entity_is_unchanged(hass, mock_han):
    """An entry Cozify HAN 1.0.14 made, with its registry as it left it, is imported: every entity id,
    name, class and unit stays, so history and the Energy dashboard carry over."""
    mock_han()
    old = json.loads((Path(__file__).parent / "data" / "entities_1_0_14.json").read_text())
    han = MockConfigEntry(domain=OLD_HAN_DOMAIN, data={CONF_HOST: HOST}, entry_id="E1", title="Cozify HAN",
                          options={"update_interval": 5}, version=1, minor_version=1)
    han.add_to_hass(hass)
    # the device as 1.0.14 left it: identified by the MAC address, put in a room by the user
    area = ar.async_get(hass).async_get_or_create("Utility room")
    before = dr.async_get(hass).async_get_or_create(
        config_entry_id="E1", identifiers={tuple(i) for i in old["devices"][0]["identifiers"]},
        name="Cozify HAN", manufacturer="Cozify", model="HAN Reader")
    dr.async_get(hass).async_update_device(before.id, area_id=area.id)
    reg = er.async_get(hass)
    for uid, want in old["entities"].items():
        domain, object_id = want["entity_id"].split(".", 1)
        reg.async_get_or_create(domain, OLD_HAN_DOMAIN, uid, config_entry=han, device_id=before.id,
                                suggested_object_id=object_id, original_device_class=want["dc"],
                                unit_of_measurement=want["unit"])

    data, options = takeover.import_entry(han)
    entry = MockConfigEntry(domain=DOMAIN, title=han.title, data=data, options=options, entry_id="N1")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ents = {e.unique_id: e for e in er.async_entries_for_config_entry(reg, "N1")}
    for uid, want in old["entities"].items():
        new_uid = "N1" + uid[len("E1"):]
        assert new_uid in ents, f"{uid} ({want['name']}) is missing"
        e = ents[new_uid]
        state = hass.states.get(e.entity_id)
        # the name users see: the entity is named after its device (has_entity_name), so the registry keeps
        # only the part after "Cozify HAN", and Home Assistant shows the two together
        shown = state.attributes.get("friendly_name") if state else f"Cozify HAN {e.original_name}"
        got = {"entity_id": rename(e.entity_id), "name": rename(shown), "dc": e.original_device_class,
               "unit": e.unit_of_measurement, "sc": state.attributes.get("state_class") if state else None}
        # the device is now named for the HAN itself, "Cozify HAN <serial>"; entity ids stay
        want = {**want, "name": want["name"].replace("Cozify HAN", f"Cozify HAN {HAN_INFO['serial']}", 1)}
        assert got == want, uid
    assert er.async_entries_for_config_entry(reg, "E1") == []

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), "N1")
    assert len(devices) == 1
    dev = devices[0]
    want = old["devices"][0]
    # a device of this integration, in the same room; identified by the HAN's uuid, and the MAC address
    # it had is a connection
    assert dev.identifiers == {(DOMAIN, HAN_INFO["uuid"])} and dev.area_id == area.id
    assert {(dr.CONNECTION_NETWORK_MAC, mac) for _, mac in want["identifiers"]} <= dev.connections
    assert (rename(dev.name), dev.manufacturer) == (f"Cozify HAN {HAN_INFO['serial']}", want["manufacturer"])
    assert dev.model == "HAN"  # "Cozify HAN" with the manufacturer; 1.0.14 said "HAN Reader"
    assert dr.async_get(hass).async_get(before.id) is None              # the old one is gone, nothing left on it
