<!-- ha-marketplace:exclude-start -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/cozify/brand/dark_logo@2x.png">
    <img src="custom_components/cozify/brand/logo@2x.png" alt="Cozify" width="280">
  </picture>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=cozify&repository=cozify-home-assistant&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="Open your Home Assistant instance and open this repository in the Marketplace."></a>
</p>

<p align="center">
  <a href="https://github.com/cozify/cozify-home-assistant/releases/latest"><img src="https://img.shields.io/github/v/release/cozify/cozify-home-assistant?label=release" alt="Latest release"></a>
  <a href="https://github.com/cozify/cozify-home-assistant/releases"><img src="https://img.shields.io/github/v/release/cozify/cozify-home-assistant?include_prereleases&label=pre-release" alt="Latest pre-release"></a>
  <a href="https://github.com/cozify/cozify-home-assistant/releases"><img src="https://img.shields.io/github/downloads/cozify/cozify-home-assistant/total?label=downloads" alt="Downloads, all releases"></a>
  <a href="https://github.com/cozify/cozify-home-assistant/releases/latest"><img src="https://img.shields.io/github/downloads/cozify/cozify-home-assistant/latest/total?label=downloads%40latest" alt="Downloads, latest release"></a>
  <a href="https://github.com/cozify/cozify-home-assistant/actions/workflows/validate.yml"><img src="https://github.com/cozify/cozify-home-assistant/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/cozify/cozify-home-assistant/actions/workflows/tests.yml"><img src="https://github.com/cozify/cozify-home-assistant/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/cozify/cozify-home-assistant/blob/main/LICENSE"><img src="https://img.shields.io/github/license/cozify/cozify-home-assistant" alt="License"></a>
</p>
<!-- ha-marketplace:exclude-end -->

# Cozify for Home Assistant

Custom integration for Home Assistant for Cozify's products, in one integration: the **Cozify HAN** meter reader,
the **Cozify HUB** and its devices, and **appliance learning** on top of the meters. The Cozify HAN's full local API is
documented at <https://cozify.github.io/han-firmware/han-1.0.html>.

The Cozify HAN is available at <https://www.cozify.fi/products/cozify-han>, the Cozify HUB at <https://www.cozify.fi/products/cozify-ion>.

If you find this integration useful, we would be grateful if you could add a star ⭐ at <https://github.com/cozify/cozify-home-assistant>.

