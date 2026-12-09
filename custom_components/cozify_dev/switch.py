"""The switch platform: each kind of entry adds its own (see kinds.py)."""
from __future__ import annotations

from .han import switch as han
from .hub import switch as hub
from .kinds import platform

PARALLEL_UPDATES = 1  # actions change a device or the shared learning state: one at a time

async_setup_entry = platform("switch", han=han, hub=hub)
