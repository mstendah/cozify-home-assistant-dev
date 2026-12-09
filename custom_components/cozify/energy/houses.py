"""Which rooms belong to which meter.

With several learning meters (a main meter and its group circuits, learning.py), each meter can be given the
areas it measures. An area belongs to one meter only; devices in the other meters' areas are not followed by
it, so a load behind a group circuit is learned by that circuit's meter.
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

AREAS = "appliance_areas"
EXCLUDE = "appliance_exclude_areas"
FOLLOWED = {"switch", "climate", "water_heater", "fan"}


def all_areas(hass: HomeAssistant) -> dict[str, str]:
    return {a.id: a.name for a in ar.async_get(hass).async_list_areas()}


def _learnings(hass: HomeAssistant) -> list:
    """Every learning meter: those set up, and appliance learning entries not (yet) loaded."""
    from .learning import energy_learning, registered
    found = registered(hass)
    keys = {learning.key for learning in found}
    return found + [energy_learning(e) for e in hass.config_entries.async_entries(DOMAIN)
                    if e.data.get("kind") == "energy" and e.data.get("source", "entities") == "entities"
                    and e.entry_id not in keys]


def _claims(hass: HomeAssistant) -> dict[str, list]:
    """The rooms each learning meter of the installation has taken, by its learning key: from the options of
    every configured meter, so a meter that has not started yet (a hub that starts after the HAN) still keeps
    its rooms from the others."""
    from .const import KIND, KIND_ENERGY, KIND_HAN, KIND_HUB, SOURCE
    from .learning import METERS, registered

    out: dict[str, list] = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        kind = entry.data.get(KIND)
        if kind == KIND_HAN or (kind == KIND_ENERGY and entry.data.get(SOURCE, "entities") == "entities"):
            out[entry.entry_id] = list(entry.options.get(AREAS) or [])
        elif kind == KIND_HUB:
            for device_id, options in (entry.options.get(METERS) or {}).items():
                out[f"hub_{device_id}"] = list((options or {}).get(AREAS) or [])
    for learning in registered(hass):           # what is running now wins
        out[learning.key] = list(learning.options.get(AREAS) or [])
    return out


def claimed_by_others(hass: HomeAssistant, entry) -> set[str]:
    out: set[str] = set()
    for key, areas in _claims(hass).items():
        if key != entry.entry_id:
            out |= set(areas)
    return out


def excluded_areas(hass: HomeAssistant, entry) -> set[str]:
    """Areas whose devices this entry does not follow."""
    out = set(entry.options.get(EXCLUDE) or []) | claimed_by_others(hass, entry)
    mine = entry.options.get(AREAS)
    if mine:
        out |= set(all_areas(hass)) - set(mine)
    return out


def _own_floor_areas(hass: HomeAssistant, device) -> set[str]:
    """The rooms on the same floor as the meter's own device, when the device has a room and the room a floor
    (what a user who has set up floors in Home Assistant expects the meter to measure)."""
    areas = ar.async_get(hass)
    own = areas.async_get_area(device.area_id) if device is not None and device.area_id else None
    if own is None or not own.floor_id:
        return set()
    return {a.id for a in areas.async_list_areas() if a.floor_id == own.floor_id}


def suggest_areas(hass: HomeAssistant, entry) -> list[str]:
    """The rooms to tick by default: the saved ones; else, with several meters, the rooms on the meter's own
    floor that no other meter has taken; else every room no other meter has taken."""
    saved = entry.options.get(AREAS)
    if saved:
        return [a for a in saved if a in all_areas(hass)]
    taken = claimed_by_others(hass, entry) | set(entry.options.get(EXCLUDE) or [])
    free = [i for i in all_areas(hass) if i not in taken]
    if len(_learnings(hass)) > 1:
        from .learning import Learning, meter_device
        floor = _own_floor_areas(hass, meter_device(hass, entry) if isinstance(entry, Learning) else None)
        if floor and (own := [i for i in free if i in floor]):
            return own
    return free


def meters_without_rooms(hass: HomeAssistant) -> list[str]:
    """With several meters: the ones that follow every room, so devices in one building are learned by all."""
    learning = _learnings(hass)
    if len(learning) < 2:
        return []
    names: list[str] = []
    for e in learning:
        if e.options.get(AREAS):
            continue
        title = (e.title or "").strip()
        base = title if title.strip("?") else "Unnamed meter"
        name, n = base, 1
        while name in names:  # two meters can share a title: keep them apart
            n += 1
            name = f"{base} ({n})"
        names.append(name)
    return sorted(names)


def unassigned_areas(hass: HomeAssistant) -> list[str]:
    """With several meters: areas with devices worth following that no meter has taken."""
    learning = _learnings(hass)
    if len(learning) < 2 or not all(e.options.get(AREAS) for e in learning):
        return []
    taken: set[str] = set()
    for e in learning:
        taken |= set(e.options.get(AREAS) or []) | set(e.options.get(EXCLUDE) or [])
    ents, devs = er.async_get(hass), dr.async_get(hass)
    busy: set[str] = set()
    for e in ents.entities.values():
        if e.disabled_by or e.platform == DOMAIN:
            continue
        if e.domain in FOLLOWED or (e.domain == "sensor" and (e.device_class or e.original_device_class) == "power"):
            dev = devs.async_get(e.device_id) if e.device_id else None
            area = e.area_id or (dev.area_id if dev else None)
            if area:
                busy.add(area)
    names = all_areas(hass)
    return sorted(names[a] for a in busy - taken if a in names)


def update_issue(hass: HomeAssistant) -> None:
    open_meters = meters_without_rooms(hass)
    if open_meters:
        ir.async_create_issue(hass, DOMAIN, "meters_without_rooms", is_fixable=False,
                              severity=ir.IssueSeverity.WARNING, translation_key="meters_without_rooms",
                              translation_placeholders={"meters": ", ".join(open_meters[:12])})
    else:
        ir.async_delete_issue(hass, DOMAIN, "meters_without_rooms")
    rooms = unassigned_areas(hass)
    if rooms:
        ir.async_create_issue(hass, DOMAIN, "unassigned_areas", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key="unassigned_areas",
                              translation_placeholders={"rooms": ", ".join(rooms[:12])})
    else:
        ir.async_delete_issue(hass, DOMAIN, "unassigned_areas")
    # An appliance learning entry whose household questions have not been answered: say so once. The learning
    # of a Cozify HAN or a hub's meter, which starts by itself, asks on its dashboard instead.
    from .household import answered
    for entry in _learnings(hass):
        key = f"household_{entry.entry_id}"
        options = entry.options
        if entry.host.data.get("kind") == "energy" and not (
                options.get("setup_done") or options.get("test_device") or answered(options)):
            ir.async_create_issue(hass, DOMAIN, key, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="household_unanswered",
                                  translation_placeholders={"house": entry.title})
        else:
            ir.async_delete_issue(hass, DOMAIN, key)
