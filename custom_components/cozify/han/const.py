"""Constants of the Cozify HAN entries (kind "han")."""

from ..const import DOMAIN, ENTITY_NAMES, KIND, KIND_ENERGY, KIND_HAN, NAMES_ENGLISH, NAMES_LANGUAGE  # noqa: F401

# Live stream (GET /sse) with polling as fallback. On by default since 1.9.0:
# firmware without /sse is detected and polled as before.
DEFAULT_PREFER_SSE = True

# Seconds between reads of the meter when the option is not set
DEFAULT_INTERVAL = 5
