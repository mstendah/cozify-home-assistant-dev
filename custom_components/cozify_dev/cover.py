"""The cover platform: each kind of entry adds its own (see kinds.py)."""
from __future__ import annotations

from .hub import cover as hub
from .kinds import platform

PARALLEL_UPDATES = 1  # actions change a device or the shared learning state: one at a time

async_setup_entry = platform("cover", hub=hub)
