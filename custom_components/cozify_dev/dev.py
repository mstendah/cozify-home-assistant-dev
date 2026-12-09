"""The dev flavour of the Cozify integration (domain cozify_dev), written by tools/make_dev.py.

The dev flavour runs on the same Home Assistant as the production integrations (cozify_han, cozify_hub) and
the owner's dev integrations (cozify_han_dev, cozify_hub_dev). Its own new entities and devices must never
take the entity ids those already have, so:

- the devices it names carry `NAME_SUFFIX` ("Air quality (dev)"), so the entity ids Home Assistant makes from
  the device's name end in `_dev_…` (`sensor.hall_air_quality_dev_battery`);
- the entity ids the integration chooses itself (a Cozify HAN's, `sensor.cozify_han_…`, and appliance
  learning's, `sensor.cozify_energy_…`) start with `ID_PREFIX` instead (`sensor.cozify_dev_han_…`).

An entity that is already in the registry keeps its entity id: what "Move from" brings keeps the ids it had.
The test suite of the base integration, run on the dev flavour (tools/make_dev.py --suite), sets both to ""
so that its expectations about names and entity ids hold unchanged.
"""
from __future__ import annotations

NAME_SUFFIX = " (dev)"
ID_PREFIX = "cozify_dev_"


def name(text: str | None) -> str | None:
    """A device name of the dev flavour."""
    if not text or not NAME_SUFFIX or text.endswith(NAME_SUFFIX):
        return text
    return f"{text}{NAME_SUFFIX}"


def entity_id(value: str) -> str:
    """An entity id the integration chooses: `sensor.cozify_han_x` -> `sensor.cozify_dev_han_x`."""
    if not ID_PREFIX or "." not in value:
        return value
    domain, object_id = value.split(".", 1)
    if object_id.startswith(ID_PREFIX):
        return value
    if object_id.startswith("cozify_"):
        object_id = object_id[len("cozify_"):]
    return f"{domain}.{ID_PREFIX}{object_id}"
