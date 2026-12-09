"""What the appliance learning sees: unknown and latest events, what runs now, where today's electricity went."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower

from .entity import EnergyEntity
from .naming import runtime_of

# The learning writes the states itself, so updates need no limit
PARALLEL_UPDATES = 0


def listen_once_safe(hass, event_type, callback):
    """Like bus.async_listen_once, but the returned remover is safe after the event has fired.

    Home Assistant removes a one-time listener itself when it fires; removing it again when the
    entry is unloaded logged "Unable to remove unknown job listener".
    """
    state = {"unsub": None}

    async def _run(event):
        state["unsub"] = None
        await callback(event)

    state["unsub"] = hass.bus.async_listen_once(event_type, _run)

    def _remove():
        unsub, state["unsub"] = state["unsub"], None
        if unsub is not None:
            unsub()

    return _remove


async def async_setup_entry(hass, entry, async_add_entities):
    rt = runtime_of(entry)
    if rt is None:
        return
    from .learning import ROLE_DUPLICATE
    if getattr(getattr(entry, "runtime_data", None), "role", None) == ROLE_DUPLICATE:
        async_add_entities([CompareSensor(entry, rt)])

    async def _backfill(_event=None) -> None:
        await rt.async_backfill_today()

    if hass.is_running:
        entry.async_create_background_task(hass, _backfill(), "cozify_energy_backfill_today")
    else:       # at start-up the recorder and the other integrations are not ready yet
        entry.async_on_unload(listen_once_safe(hass, "homeassistant_started", _backfill))
    await hass.async_add_executor_job(rt.refresh_energy)
    async_add_entities([
        NilmUnknownSensor(entry, rt), NilmLastSensor(entry, rt), NilmActiveSensor(entry, rt),
        NilmTodaySensor(entry, rt), NilmBaseSensor(entry, rt), NilmStatusSensor(entry, rt),
    ])


class _NilmBase(EnergyEntity, SensorEntity):
    """Common base for the appliance learning sensors."""

    _unrecorded_attributes = frozenset({"events", "appliances", "alternatives"})
    KEY = ""
    ICON = None

    def __init__(self, entry, runtime) -> None:
        super().__init__(entry, runtime, self.KEY)
        self._attr_icon = self.ICON


class NilmUnknownSensor(_NilmBase):
    """Number of detected events nobody has named yet."""

    KEY, ICON = "nilm_unknown", "mdi:help-circle-outline"
    is_status = True   # refreshed with the background statistics
    _attr_native_unit_of_measurement = "events"

    # Read from the runtime's cache, which is refreshed in the background: this
    # entity updates with every reading and must not query the database then.
    @property
    def native_value(self):
        return (self._rt.stats.get("cycles") or {}).get("new")

    @property
    def extra_state_attributes(self):
        return {"events": self._rt.stats.get("unknown_events", [])}


class NilmLastSensor(_NilmBase):
    """The most recently completed appliance cycle."""

    KEY, ICON = "nilm_last", "mdi:washing-machine"

    @property
    def native_value(self):
        last = self._rt.last
        if not last:
            return None
        return last.get("label") or "unknown"

    @property
    def extra_state_attributes(self):
        return dict(self._rt.last or {})


class NilmActiveSensor(_NilmBase):
    """Estimated appliances running right now (from the on-step alone)."""

    KEY, ICON = "nilm_active", "mdi:flash"
    _attr_native_unit_of_measurement = "appliances"

    def _est(self):
        return self._rt.active_estimates()

    @property
    def native_value(self):
        return len(self._est())

    @property
    def extra_state_attributes(self):
        return {"appliances": [
            {"name": (sig.name if sig and sc >= 0.4 else "unknown"), "power_w": round(abs(ev.total)),
             "since": ev.ts, "confidence": round(sc, 2)}
            for ev, sig, sc in self._est()]}


class NilmTodaySensor(_NilmBase):
    """Electricity used today, split into the appliances it went to and the rest."""

    KEY, ICON = "nilm_today", "mdi:chart-sankey"
    _unrecorded_attributes = frozenset({"appliances", "week", "month"})
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return self._rt.today()["total_kwh"]

    @property
    def extra_state_attributes(self):
        today = self._rt.today()
        history = self._rt.history or {}
        return {"known_kwh": today["known_kwh"], "unknown_kwh": today["unknown_kwh"],
                "base_kwh": today["base_kwh"], "base_w": today["base_w"],
                "appliances": today["appliances"],
                "week": history.get("week"), "month": history.get("month"),
                "week_total_kwh": (history.get("week") or {}).get("total_kwh"),
                "month_total_kwh": (history.get("month") or {}).get("total_kwh"),
                "currency": self._rt.currency() if self._rt.currency else None}


class NilmBaseSensor(_NilmBase):
    """What is always on: the lowest ten-minute level of the house today, without measured devices."""

    KEY, ICON = "nilm_base", "mdi:power-sleep"
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_device_class = SensorDeviceClass.POWER

    @property
    def native_value(self):
        return self._rt.base_today()[0]

    @property
    def extra_state_attributes(self):
        hist = self._rt.history or {}
        return {"energy_today_kwh": self._rt.today()["base_kwh"],
                "energy_week_kwh": (hist.get("week") or {}).get("base_kwh"),
                "energy_month_kwh": (hist.get("month") or {}).get("base_kwh")}


class CompareSensor(_NilmBase):
    """A whole-connection duplicate: its total power less the main meter's (they measure the same connection)."""

    KEY, ICON = "nilm_compare", "mdi:compare-horizontal"
    is_status = True
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_device_class = SensorDeviceClass.POWER
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        from .learning import compare
        return compare(self.hass, self._entry)


class NilmStatusSensor(_NilmBase):
    """What appliance learning is doing: followed devices, metered devices, hints, the meter's readings."""

    KEY, ICON = "nilm_status", "mdi:brain"
    is_status = True
    _unrecorded_attributes = frozenset({"cycles", "followed", "metered", "subtracted_w", "hints",
                                        "named_appliances", "model_loaded", "last_history",
                                        "history_running", "meter"})
    _attr_native_unit_of_measurement = "devices"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return sum((self._rt.stats.get("followed") or {}).values())

    @property
    def extra_state_attributes(self):
        attrs = {k: v for k, v in self._rt.stats.items() if k != "unknown_events"}
        attrs["meter"] = self._rt.meter_status()
        attrs["learning_id"] = self._entry.entry_id      # the meter in the actions (entry_id)
        data = getattr(self._entry, "runtime_data", None)
        if (role := getattr(data, "role", None)) is not None:
            attrs["role"] = role
        if getattr(data, "silent_groups", None):
            # group circuits not subtracted now: silent for over 90 s (a hub offline)
            attrs["silent_groups"] = sorted(data.silent_groups)
        return attrs
