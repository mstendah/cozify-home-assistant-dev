"""Setting up appliance learning: the three kinds of meter, the home questions, and changing the meter later."""
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.cozify.energy.const import DOMAIN

from ..common import MockConfigEntry
from .conftest import ENERGY, EXPORT, METER_DATA, POWER, PRICE, REACTIVE, TOTAL
from .test_source import HAN_ID, _han, _hub_device

FORM = {"power_l1": POWER[0], "power_l2": POWER[1], "power_l3": POWER[2],
        "export_l1": EXPORT[0], "export_l2": EXPORT[1], "export_l3": EXPORT[2],
        "reactive_l1": REACTIVE[0], "reactive_l2": REACTIVE[1], "reactive_l3": REACTIVE[2],
        "total_power": TOTAL, "energy": ENERGY, "price": PRICE}


async def _menu(hass):
    """The integration's menu, then appliance learning's own."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU and result["menu_options"][-3:] == ["han", "hub", "energy"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "energy"})
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "energy"
    return result


async def _finish(hass, result, home=None, models=None):
    """The home questions and the last page."""
    assert result["step_id"] == "home"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], home or {})
    if models is not None:
        assert result["step_id"] == "household_models"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], models)
    assert result["step_id"] == "more"
    return await hass.config_entries.flow.async_configure(result["flow_id"], {})


async def test_any_meter_with_its_sensors(hass, mock_meter):
    mock_meter()
    menu = await _menu(hass)
    assert menu["menu_options"] == ["energy_entities"]                     # no HAN, no hub, nothing to take over
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_entities"})
    assert form["step_id"] == "energy_entities"
    result = await hass.config_entries.flow.async_configure(form["flow_id"], FORM)
    done = await _finish(hass, result, {"household_heating": "electric", "household_appliances": ["sauna"]},
                         {"model_sauna": " Harvia KIP90 "})
    assert done["type"] is FlowResultType.CREATE_ENTRY and done["title"] == "Cozify Energy"
    assert done["data"] == METER_DATA
    assert done["options"] == {"household_heating": "electric", "household_appliances": ["sauna"],
                               "household_models": {"sauna": "Harvia KIP90"}, "setup_done": True,
                               "entity_names": "english"}
    await hass.async_block_till_done()
    # the same meter twice is refused
    menu = await _menu(hass)
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_entities"})
    again = await hass.config_entries.flow.async_configure(form["flow_id"], FORM)
    assert again["type"] is FlowResultType.ABORT and again["reason"] == "already_configured"


async def test_one_total_is_enough(hass, mock_meter):
    mock_meter()
    menu = await _menu(hass)
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_entities"})
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"power_l1": TOTAL})
    done = await _finish(hass, result)
    assert done["data"]["power"] == [TOTAL] and done["data"]["export"] == []
    assert done["options"] == {"setup_done": True, "entity_names": "english"}


async def test_wrong_sensors_are_named(hass, mock_meter):
    mock_meter()
    hass.states.async_set("sensor.current", "5", {"unit_of_measurement": "A", "device_class": "current"})
    hass.states.async_set("sensor.energy_w", "5", {"unit_of_measurement": "W", "device_class": "energy"})
    hass.states.async_set("sensor.price_plain", "5", {"unit_of_measurement": "EUR"})
    menu = await _menu(hass)
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_entities"})
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {
        "power_l1": POWER[0], "power_l2": "sensor.current", "export_l1": EXPORT[0], "reactive_l1": POWER[1],
        "total_power": "sensor.missing", "energy": "sensor.energy_w", "price": "sensor.price_plain"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "phases", "power_l1": "not_power", "export_l1": "same_phases",
                                "reactive_l1": "same_phases", "total_power": "not_power",
                                "energy": "not_energy", "price": "not_price"}
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"power_l1": TOTAL,
                                                                              "reactive_l1": TOTAL})
    assert result["errors"] == {"reactive_l1": "not_reactive"}


async def test_a_cozify_han_as_the_meter(hass):
    _han(hass)
    menu = await _menu(hass)
    assert menu["menu_options"] == ["energy_han", "energy_entities"]
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_han"})
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"meter_entry": HAN_ID})
    done = await _finish(hass, result)
    assert done["title"] == "Cozify HAN"
    assert done["data"] == {"kind": "energy", "source": "han", "meter_entry": HAN_ID}
    assert done["result"].unique_id == f"energy_han_{HAN_ID}"


async def test_a_cozify_han_without_its_sensors(hass):
    _han_entry, _dev, ids = _han(hass)
    menu = await _menu(hass)
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_han"})
    er.async_get(hass).async_remove(ids["pi_2"])                  # removed while the form was open
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"meter_entry": HAN_ID})
    assert result["errors"] == {"base": "meter_missing"}


async def test_a_meter_behind_a_cozify_hub(hass, mock_meter):
    mock_meter()
    hass.states.async_set("sensor.price_plain", "5", {"unit_of_measurement": "EUR"})
    hub, _dev, _ids = _hub_device(hass, "main_meter", ("active_power", "total_power"))
    menu = await _menu(hass)
    assert menu["menu_options"] == ["energy_hub", "energy_entities"]
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_hub"})
    choice = f"{hub.entry_id}:main_meter"
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"meter_device": choice,
                                                                              "price": "sensor.price_plain"})
    assert result["errors"] == {"price": "not_price"}
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"meter_device": choice, "price": PRICE})
    done = await _finish(hass, result)
    assert done["title"] == "Main meter"
    assert done["data"] == {"kind": "energy", "source": "hub", "meter_entry": hub.entry_id,
                            "meter_device": "main_meter", "price": PRICE}


async def test_a_hub_device_that_lost_its_power_sensor(hass):
    hub, _dev, _ids = _hub_device(hass, "main_meter", ("active_power",))
    _hub, _other, ids = _hub_device(hass, "other_meter", ("power",), hub=hub)
    menu = await _menu(hass)
    form = await hass.config_entries.flow.async_configure(menu["flow_id"], {"next_step_id": "energy_hub"})
    er.async_get(hass).async_remove(ids["power"])                  # removed while the form was open
    result = await hass.config_entries.flow.async_configure(form["flow_id"],
                                                            {"meter_device": f"{hub.entry_id}:other_meter"})
    assert result["errors"] == {"base": "meter_missing"}


async def test_the_meter_entities_can_be_changed_later(hass, mock_meter):
    mock_meter()
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA, options={"setup_done": True},
                            unique_id=f"energy_entities_{POWER[0]}")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "energy_reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"power_l1": "sensor.none"})
    assert result["errors"] == {"power_l1": "not_power"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"power_l1": TOTAL,
                                                                                "energy": ENERGY})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["power"] == [TOTAL] and entry.data["price"] is None
    assert entry.unique_id == f"energy_entities_{TOTAL}"


async def test_the_price_of_a_han_or_hub_meter_can_be_changed_later(hass, mock_meter):
    mock_meter()
    hass.states.async_set("sensor.price_plain", "5", {"unit_of_measurement": "EUR"})
    _han(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={"kind": "energy", "source": "han", "meter_entry": HAN_ID},
                            options={"setup_done": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure_price"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"price": "sensor.price_plain"})
    assert result["errors"] == {"price": "not_price"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"price": PRICE})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["price"] == PRICE and entry.runtime_data.meter.price == PRICE
