"""The binary_sensor platform: each kind of entry adds its own (see kinds.py)."""
from __future__ import annotations

from .han import binary_sensor as han
from .hub import binary_sensor as hub
from .kinds import platform

PARALLEL_UPDATES = 0  # read from a coordinator or the learning: no limit needed

async_setup_entry = platform("binary_sensor", han=han, hub=hub)
