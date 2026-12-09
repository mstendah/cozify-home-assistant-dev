"""Test helpers from whichever Home Assistant test package is installed.

Home Assistant 2026.11 and later: pytest-homeassistant (from Home Assistant core). Up to 2026.10:
pytest-homeassistant-custom-component, which stopped at 2026.10. Never install both.
"""
try:
    from pytest_homeassistant.common import (  # noqa: F401
        MockConfigEntry as _MockConfigEntry, async_capture_events, async_fire_time_changed, mock_restore_cache,
    )
    from pytest_homeassistant.components.recorder.common import async_wait_recording_done  # noqa: F401
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse  # noqa: F401
except ImportError:
    from pytest_homeassistant_custom_component.common import (  # noqa: F401
        MockConfigEntry as _MockConfigEntry, async_capture_events, async_fire_time_changed, mock_restore_cache,
    )
    from pytest_homeassistant_custom_component.components.recorder.common import (  # noqa: F401
        async_wait_recording_done,
    )
    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse  # noqa: F401


class MockConfigEntry(_MockConfigEntry):
    """An entry as the current release makes it (minor version 2); a test of the migration passes minor_version=1."""

    def __init__(self, *args, minor_version=2, **kwargs):
        super().__init__(*args, minor_version=minor_version, **kwargs)


async def process(rt, data):
    """Feed one reading in the shape the Cozify HAN reported it ({"realtime": {"pi": [total, L1, L2, L3], ...}})."""
    realtime = (data or {}).get("realtime") or {}
    try:
        pi, pe, r = realtime.get("pi") or realtime.get("p"), realtime.get("pe") or [0, 0, 0, 0], realtime.get("r")
        p = [float(pi[i]) - float(pe[i] if len(pe) > i else 0) for i in (1, 2, 3)]
        q = [float(r[i]) for i in (1, 2, 3)] if r and len(r) > 3 else None
    except (TypeError, ValueError, IndexError):
        return
    await rt.async_feed(p, q)


def device_by_identifier(registry, identifier, entry_id=None):
    """A device by its identifier and config entry: the registry method of newer Home Assistant, or its older lookup."""
    if hasattr(registry, "async_get_device_by_identifier"):
        return registry.async_get_device_by_identifier(identifier, entry_id)
    device = registry.async_get_device(identifiers={identifier})
    return device if device is not None and (entry_id is None or entry_id in device.config_entries) else None
