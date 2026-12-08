"""Device triggers on the hub's own device: scenes and rules, for the hub only."""
import pytest
import voluptuous as vol
from homeassistant.components import automation
from homeassistant.components.device_automation import DeviceAutomationType, async_get_device_automations
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

from custom_components.cozify.device_trigger import _labels, async_attach_trigger, async_get_triggers
from custom_components.cozify.hub.const import EVENT_HUB

from custom_components.cozify.hub.han_link import hub_device as hub_device_of

from ..common import MockConfigEntry
from .conftest import DEVICES, HUB_ID
from .test_families import RULE, SCENE, poll, setup

DOMAIN = "cozify"


@pytest.fixture
async def hub(hass, hub_http):
    hub_http.deltas = True
    return await setup(hass, hub_http, rules={"rule-1": RULE}, scenes={"scene-1": SCENE})


def hub_device(hass, entry):
    return hub_device_of(hass, entry.entry_id, HUB_ID)


def device_behind(hass, entry):
    return hub_device_of(hass, entry.entry_id, "dev-light")


async def test_the_hub_device_offers_its_scenes_and_rules(hass, hub):
    found = await async_get_device_automations(hass, DeviceAutomationType.TRIGGER, [hub_device(hass, hub).id])
    ours = [t for t in found[hub_device(hass, hub).id] if t["domain"] == DOMAIN]
    assert {(t["type"], t["subtype"], t["object_id"]) for t in ours} == {
        ("scene_activated", "Evening", "scene-1"), ("scene_deactivated", "Evening", "scene-1"),
        ("rule_enabled", "Night light", "rule-1"), ("rule_disabled", "Night light", "rule-1")}


async def test_other_devices_have_none(hass, hub):
    assert await async_get_triggers(hass, device_behind(hass, hub).id) == []
    assert await async_get_triggers(hass, "no-such-device") == []
    # the device of a HAN entry, and a hub that is not loaded
    registry = dr.async_get(hass)
    han = MockConfigEntry(domain=DOMAIN, unique_id="han-1", data={"kind": "han"})
    han.add_to_hass(hass)
    device = registry.async_get_or_create(config_entry_id=han.entry_id, identifiers={(DOMAIN, "han-uuid")})
    assert await async_get_triggers(hass, device.id) == []
    await hass.config_entries.async_unload(hub.entry_id)
    assert await async_get_triggers(hass, hub_device(hass, hub).id) == []


async def test_a_trigger_for_something_that_is_not_a_hub_is_refused(hass, hub):
    config = {"device_id": device_behind(hass, hub).id, "type": "scene_activated", "object_id": "scene-1"}
    with pytest.raises(vol.Invalid):
        await async_attach_trigger(hass, config, None, None)


def test_scenes_with_the_same_name_are_told_apart():
    labels = dict(_labels({"aaaa-1": "Scene", "bbbb-2": "Scene", "cccc": "Other"}))
    assert labels == {"aaaa-1": "Scene (aaaa)", "bbbb-2": "Scene (bbbb)", "cccc": "Other"}


async def test_the_events_fire_and_a_trigger_follows_the_id_not_the_name(hass, hub, hub_http):
    events, calls = [], []
    hass.bus.async_listen(EVENT_HUB, lambda event: events.append(event.data))
    hass.services.async_register("test", "automation", lambda call: calls.append(call.data))
    assert await async_setup_component(hass, automation.DOMAIN, {automation.DOMAIN: [{
        "trigger": {"platform": "device", "domain": DOMAIN, "device_id": hub_device(hass, hub).id,
                    "type": "scene_activated", "subtype": "An old name", "object_id": "scene-1"},
        "action": {"service": "test.automation", "data": {"name": "{{ trigger.event.data.name }}"}}}]})
    await hass.async_block_till_done()
    await poll(hass)
    assert not events  # nothing changed, nothing announced
    hub_http.push("SCENE_DELTA", "scenes", "scene-1", {**SCENE, "isOn": True})
    hub_http.push("RULE_DELTA", "rules", "rule-1", {**RULE, "is_on": False})
    await poll(hass)
    assert {(e["type"], e["object_id"]) for e in events} == {("scene_activated", "scene-1"),
                                                             ("rule_disabled", "rule-1")}
    assert calls == [{"name": "Evening"}] and all(e["hub_id"] == HUB_ID for e in events)
