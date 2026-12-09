"""Several meters in one home: each meter has its own rooms, and a room belongs to one meter only."""
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, entity_registry as er, issue_registry as ir
from ..common import MockConfigEntry

from custom_components.cozify.energy.const import DOMAIN
from custom_components.cozify.energy.houses import excluded_areas, suggest_areas, unassigned_areas

from .conftest import METER_DATA


def _areas(hass, *names):
    reg = ar.async_get(hass)
    return [reg.async_create(n).id for n in names]


async def test_rooms_another_meter_has_taken_are_not_suggested(hass):
    kitchen, sauna, utility = _areas(hass, "Kitchen", "Sauna", "Utility room")
    main = MockConfigEntry(domain=DOMAIN, title="Main meter", data=METER_DATA, entry_id="main")
    group = MockConfigEntry(domain=DOMAIN, title="Sauna circuit", data={**METER_DATA, "power": ["sensor.group_l1"]},
                            entry_id="group")
    main.add_to_hass(hass)
    group.add_to_hass(hass)
    assert sorted(suggest_areas(hass, group)) == sorted([kitchen, sauna, utility])     # nothing taken yet
    hass.config_entries.async_update_entry(group, options={"appliance_areas": [sauna]})
    assert suggest_areas(hass, group) == [sauna]
    assert sorted(suggest_areas(hass, main)) == sorted([kitchen, utility])   # the circuit's room is left for it
    assert excluded_areas(hass, main) == {sauna}                # a room belongs to one meter
    assert excluded_areas(hass, group) == {kitchen, utility}


async def test_rooms_step_sets_name_and_rooms(hass, mock_meter):
    mock_meter()
    kitchen, far = _areas(hass, "Kitchen", "Farm, kitchen")
    entry = MockConfigEntry(domain=DOMAIN, title="Cozify Energy", data=METER_DATA,
                            options={"prefer_sse": False, "appliance_exclude_areas": [far]}, entry_id="h1")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "house"})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "house"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"house_name": "Example Road", "appliance_areas": [kitchen]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.title == "Example Road" and entry.options["appliance_areas"] == [kitchen]
    assert "appliance_exclude_areas" not in entry.options and entry.options["prefer_sse"] is False
    assert excluded_areas(hass, entry) == {far}


async def test_unassigned_room_with_devices_is_reported(hass, mock_meter):
    mock_meter()
    kitchen, sauna, garage = _areas(hass, "Kitchen", "Sauna", "Garage")
    reg = er.async_get(hass)
    plug = reg.async_get_or_create("sensor", "shelly", "g1", original_device_class="power")
    reg.async_update_entity(plug.entity_id, area_id=garage)
    for eid, title, areas in (("a", "Main meter", [kitchen]), ("b", "Sauna circuit", [sauna])):
        MockConfigEntry(domain=DOMAIN, title=title, data=METER_DATA, entry_id=eid,
                        options={"appliance_learning": True, "appliance_areas": areas}).add_to_hass(hass)
    assert unassigned_areas(hass) == ["Garage"]
    from custom_components.cozify.energy.houses import update_issue
    update_issue(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "unassigned_areas") is not None
    hass.config_entries.async_update_entry(hass.config_entries.async_get_entry("a"),
                                           options={"appliance_learning": True, "appliance_areas": [kitchen, garage]})
    update_issue(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "unassigned_areas") is None


async def test_meters_that_follow_every_room_are_listed_only_with_several_meters(hass, mock_meter):
    from custom_components.cozify.energy.houses import meters_without_rooms
    mock_meter()
    kitchen, sauna = _areas(hass, "Kitchen", "Sauna")
    a = MockConfigEntry(domain=DOMAIN, title="Main meter", data=METER_DATA, entry_id="a",
                        options={"appliance_learning": True})
    a.add_to_hass(hass)
    assert meters_without_rooms(hass) == []                 # one meter: it measures the whole home
    b = MockConfigEntry(domain=DOMAIN, title="Second meter", data=METER_DATA, entry_id="b",
                        options={"appliance_learning": True, "appliance_areas": [sauna]})
    b.add_to_hass(hass)
    assert meters_without_rooms(hass) == ["Main meter"]
    hass.config_entries.async_update_entry(a, options={"appliance_learning": True, "appliance_areas": [kitchen]})
    assert meters_without_rooms(hass) == []


async def test_the_rooms_on_the_floor_of_the_meter_are_suggested(hass):
    from homeassistant.helpers import device_registry as dr, floor_registry as fr
    from custom_components.cozify.energy.houses import _own_floor_areas
    floors, areas = fr.async_get(hass), ar.async_get(hass)
    upstairs = floors.async_create("Upstairs").floor_id
    downstairs = floors.async_create("Downstairs").floor_id
    hall = areas.async_create("Hall", floor_id=upstairs)
    bedroom = areas.async_create("Bedroom", floor_id=upstairs)
    areas.async_create("Cellar", floor_id=downstairs)
    entry = MockConfigEntry(domain=DOMAIN, data=METER_DATA)
    entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("x", "meter")},
                                           suggested_area="Hall")
    from ..common import device_by_identifier
    reg = dr.async_get(hass)
    reg.async_update_device(device_by_identifier(reg, ("x", "meter"), entry.entry_id).id, area_id=hall.id)
    from ..common import device_by_identifier
    device = device_by_identifier(dr.async_get(hass), ("x", "meter"), entry.entry_id)
    assert _own_floor_areas(hass, device) == {hall.id, bedroom.id}
    assert _own_floor_areas(hass, None) == set()
