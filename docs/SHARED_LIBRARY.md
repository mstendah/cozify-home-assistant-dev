# Sharing learned signatures

The starter library (`nilm/library/seed.json`) gives a new installation a first guess from published figures.
The homes that already use Cozify Energy know much more: what a given sauna heater, heat pump or charger really
looks like on a meter. Users can give that back, **type, brand, model and numbers only**, so that the next home
recognises the appliance from day one. Community contributions arrive as pull requests to a Cozify repository.

Built: reading the shared library into the learning, and the user-initiated export of a contribution. Not built
yet, and listed at the end: the pull request template, the CI check and the tool that combines contributions.
Nothing is sent from Home Assistant, and nothing is requested from the network until the location of the Cozify
repository is set.

## What is shared

Per appliance, only one the user has **named** and that has at least 5 confirmed cycles behind it, and only these
fields (`energy/library_core.py`):

| Field | Example | Notes |
|---|---|---|
| `type` | `sauna_heater` | one of the fixed appliance types (`energy/appliance_types.py`, never `other`), never the user's name for it |
| `brand`, `model` | `Example`, `X1` | optional, only what the user wrote under *Tell about an appliance* or *Household*; text that looks like an address, an e-mail, a link, a serial number or a long number is dropped (the numbers are still shared) |
| `phases` | 3 | the number of phases (1 or 3), never which ones |
| `power_w` | [2300, 2300, 2300] | the learned power per phase, sorted, rounded to 50 W |
| `reactive_ratio` | 0.02 | reactive / active power, rounded to 0.01; left out when the meter has none |
| `duration_min` | [5, 60] | shortest and longest run seen, rounded to 5 minutes |
| `n` | 14 | how many confirmed cycles the numbers come from (at least 5) |
| `meter` | `phases` | `phases` or `total`: whether the numbers could see the phase split |

**Never shared:** the names the user gave, rooms and areas, entity and device ids, any timestamp, time of day or
weekday, raw or minute readings, the house's total consumption, the list of the home's other appliances, prices,
the location or country, and anything about when the home is empty. A type the household said it does not have
(under *Household*) is left out too.

```json
{
  "schema": 1,
  "signatures": [
    {"type": "sauna_heater", "brand": "Example", "model": "X1", "phases": 3, "power_w": [2300, 2300, 2300],
     "reactive_ratio": 0.02, "duration_min": [5, 60], "n": 14, "meter": "phases"}
  ]
}
```

A file is taken as it is or not at all: one entry outside this shape, an unknown key or a schema the code does not
know makes the whole file refused, in the export and when a library is read (`library_core.validate`).

## Contribute (the user decides, nothing is sent)

The action `cozify.export_signatures` builds the file from the local database. It answers with a preview (one
line per appliance), the counts of what was left out and why, and a link to the file under a random name
(`cozify-signatures-<random>.json`), the same signed 30-minute link as the problem report. There is no network
write and no token anywhere in this path. The user reads the file and attaches it to a pull request that adds
it to the Cozify repository as `contrib/signatures/<name>.json`.

**Be honest about what a pull request reveals.** A pull request is public, tied to the contributor's GitHub
account, and stays visible after it is closed. Whoever contributes tells the world that they own the
appliances in the file. The aggregation protects the shipped library, not the pull request. Users who do not
want that can send the file to support@cozify.fi instead, and a maintainer adds it without their name.

## Reading the library

`nilm/library/community.json` holds the combined profiles, in the same shape as a contribution.

- **Shipped:** the file that comes with a release is always read. It is empty until the first profiles are
  published.
- **Pulled:** a newer copy of the same file is read from the Cozify repository on GitHub about once a day, but only
  when the user switches on *Use the shared appliance library (optional)* under *Configure → Devices that help*
  (off by default), and only once the location of the repository is set in `library_core.LIBRARY_REPO`. That
  constant is empty in the code, so nothing is requested today. The request sends nothing about the home. A copy
  that is too big, not JSON or not valid is ignored and the earlier copy stays; being offline is quiet. Home
  Assistant keeps the copy and its state (`.storage/cozify_library`) and the problem report says whether the
  library is on, how many entries are in use and how the last read went.
- **Merged, never overriding:** entries become signatures with the source `community`, with a lower confidence,
  a wide tolerance and the phase split compared without the phase names. They come after the starter library, the
  model catalogue and the user's own appliances: when any of those fits at 0.55 or better, no shared entry is
  offered at all, and a guess the user has marked wrong stays wrong. Events named from a shared entry are marked
  `auto:community`.
- The model catalogue (`models.json`) keeps its rule: manufacturer figures with a source, never measurements.

## Review and versioning

- Contributions are **not** merged into the shipped library one by one. A maintainer combines them per type (and
  per model when given) into `nilm/library/community.json` with medians, and only for a profile backed by at
  least three independent contributions.
- A maintainer reviews every combined profile against the starter library and the manufacturer's data where there
  is any; a profile that disagrees with the manual is left out until it is understood.
- Every file has `schema`; a change in what is shared raises it, and the export and the reader accept only the
  schemas they know. `community.json` ships with the integration's releases, and the release notes say what
  changed in it.
- A contributor can ask for their contribution to be removed; the combined profiles are then rebuilt without it
  in the next release. Git history keeps the old pull request.
- The file is not signed. The protection is the strict shape above, HTTPS from GitHub, and review of every change
  to `community.json` in the repository.

## Open decisions

- The Cozify repository location (`library_core.LIBRARY_REPO`) and whether a signing key is wanted on top of the
  review (none is built).
- The pull request template, the CI check of `contrib/signatures/*.json` (it can import `library_core`) and the
  tool that combines contributions: not built.
- Whether the combined file needs a field that says how many homes stand behind a profile, and whether the file
  should carry the exporting integration version and the coarse shape (`steps`, `elements`, `pulses`) that an
  earlier draft listed; neither is in the format today.
- Whether three contributions are enough when a model is rare, and whether `brand` and `model` should be limited
  to rows already in `models.json`, which would remove free text from the file altogether.
- How a home with one total power contributes without spoiling profiles that need the phase split (`meter: total`
  profiles are kept apart by the field).
