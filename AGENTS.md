# AGENTS.md

How to work on this repository: the Cozify integration for Home Assistant (domain `cozify`), published
through the Home Assistant Marketplace. One integration with three kinds of entry: a **Cozify HAN** (the
meter reader, read over the local network), a **Cozify HUB** (a hub and the devices behind it) and
**appliance learning of another meter** (an integration's power sensors). Appliance learning itself is on top
of the meters: every Cozify HAN and every 3-phase meter behind a Cozify HUB learns by itself. It replaces the separate
Cozify HAN (`cozify_han`) and Cozify HUB (`cozify_hub`) integrations. Read this before changing code or
making a release. Contributors' guidelines are in `.github/CONTRIBUTING.md`.

## Rules

- **Code is always English**: identifiers, comments, docstrings, file names, view paths, option and
  state values. User-facing text lives in `translations/` (en, fi, sv) and `strings.json`; word lists
  that match what users type in their own language are data.
- **This repository is public.** Never commit anything from a real home: serial numbers (`SN-A01-`),
  MAC or IP addresses, Wi-Fi names, people's or place names, appliance lists, dated measurements or
  screenshots of a real installation. Tests use placeholders (`SN-A01-0000`, `192.0.2.x`,
  `example.com`).
- **Commits, pull requests and release notes** describe the change. They do not name tools or
  assistants used to write it, and carry no `Co-Authored-By` or session lines of one.
- Every change comes through a pull request to `main` (squash merge, one approval, checks green).
  Maintainers' branches are `feature/*`; they cannot be force-pushed.

## How it is built

- **One integration, three kinds** (`entry.data["kind"]`: `han`, `hub`, `energy`; `const.py`). Each kind
  is a subpackage (`han/`, `hub/`, `energy/`) with its own setup, platforms, config-flow steps and
  options. The top-level modules only dispatch: `__init__.py` sets up an entry by its kind, every
  platform module (`sensor.py`, `light.py`, …) hands the entry to its kind's module (`kinds.platform`),
  and `config_flow.py` is one flow made of the kinds' mixins. The user step is a menu: *Cozify HAN*,
  *Cozify HUB*, *Appliance learning of another meter*, and *Move from …* when there is something to move.
- **Unique ids never meet across the kinds**: the scheme is in the docstring of `const.py`. A HAN's
  entities are `{entry id}_{key}`, a hub's `hub_{device id}[_{key}]` and `hub_scene_{id}`, appliance
  learning's `{learning key}_{key}` on its host entry; device identifiers are the HAN's uuid, `hub_{id}` and
  `energy_{entry id}` (only another meter's learning has a device of its own).
- **Appliance learning is part of the meters** (`energy/learning.py`). A `Learning` is one meter's
  learning, hosted by the meter's entry and duck-typed as a config entry for the learning code: a Cozify
  HAN (key: its entry id, options: the HAN's), each 3-phase meter behind a hub (key `hub_{device id}`,
  options `options["meters"][device id]`), another meter's learning entry (its entry id). Plugs, relays
  and thermostats are never learned, they are hints. The host forwards its platforms; `kinds.platform`
  keeps each platform's adder (`async_setup_platform`), and `async_start_all` starts the learnings after
  the forward and stops them on unload. On by default (`learning` option, the `nilm_learning` switch).
- **Roles** (`learning.roles`): exactly one main meter in the installation (one Home Assistant is one
  home): the meter chosen as main, else the first Cozify HAN, else the first hub meter. Others are
  `group` (default; its latest per-phase sample is subtracted from the main meter's in the main meter's
  `LiveSource` adjust and in history replay; a group silent over 90 s is left out, not subtracted, and
  listed in `silent_groups`) or `duplicate` (compared, `nilm_compare`).
  Choosing a new main demotes the old one (`async_set_role`); a role change reloads the hosts
  (`async_check_roles`). Every meter learns its own loads.
- **A HAN behind a hub is one device** (`hub/han_link.py`). The hub lists a Cozify HAN it reads
  (`HAN_READER`); when the same HAN is a Cozify HAN entry (matched by the uuid the hub reports, else by
  the serial number in the hub's model, `HAN SN-…`), the hub makes no device for it: its status
  entities join the HAN's device, hidden by the integration, and the measurements are left to the HAN
  entry. Visibility is changed only when the link changes, never over the user's own choice.
- **Moving from `cozify_han` and `cozify_hub`** (`takeover.py`). The flow step `move` imports an old
  entry: data and options copied (`import_entry`: the hub's version 1 data normalised, the learning
  options of a Cozify HAN 1.1 kept for the HAN's own learning), `moved_from` and `takeover_from` set. The new entry's setup
  then moves every registry entity with `async_update_entity_platform`, keeping its entity id (and so
  its history) and mapping the unique id (`han_unique_id`, `hub_unique_id`); devices are made again with
  the user's names, areas and labels, and the old device lets go of its MAC address. While the old
  entry is loaded (or one of its entities is), setup raises `ConfigEntryNotReady` instead of making a
  second entity. Every step can run again. A hub's status entities on an old HAN device follow that
  device whichever entry moves first.
- **Appliance learning of a Cozify HAN 1.1** (`energy/takeover.py`): the HAN entry imported from it
  takes its learning over at setup (`moved_from`): the learning options come with `import_entry`, the
  database moves to the HAN entry's name, and the learning entities move with their entity ids, the
  unique ids becoming `{HAN entry id}_<same suffix>`. While the old entry still learns, setup raises
  `ConfigEntryNotReady`. Learning entries of a HAN or hub meter from the 1.0.0 release candidates
  (kind `energy`, source `han`/`hub`) give their database, entities (entity ids kept) and options to the
  meter's learning (`async_adopt`, at the meter's setup before its learning starts, or at the old entry's,
  whichever is first) and are removed with a non-persistent notice (`learning_moved`; `learning_ended`
  when the meter learns no more).
- **The meter of appliance learning is other entities** (`energy/source.py`). `resolve()` turns an
  entry's data into a `Meter`: L1-L3 power (or one total), export, reactive, total, energy counter and
  price.
  - *Cozify HAN*: found by the HAN entry's unique ids, `{han entry id}_pi_1..3`, `pe_1..3`, `r_1..3`,
    `pi_0`, `ic`, `price_total_main`; samples come straight from the HAN's coordinator.
  - *Cozify HUB*: the device's sensors `hub_{device id}_phase_power_1..3` when present, else
    `active_power` or `power`; `total_power` is its energy counter. The hub shows no export or
    reactive power.
  - *Any meter*: the entities the user picked; units are converted (W, kW; var, kvar; Wh, kWh, MWh).
- **Live samples come from state changes** (`LiveSource`): the changes that arrive within
  `WINDOW_S` (or as soon as every sensor of the reading has reported) become one sample, at most one
  per `MIN_INTERVAL_S`, and a meter that only reports changes is read again every `HEARTBEAT_S`. A
  reading with a power value missing or unavailable is **skipped, never fed as zero**; that would
  look like every appliance switching off.
- **One total power** works too: the library then matches without the phase split (`Library.blind`),
  and recognition is weaker. Say so in the UI, never hide it.
- **Every learning meter has its own database**, `.storage/cozify_appliances_<learning key>.db`. The
  actions take an optional `entry_id` (the learning key); without it the main meter's learning answers.
- **A Cozify HAN** is recognised by the uuid it reports at `/han` on every path (zeroconf, DHCP, a
  manual address; `han/identity.py`), read over server-sent events with polling as the fallback
  (`han/stream.py`, `han/coordinator.py`).
- **A Cozify HUB** is local first (`hub/connection.py`): a hub not found on the network may be used through the
  cloud relay (remote use, a paid feature; 402/403 are a repair issue with a backoff), and a remote entry turns local
  as soon as mDNS or the cloud's LAN candidates find the hub. A local entry never turns remote by itself. The cloud
  token and hub key (28 days) are renewed while loaded, for every entry of the account; adding another hub offers
  the accounts already signed in.
- **A Cozify HUB** signs in through the Cozify cloud (e-mail and one-time code), finds the hub on the
  local network (mDNS, DHCP or the cloud's LAN candidates, each identified by the hub's own `/hub`) and then
  asks it only for what changed (`hub/poll`, every 2 s locally and 5 s through the relay; `hub/api.py`,
  `hub/coordinator.py`).
- **Three dashboards**, all served by the integration (`web.py`): `custom:cozify-han` (the meter,
  `frontend/cozify-han-strategy.js`, websocket `cozify/han_dashboard`), `custom:cozify-hub` (a hub,
  `frontend/cozify-hub-strategy.js`, websocket `cozify/hub_dashboard`, `hub/dashboard.py`) and
  `custom:cozify-energy` (appliance learning, `frontend/cozify-energy-strategy.js`, websocket
  `cozify/energy_dashboard`). They follow `docs/UI_STANDARD.md`.
- Entity ids come from the English names in every language.

## Development flow

- **This repository is the source.** Contributors fork it, work on a branch of their fork and open a
  pull request against `main`. A copy developed elsewhere is never exported over this repository:
  that would overwrite fixes made here.
- **`main` is where development happens, and every release is made from it**, release candidates
  included, whenever the maintainers decide. There are no release or hotfix branches: a fix, also one
  to a released version, goes to `main` through a pull request and the next release carries it.
  Maintainers' own branches in this repository are `feature/*`. This is enforced: the ruleset
  "Protect branches" lets only `feature/*` and `dependabot/*` be created, `Sanity` fails a pull request
  that does not target `main`, the "Release" workflow refuses a tag that is not on `main`, and releases
  are immutable.
- **Contributors do not change the version** in `manifest.json`; the release sets it. A development
  copy must never carry a version above the next release.
- **Versions:** semantic versioning, `X.Y.Z` (Z fixes, Y features, X needs action from users),
  release candidates `X.Y.Z-rcN`, tags without `v`. The first version is 1.0.0.

## Quality scale

The target is the [Home Assistant integration quality scale](https://contributors.home-assistant.io/core/quality-scale/),
one tier at a time: **Bronze and Silver reached, Gold next**. Custom integrations get no tier and the
Marketplace shows none; the scale is our own bar. Every rule and its state is in
`custom_components/cozify/quality_scale.yaml` (`done`, `todo`, or `exempt` with a reason).
hassfest does not read the file for custom integrations, so `tests/test_quality_scale.py` checks that
every rule is listed and that Bronze and Silver have no `todo`. A change that breaks a `done` rule is a
bug; a change that completes a rule updates the file in the same pull request.

What keeps Silver:

- A rule is `done` only when every kind meets it; the comment says how each does.
- `parallel-updates`: every top-level platform module sets `PARALLEL_UPDATES` (`0` for sensor,
  binary_sensor and event, which only report; `1` for the platforms that act). A new platform sets it too; the
  quality-scale test checks the list against the kinds' `PLATFORMS`.
- `log-when-unavailable`: the HAN's and the hub's coordinators log the outage and the recovery once
  each; `LiveSource` logs once when the meter's power goes missing and once when it is back. Never log a
  failed poll or a skipped sample above debug, and never log before raising.
- `action-exceptions`: actions raise `ServiceValidationError` for wrong input and `HomeAssistantError`
  when they cannot run, with translation keys.
- `config-entry-unloading`: the platforms unload first; the live readings and the learning stop after.
- `docs-installation-parameters` and `docs-configuration-parameters`: README lists every setup field and
  every option under the labels of `translations/en.json`; a test fails when a label is missing.
- `test-coverage`: above 95 % in every module, not only in total (`pytest
  --cov=custom_components.cozify --cov-report=term-missing`, on both test packages). A change
  brings its tests.

**Then Gold**, kind by kind (the comments in `quality_scale.yaml` say which kind lags): for a Cozify HUB
`reconfiguration-flow`, `stale-devices` and its README part `docs-supported-devices`; for
appliance learning `entity-category` and `entity-device-class`; for a Cozify HAN and a Cozify HUB
`entity-translations` and `repair-issues`; for all of them `exception-translations`, `icon-translations`,
`entity-disabled-by-default` and README `docs-known-limitations`. Platinum adds `strict-typing`.

## Supported Home Assistant versions

The two latest monthly Home Assistant releases are **supported**: their checks block the merge, and a
break there is fixed. The four releases before them **work**: they are tested, and one that breaks
raises the minimum instead of being fixed. `hacs.json` `homeassistant` is the oldest of the six.

`.github/workflows/tests.yml` runs the full tests on all six releases: up to 2026.10 on
`pytest-homeassistant-custom-component` (it ended at 2026.10.4), from 2026.11 on Home Assistant's own
`pytest-homeassistant`. Never install both in one environment; `tests/common.py` imports the helpers
from whichever is present. `.github/workflows/ha-release-watch.yml` opens an issue when a new Home
Assistant release moves the window or the test package catches up. Moving the window means: the matrix
in `tests.yml`, `hacs.json`, the pin in `requirements_test.txt`, the supported versions in `README.md`,
the required checks on `main` (below), and a release.

## Checks

- `validate.yml`: `hacs/action` and `hassfest`.
- `tests.yml`: pytest per Home Assistant release and **Dashboard templates**
  (`node tests/js/run-han-templates.mjs`, `run-hub-templates.mjs` and `run-energy-templates.mjs`): they generate
  the dashboards in every language and run every button-card `[[[ … ]]]` template. A template that throws renders nothing, and no Python test sees it.

**Required on `main`** (ruleset "Protect default branch"): `Hassfest`, `HACS`, `Dashboard templates`,
`Sanity` and the checks of the two supported Home Assistant releases (now `pytest (HA 2026.11)` and
`pytest (HA 2026.12)`). When the window moves, change
these names in the ruleset once the new checks have passed on that pull request and before merging it.

## Marketplace requirements

- `hacs.json` in the root, `name` and `homeassistant` (the minimum version) set.
- **The Marketplace installs a ZIP attached to the release** (`hacs.json`: `zip_release`, `filename`
  `cozify.zip`), not the repository's files, so a release without the ZIP cannot be installed.
  Releases are published by the workflow "Release" when their tag is pushed: it builds the ZIP from
  `custom_components/cozify/`, checks that the manifest version is the tag, attaches it to the
  draft and publishes it.
- `manifest.json`: `domain`, `documentation`, `issue_tracker`, `codeowners`, `name`, `version`.
  `version` must equal the release tag. Versions sort in AwesomeVersion order:
  `1.0.0-rc1 < 1.0.0`.
- Brand images in `custom_components/cozify/brand/`.
- **Users get the latest published GitHub release.** A tag alone is not shown. The release body is
  what Home Assistant shows as the update notes.

## Making a release

1. **Releases are made from `main` only.** Set the version in `manifest.json` through a pull request
   to `main` and merge it.
2. **Release candidate:** version `X.Y.Z-rcN`. Create a GitHub **pre-release** as a **draft** with the
   release notes as its body, then push the tag `X.Y.Z-rcN` to that `main` commit. The "Release"
   workflow attaches the ZIP and publishes the draft. Never publish a release by hand. Test on a real
   installation: a Cozify HAN (entities, history, the Energy dashboard, the live stream), a Cozify HUB
   (devices, a HAN behind it shown once), appliance learning on each kind of meter, and moving from
   `cozify_han` and `cozify_hub` (entity ids and history kept), Cozify HAN 1.1 learning included.
3. **Final, only after the release candidate has been tested and a maintainer has said to release:**
   version `X.Y.Z` merged to `main`, then a regular release drafted with its notes and the tag pushed.
4. Version tags cannot be changed or deleted except by organisation admins. Do not reuse a version.

Before tagging, check the diff for private details and non-English code (see Rules).

### Release notes

**The GitHub release is the only changelog.** There is no `CHANGELOG.md` or other notes file. Write the
body in English, in this shape:

```markdown
One or two sentences: what changes for the user.

**Do I need to do anything?** No. Update and restart Home Assistant. (Or exactly what to do.)

<details>
<summary>Technical details</summary>

- One line per technical change.

</details>
```

A final release's notes cover everything since the previous final release.

## Pull request checks

The workflow "Pull request checks" (job `Sanity`, `tools/pr_check.py`, also run by the tests on the
tree) refuses:

- a `CHANGELOG`, `CHANGES`, `HISTORY`, `NEWS` or `RELEASE_NOTES` file;
- build output, local state and secrets (`*.pyc`, `.coverage`, `tests/testing_config/.storage/`,
  virtual environments, `.env`, keys);
- files over 1 MiB;
- translations whose keys differ from `strings.json`;
- commit messages that name a tool or an assistant (`Co-Authored-By` of one, session links);
- a manifest version older than the base branch's;
- a pull request that does not target `main`.

Private details from a real home cannot be detected reliably: check the diff for them yourself.
