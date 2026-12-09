"""Constants shared by every kind of Cozify entry.

Unique ids and device identifiers never meet across the kinds of entry:

| Kind | Entity unique id | Device identifier |
|---|---|---|
| han | `{entry id}_{key}` | the HAN's uuid (before it is known: its MAC address, or the entry id) |
| hub | `hub_{device id}`, `hub_{device id}_{key}`, `hub_scene_{scene id}` | `hub_{hub id}`, `hub_{device id}` |
| energy | `{entry id}_{key}` | `energy_{entry id}` |

Appliance learning is on top of the meters (energy/learning.py): a learning's entities belong to its host entry
and are on the meter's device, `{learning key}_{key}` with keys starting `nilm_` or `appliance_`. The learning
key of a Cozify HAN is its entry id (so `{entry id}_nilm_…`, as in Cozify HAN 1.1), of a meter behind a hub
`hub_{device id}` (so `hub_{device id}_nilm_…`, beside the meter's own `hub_{device id}_{key}`), of another
meter's learning entry that entry id.

An entry id is a ULID (upper case letters and digits, no underscore), so `{entry id}_…` of one entry never
equals another entry's, and never starts with `hub_` or `energy_`; a uuid or a MAC address does not either.
The config entries' own unique ids: a HAN's uuid, a hub's hub id, `energy_{source}_{key}` for another meter's
appliance learning (energy/config_flow.py `uid`).
"""

DOMAIN = "cozify_dev"
NAME = "Cozify (dev)"

# What a config entry is: entry.data[KIND]
KIND = "kind"
KIND_HAN = "han"            # one Cozify HAN, read over the local network
KIND_HUB = "hub"            # one Cozify HUB and the devices behind it
KIND_ENERGY = "energy"      # appliance learning of another integration's meter
KINDS = (KIND_HAN, KIND_HUB, KIND_ENERGY)

# Entity names (docs/ENTITY_NAMES_STANDARD.md): the option `entity_names` of every kind, English by default.
ENTITY_NAMES = "entity_names"
NAMES_ENGLISH = "english"
NAMES_LANGUAGE = "language"

# The integrations this one replaces (taken over, see takeover.py)
OLD_HAN_DOMAIN = "cozify_han_dev"
OLD_HUB_DOMAIN = "cozify_hub_dev"
MOVED_FROM = "moved_from"           # the old entry an entry was imported from (kept: the learning take-over reads it)
TAKEOVER = "takeover_from"          # the old entry whose registry entities and files still have to move here
