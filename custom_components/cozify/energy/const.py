"""Constants of appliance learning (entries of kind "energy")."""

from ..const import (  # noqa: F401
    DOMAIN, ENTITY_NAMES, KIND, KIND_ENERGY, KIND_HAN, KIND_HUB, NAMES_ENGLISH, NAMES_LANGUAGE, OLD_HAN_DOMAIN,
)

NAME = "Cozify Energy"

# Where the readings come from (the entry's data)
SOURCE = "source"
SOURCE_HAN = KIND_HAN               # a Cozify HAN entry of this integration: read from its coordinator
SOURCE_HUB = KIND_HUB               # a meter behind a Cozify HUB entry of this integration: the same
SOURCE_ENTITIES = "entities"        # any meter: power sensors picked by the user
METER_ENTRY = "meter_entry"         # the Cozify HAN or Cozify HUB entry (of this integration) the meter is in
METER_DEVICE = "meter_device"       # the hub's own id of the meter device behind a Cozify HUB
POWER = "power"                     # L1, L2, L3 import power, or one total
EXPORT = "export"                   # the same for export (optional)
REACTIVE = "reactive"               # the same for reactive power (optional)
TOTAL_POWER = "total_power"         # the total power of the house (optional: the phases are added up)
ENERGY = "energy"                   # the import energy counter (optional)
PRICE = "price"                     # the total electricity price per kWh (optional)
TAKEOVER = "learning_from"         # the old Cozify HAN entry (cozify_han) whose appliance learning this entry takes over

HAN_DOMAIN = OLD_HAN_DOMAIN       # the Cozify HAN integration before it became part of this one

# How often recorded history is resampled when it is replayed through the learning (seconds)
HISTORY_STEP = "history_step"
DEFAULT_HISTORY_STEP = 10
