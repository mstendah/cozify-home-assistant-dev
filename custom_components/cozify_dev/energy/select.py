"""Select entities for naming appliance events (see naming.py)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity

from .naming import CATEGORIES, NONE, TYPE_KEYS, NamingEntity, event_option, runtime_of

# Actions change the shared appliance learning state: one at a time
PARALLEL_UPDATES = 1

PERIODS = ["today", "week", "month"]


async def async_setup_entry(hass, entry, async_add_entities):
    rt = runtime_of(entry)
    if rt is None:
        return
    async_add_entities([
        EventSelect(entry, rt, "nilm_pick", "mdi:help-circle-outline"),
        CategorySelect(entry, rt, "nilm_category", "mdi:shape-outline"),
        TypeSelect(entry, rt, "nilm_type", "mdi:shape-outline"),
        EditSelect(entry, rt, "nilm_edit", "mdi:pencil"),
        EditTypeSelect(entry, rt, "nilm_edit_type", "mdi:shape-outline"),
        PeriodSelect(entry, rt, "nilm_period", "mdi:calendar-range"),
    ])


class EventSelect(NamingEntity, SelectEntity):
    """The latest unknown events; picking one starts naming it."""

    def _events(self) -> list[dict]:
        return list(self._rt.stats.get("unknown_events") or [])

    @property
    def options(self) -> list[str]:
        return [NONE, *(event_option(ev) for ev in self._events())]

    @property
    def current_option(self) -> str:
        ev = self._rt.unknown_event(self._rt.naming.get("cycle_id"))
        return event_option(ev) if ev else NONE

    @property
    def extra_state_attributes(self):
        ev = self._rt.unknown_event(self._rt.naming.get("cycle_id"))
        ev = ev or {}
        return {"cycle_id": ev.get("id"), "suggestion": ev.get("suggestion"), "choices": ev.get("choices") or [],
                "similar": ev.get("similar"), "start": ev.get("start"), "end": ev.get("end"),
                "power_w": ev.get("power_w"), "phases": ev.get("phases"),
                "waiting": max(0, len(self._events()) - 1) if ev else 0}

    async def async_select_option(self, option: str) -> None:
        if option == NONE:
            self._rt.async_pick(None)
            return
        for ev in self._events():
            if event_option(ev) == option:
                self._rt.async_pick(ev["id"])
                return


class EditSelect(NamingEntity, SelectEntity):
    """The appliance picked on the dashboard: its details are shown, and it can be renamed,
    merged, confirmed or removed."""

    @property
    def options(self) -> list[str]:
        return [NONE, *sorted(self._rt.appliances())]

    @property
    def current_option(self) -> str:
        name = self._rt.editing.get("name")
        return name if name in self._rt.appliances() else NONE

    @property
    def extra_state_attributes(self):
        rt, name = self._rt, self._rt.editing.get("name")
        if name not in rt.appliances():
            return {"source": None}
        run = rt.runs.get(name) or {}
        last = rt.seen.get(name) or {}
        period = lambda key: (rt.period_rows.get(key) or {}).get(name) or {}  # noqa: E731
        return {
            "source": rt.source(name), "category": rt.appliances().get(name), "running": rt.running(name),
            "power_w": rt.power_now(name) if rt.power_now(name) is not None else last.get("power_w"),
            "measured": name in rt.metered_appliances() or name in rt.thermal,
            "pattern": rt.pattern_of(name),
            "today_kwh": rt.energy_kwh(name), "today_cost": rt.cost_of(name),
            "runs_today": run.get("count", 0), "last_run_start": run.get("start") or last.get("start"),
            "last_run_end": run.get("end") or last.get("end"),
            "last_run_kwh": round(run.get("wh", 0.0) / 1000.0, 2) if run else None,
            "week_kwh": period("week").get("kwh"), "week_cost": period("week").get("cost"),
            "month_kwh": period("month").get("kwh"), "month_cost": period("month").get("cost"),
            "currency": rt.currency() if rt.currency else None,
        }

    async def async_select_option(self, option: str) -> None:
        # picking the same appliance again closes its details
        same = option == self._rt.editing.get("name")
        self._rt.async_pick_edit(None if option == NONE or same else option)


class CategorySelect(NamingEntity, SelectEntity):
    """The group of the appliance; it decides the icon."""

    _attr_options = CATEGORIES

    @property
    def current_option(self) -> str:
        cat = self._rt.naming.get("category") or "other"
        return cat if cat in CATEGORIES else "other"

    async def async_select_option(self, option: str) -> None:
        self._rt.async_set_naming(category=option)


class TypeSelect(NamingEntity, SelectEntity):
    """The type of the event being named (washing machine, oven ...), optional. A type that is not in the list
    is typed in the field below it. The type, when given, decides the group of the appliance (its icon)."""

    _attr_options = TYPE_KEYS

    @property
    def current_option(self) -> str:
        kind = self._rt.naming.get("type") or "other"
        return kind if kind in TYPE_KEYS else "other"

    async def async_select_option(self, option: str) -> None:
        self._rt.async_set_naming(type=option)


class EditTypeSelect(NamingEntity, SelectEntity):
    """The type of the appliance picked for a change. A type that is not in the list is typed in the field
    below it. Only an appliance you named yourself changes its icon."""

    _attr_options = TYPE_KEYS

    @property
    def available(self) -> bool:
        return super().available and bool(self._rt.editing.get("name"))

    @property
    def current_option(self) -> str:
        kind = self._rt.editing.get("type")
        return kind if kind in TYPE_KEYS else "other"

    async def async_select_option(self, option: str) -> None:
        self._rt.async_edit(type=option)


class PeriodSelect(NamingEntity, SelectEntity):
    """The period the dashboard shows where the electricity went for: today, 7 days or this month."""

    _attr_options = PERIODS

    @property
    def current_option(self) -> str:
        return self._rt.flow_period if self._rt.flow_period in PERIODS else "today"

    async def async_select_option(self, option: str) -> None:
        self._rt.flow_period = option if option in PERIODS else "today"
        self.async_write_ha_state()