> **Support.** Cozify supports this integration on a best-effort basis. It is a contribution to the ecosystem by Cozify and open to the community for further development. Problems can be reported as an issue on GitHub; pull requests are welcome. What changed in each version is in the [releases](https://github.com/cozify/cozify-home-assistant/releases).

**Languages.** English is the default. With Home Assistant set to Swedish or Finnish, the setup and option pages, the repair notices, the entity names and the dashboards are in that language (a dashboard follows the language of the user who looks at it). Entity ids are the same in every language. A Cozify HUB's devices and entities take the names they have in the Cozify app.

## What it does

### Cozify HAN

Real-time energy data from the Cozify HAN, the HAN/P1 meter reader, straight from your local network with no Cozify
account: total and per-phase power, voltage, current and reactive power, imported and exported energy for the Energy
dashboard, and the electricity price the HAN uses. Readings arrive as a live stream the moment the HAN sends them, and
Home Assistant finds the HAN by itself and follows it when its address changes.

On top of the readings it works out the price you really pay (spot margin, transfer tariff, tax and monthly fees), the
cost of today and this month, and when electricity is cheap. A ready-made dashboard shows it all in a few clicks.
**[More about Cozify HAN →](docs/HAN.md)**

### Cozify HUB

The lights, plugs, relays, thermostats, blinds, ventilation, valves, sensors and scenes of a Cozify HUB (ION, ZEN or
DIN), controlled over the hub's local API. You sign in once with your Cozify account; after that Home Assistant talks
to the hub directly on your network, where Home Assistant finds the hub by itself. Local comes first: a hub that is
not found on the network can be used through the Cozify cloud instead (remote use, a paid feature of the hub), and
switches to the local connection by itself as soon as it is found. Meters behind the hub show their power, energy and per-phase readings.

A Cozify HAN that the hub also reads is one device: when it is set up as a Cozify HAN too, the hub leaves the readings
to it. A ready-made dashboard shows the rooms, scenes, sensors and rules of the hub.

Setting it up asks for the **E-mail address** of your Cozify account and the sign-in code mailed to it, then the
**HUB** to use (and, only when the hub is not found on the network, **The HUB's IP address (e.g. 192.0.2.75)**). The
options (**Configure**) are **Hub address (IP address or host name)**, **Read-only (never write to the hub)**,
**Entity names** (English or the language of Home Assistant) and **Reverse curtain and blind positions** (shown when
the hub has curtains). **Report a problem** asks **What is it about?**, **When did it happen?** and **What happened?**.
**[More about Cozify HUB →](docs/HUB.md)**

### Appliance learning

Learns which appliances use the electricity (the sauna, the washing machine, the car charging) from the meters'
readings. It is not a device of its own: every Cozify HAN and every three-phase meter behind a Cozify HUB learns by
itself, on its own device, and can be turned off with its *Appliance learning* switch. Any other meter whose power
sensors are in Home Assistant can learn too, when you add it. One meter is the main meter (the first HAN); other
meters are group circuits subtracted from it, or the whole connection again. Each appliance you name gets its own
entity, and today's consumption is split per appliance, with cost.

Plugs, chargers, switches and temperatures around the house help it name what it sees, and it can learn from the
history Home Assistant has already recorded. Everything happens locally, inside Home Assistant, with one optional
exception that is off by default: if you pick an AI Task of your own under *Configure → Devices that help*, the words
you write about an appliance (its name, brand and model, and your description) are sent to it, once, when you save
the description. No readings, room names or addresses are sent. With a cloud AI service those words leave your home.
The other optional exception is also off by default: **Use the shared appliance library (optional)** reads a file of
appliance signatures from the Cozify repository on GitHub, about once a day, once Cozify has published one. Nothing
about your home is sent, the file is only downloaded. Contributing is your own decision: the action
`cozify.export_signatures` makes a file of appliance types, brands, models and rounded numbers (never your names, rooms or
addresses) that you can read and attach to a pull request; nothing is sent from Home Assistant.
**[More about appliance learning →](docs/APPLIANCE_LEARNING.md)**

## Requirements

- Home Assistant 2026.7 or later; the two latest releases are supported.
- For a Cozify HAN: the HAN on the same network as Home Assistant. No Cozify account is needed: the integration talks to the HAN directly.
- For a Cozify HUB: the hub (ION, ZEN or DIN) on the same network as Home Assistant, and a Cozify account. The Cozify cloud is needed for signing in; after that the hub is used locally. A hub on another network can be used remotely through the Cozify cloud if remote use (a paid feature) is on for the hub.
- For appliance learning: a meter in Home Assistant (a Cozify HAN, a three-phase meter behind a Cozify HUB, or any integration that shows the meter's power as sensors in W or kW), and the recorder (on by default) for learning from history and for the past days' consumption.

## Installation

### Step 1: Install from the Marketplace

Cozify is in the Home Assistant Marketplace (Home Assistant 2026.11 or later). On older versions, install it from HACS.

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=cozify&repository=cozify-home-assistant&category=integration)

1. Go to **Settings → Marketplace** and search for **Cozify**.
2. Open the result and select **Install**, check the version and select **Install** again.
<!-- ha-marketplace:exclude-end -->
3. Restart Home Assistant if Settings → Repairs asks for it.

To try a release candidate before it is released, enable the **Pre-release** switch of the repository under **Settings → Devices & services → Marketplace** (the entity is disabled by default).

### Step 2: Add the integration

Go to **Settings → Devices & services**. A Cozify HAN or a Cozify HUB on your network shows up under *Discovered*: click **Add** on it and confirm (a hub then asks for your Cozify account's sign-in). Otherwise select **Add integration**, search for **Cozify** and choose what to add:

- **Cozify HAN**: a HAN, by its IP address.
- **Cozify HUB**: a hub, through your Cozify account.
- **Appliance learning of another meter**: learning from another integration's meter, by its power sensors. A Cozify HAN and the meters behind a Cozify HUB need nothing: they learn by themselves.
- **Move from the Cozify HAN or Cozify HUB integration**: shown when entries of those integrations are there (see [Moving from Cozify HAN / Cozify HUB](#moving-from-cozify-han--cozify-hub)).

Add as many as you have: each HAN, each hub and each other meter's learning is an entry of its own.

What each one asks is on its page: [Cozify HAN](docs/HAN.md#setting-it-up), [Cozify HUB](docs/HUB.md#setting-it-up) and [appliance learning](docs/APPLIANCE_LEARNING.md#setting-it-up).

## Moving from Cozify HAN / Cozify HUB

The Cozify HAN (`cozify_han`) and Cozify HUB (`cozify_hub`) integrations are now this one. An entry of either moves here with its settings, devices and entities. The **entity ids stay**, so their history, the Energy dashboard, other dashboards and automations that use entity ids keep working.

1. Install **Cozify** (above) and restart Home Assistant.
2. **Disable** the old entry: Settings → Devices & services → Cozify HAN (or Cozify HUB) → ⋮ → **Disable**. Do not delete it yet: its entities would go with it.
3. **Add integration → Cozify → Move from the Cozify HAN or Cozify HUB integration**, and pick the **Entry**. Do the same for each entry you have.
4. When everything has moved, delete the old, now empty entries and remove the old integrations from the Marketplace.

If the old entry is still in use, the move says so and waits; it finishes by itself once the entry is disabled. A HAN that a hub also reads becomes one device, whichever entry moves first.

A Cozify HAN whose integration (1.1) learned appliances: the moved HAN learns by itself, and the learned appliances, their settings, database and entities (for example `binary_sensor.cozify_han_sauna`) come along to the HAN, with the same entity ids. Learning is on after the move, also where it was off before; its switch turns it off.

What changes, and needs a look in your automations and dashboards:

- **Actions** are `cozify.*` (`cozify.label_cycle`, `cozify.learn_from_history`, …) instead of `cozify_han.*`.
- **Events** are `cozify_appliance_detected` and `cozify_unknown_appliance` instead of `cozify_han_…`.
- **Devices are new**: the user's names, areas and labels come along, but an automation that picked a *device* (a device trigger, condition or action) must pick it again. Automations that use entities are not affected.
- The dashboards stay `custom:cozify-han` and `custom:cozify-energy`.

## Removing

Settings → Devices & services → **Cozify** → ⋮ on each entry → **Delete**. Then remove the integration from the Marketplace
(Settings → Marketplace → Cozify → ⋮ → **Remove**) and restart Home Assistant. Nothing is changed on
the devices or in your Cozify account. Appliance learning keeps its database in Home Assistant's configuration folder
(`.storage/cozify_appliances_*.db`, one per meter); delete those files too if you do not want to keep what it learned.

## Options and dashboards

**Settings → Devices & services → Cozify → Configure** on an entry opens its options; on a Cozify HUB they are its
settings and the appliance learning of its meters. The ready-made dashboards are under **Settings → Dashboards → Add
dashboard**: *Cozify HAN* for the meter, *Cozify HUB* for a hub and *Cozify Energy* for appliance learning, one tab per
learning meter. The options and the dashboards' settings are on the [Cozify HAN](docs/HAN.md#options),
[Cozify HUB](docs/HUB.md#options) and [appliance learning](docs/APPLIANCE_LEARNING.md#options) pages.

## Troubleshooting

Each product's own problems are on its page: [Cozify HAN](docs/HAN.md#troubleshooting), [Cozify HUB](docs/HUB.md#troubleshooting), [appliance learning](docs/APPLIANCE_LEARNING.md#troubleshooting).

- **The move waits:** the old Cozify HAN or Cozify HUB entry is still in use. Disable it; the move finishes by itself.
- **Report a problem:** *Configure → Report a problem* (on a Cozify HAN, a Cozify HUB, or in a meter's appliance learning) prepares a mail to Cozify support with what the integration knows. Read the mail and the report file before you send them; a HUB report carries the hub ID on purpose, so that support can find the hub, and nothing else that names it; appliance names can be left out on the same page.
- Debug logging in `configuration.yaml`:
  ```yaml
  logger:
    default: warning
    logs:
      custom_components.cozify: debug
  ```

## Dev flavour (branch `dev-build` of the fork only)

`custom_components/cozify_dev` is the same integration under the domain `cozify_dev` ("Cozify (dev)"),
generated by `tools/make_dev.py` from `custom_components/cozify`, so that it can be installed on one Home
Assistant beside the production Cozify HAN and Cozify HUB integrations and the dev integrations
`cozify_han_dev` and `cozify_hub_dev`. Its *Move from …* step takes over **the dev integrations'** entries
(`cozify_han_dev`, `cozify_hub_dev`), keeping their entity ids. It has no DHCP or zeroconf discovery, its
dashboards are `custom:cozify-dev-han`, `custom:cozify-dev-hub` and `custom:cozify-dev-energy`, its
devices are named "… (dev)" and the entity ids it chooses start with `cozify_dev_`. It is not released and
not part of any pull request to Cozify: copy the folder `custom_components/cozify_dev` of this branch into
Home Assistant's `custom_components` (or unzip `build/cozify_dev.zip` from `python tools/make_dev.py --zip`).

- `python tools/make_dev.py` writes the folder again after a change to the base; `--check` tells whether
  it is up to date; `tests/dev_flavour` tests it (also part of the normal `pytest` run).
- `python tools/make_dev.py --suite` writes `build/dev-suite`, the base tests rewritten for `cozify_dev`:
  `cd build/dev-suite && python -m pytest -q -p no:cacheprovider tests` and
  `node tests/js/run-han-templates.mjs` (also `run-hub-…` and `run-energy-…`).

## Development, versions and releases

**Contributing.** This repository is the source. Fork `cozify/cozify-home-assistant`, make your change on
a branch of your fork and open a pull request against `main`. Keep the pull request to one topic,
include tests, and leave the version number alone: it is set when a release is made. Code is always
English; text that users see goes in the translation files (`translations/en.json`, `fi.json`,
`sv.json` and `strings.json`). Never include anything from your own home (serial numbers, hub ids,
addresses, Wi-Fi names, names of people, places, devices or appliances, screenshots). Pull requests are
merged after review and green checks. More in [CONTRIBUTING](.github/CONTRIBUTING.md) and [AGENTS.md](AGENTS.md).

**Development happens on `main`.** Changes land there through pull requests; `main` is what the next
release is made from.

**Versions** follow semantic versioning: `X.Y.Z`, where Z is a fix, Y adds features, and X means users
must do something when they update. Release candidates are `X.Y.Z-rcN`. Tags have no `v` prefix.

**Releases** are made from `main`, release candidates included. A release candidate is published as a
GitHub pre-release; only users who turn on the Pre-release switch in the Marketplace are offered it.
Fixes found in testing go to `main` and into the next candidate. When a candidate has been tested on a
real Cozify HAN and Cozify HUB and a maintainer has approved the release, `X.Y.Z` is published from `main`
as a regular GitHub release. The Marketplace offers it to everyone within about 10 hours.

**Supported Home Assistant versions:** the two latest releases are supported, and the integration
works back to the version in `hacs.json`.

---
*Note: Cozify Oy develops and tests this integration. Support is given on a best-effort basis.*
