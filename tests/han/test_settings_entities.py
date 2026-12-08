"""The number and switch settings of a Cozify HAN write the same options as Configure and nothing else."""
import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.const import DOMAIN
from custom_components.cozify.han.dashboard import meters
from custom_components.cozify.han.number import SETTINGS

from .conftest import setup_han


def _id(hass, entry, domain, key):
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_setting_{key}")
    assert entity_id, key
    return entity_id


async def test_the_switches_follow_the_options_and_the_live_stream_starts_on(hass, mock_han):
    mock_han()
    entry = await setup_han(hass, {})
    assert hass.states.get(_id(hass, entry, "switch", "dashboard_advanced")).state == "off"
    assert hass.states.get(_id(hass, entry, "switch", "prefer_sse")).state == "on"
    assert meters(hass)[0]["sse"] is True


async def test_turning_a_switch_on_changes_only_that_option(hass, mock_han):
    mock_han()
    entry = await setup_han(hass, {"cheap_hours": 4})
    switch = _id(hass, entry, "switch", "dashboard_advanced")
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["dashboard_advanced"] is True and entry.options["cheap_hours"] == 4
    assert hass.states.get(switch).state == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["dashboard_advanced"] is False


async def test_the_live_stream_switch_writes_prefer_sse(hass, mock_han):
    mock_han()
    entry = await setup_han(hass, {})
    sse = _id(hass, entry, "switch", "prefer_sse")
    await hass.services.async_call("switch", "turn_off", {"entity_id": sse}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["prefer_sse"] is False
    assert hass.states.get(sse).state == "off"


async def test_the_numbers_write_the_options_as_numbers(hass, mock_han):
    mock_han()
    entry = await setup_han(hass, {"prefer_sse": False})
    margin = _id(hass, entry, "number", "price_margin")
    assert float(hass.states.get(margin).state) == 0.0
    assert hass.states.get(margin).attributes["unit_of_measurement"] == "c/kWh"
    await hass.services.async_call("number", "set_value", {"entity_id": margin, "value": 0.45}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["price_margin"] == 0.45               # a number, which the price code reads with float()
    interval = _id(hass, entry, "number", "update_interval")
    assert float(hass.states.get(interval).state) == 5.0       # the default of the integration
    await hass.services.async_call("number", "set_value", {"entity_id": interval, "value": 20}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["update_interval"] == 20 and isinstance(entry.options["update_interval"], int)
    fee = _id(hass, entry, "number", "fee_energy_month")
    assert hass.states.get(fee).attributes["unit_of_measurement"] == "EUR/month"


async def test_a_value_typed_with_a_comma_or_not_a_number_still_shows(hass, mock_han):
    mock_han()
    entry = await setup_han(hass, {"price_margin": "0,5", "electricity_tax": "x", "prefer_sse": False})
    assert float(hass.states.get(_id(hass, entry, "number", "price_margin")).state) == 0.5
    assert float(hass.states.get(_id(hass, entry, "number", "electricity_tax")).state) == 0.0


def test_every_number_lies_inside_its_own_range():
    for option, name, icon, low, high, step, unit, default in SETTINGS:
        assert low <= default <= high, option
        assert name and icon.startswith("mdi:")
    assert {row[0] for row in SETTINGS} == {"update_interval", "price_margin", "electricity_tax",
                                            "fee_energy_month", "fee_transfer_month"}


@pytest.mark.parametrize("platform", ["number", "switch", "binary_sensor"])
async def test_the_top_level_platform_hands_a_han_entry_to_its_kind(hass, mock_han, platform):
    mock_han()
    entry = await setup_han(hass, {})
    reg = er.async_get(hass)
    assert [e for e in er.async_entries_for_config_entry(reg, entry.entry_id) if e.domain == platform]
