"""The event platform: each kind of entry adds its own (see kinds.py)."""
from __future__ import annotations

from .hub import event as hub
from .kinds import platform

PARALLEL_UPDATES = 0

async_setup_entry = platform("event", hub=hub)
