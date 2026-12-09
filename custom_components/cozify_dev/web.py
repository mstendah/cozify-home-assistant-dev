"""The dashboards' JavaScript, served by the integration from its frontend/ folder at /cozify_dev."""
from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

URL_BASE = f"/{DOMAIN}"
FOLDER = Path(__file__).parent / "frontend"
_SERVED = f"{DOMAIN}_frontend"


async def async_serve(hass: HomeAssistant, js_file: str) -> None:
    """Serve the folder once and load one strategy file on every page, once."""
    if "frontend" not in hass.config.components or getattr(hass, "http", None) is None:
        return  # no user interface (tests, or a headless install)
    served: dict = hass.data.setdefault(_SERVED, {"static": False, "files": set()})
    if js_file in served["files"]:
        return
    served["files"].add(js_file)
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    if not served["static"]:
        served["static"] = True
        await hass.http.async_register_static_paths(
            [StaticPathConfig(URL_BASE, str(FOLDER), cache_headers=False)])
    integration = await async_get_integration(hass, DOMAIN)
    # The version and a hash of the file in the URL make browsers, and caching proxies in front of Home Assistant
    # (which keep .js files for hours), fetch the new file after an update.
    digest = await hass.async_add_executor_job(_file_hash, FOLDER / js_file)
    add_extra_js_url(hass, f"{URL_BASE}/{js_file}?v={integration.version}-{digest}")


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:10]
    except OSError:
        return "0"
