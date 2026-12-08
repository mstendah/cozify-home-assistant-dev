# Appliance learning

Learns which appliances run in the home from the house meter's readings alone (non-intrusive load monitoring).
**Local only.** The meter is a Cozify HAN, a meter behind a Cozify HUB, or any meter whose power sensors are in
Home Assistant. This page is the appliance learning part of the [Cozify integration](../README.md).

## What you get

- **Appliance recognition:** Detects power steps per phase, groups them into appliance events and names them from a built-in starter library and from the names you give. Each named appliance gets its own on/off entity.
- **Any house meter:** A Cozify HAN, a meter behind a Cozify HUB, or the power sensors of any other meter. The best results come from power per phase (L1, L2, L3); one total power works too, with weaker recognition.
- **Devices around the house help:** Plugs and relays that measure their own power (also those behind a Cozify HUB), switches, heat pumps, chargers and temperatures name the events that happen at the same time.
- **Learn from history:** Finds past events in the readings Home Assistant has already recorded, so you can name them at once.
- **Consumption per appliance:** Today's consumption split between measured devices, named appliances and the always-on power, with cost when the meter has a price.
- **Ready-made dashboard:** Recognised appliances, today's consumption and the events to name, in a few clicks.

The integration reads the house meter whenever its sensors change. The changes of one reading (L1, L2, L3, export and reactive power arrive together) become one sample; a meter that reports only changes is read again every ten seconds. When a value is missing or unavailable, the sample is skipped: a gap is never read as zero power. From the samples it detects power steps per phase, groups them into appliance events and names them from a built-in starter library and from the names you give. Each named appliance gets its own on/off entity. Plugs and chargers that measure their own power, switches, heat pumps and temperatures in Home Assistant are used automatically to name events. *Learn from history* (action `cozify.learn_from_history`) finds events in the readings Home Assistant has already recorded. Everything stays local.

With power per phase an appliance is recognised by its power and by which phases it uses; a three-phase sauna and a one-phase kettle of the same power are told apart. With one total power only the power and the shape over time are left, so more events are asked about.

Learning runs for one meter at a time; with several appliance learning entries, the oldest one learns and the others say so.

| Entity | What it shows |
|---|---|
| `sensor.cozify_energy_appliance_learning_status` | The state of the learning, with the meter's state, cycles found, followed devices and the model in its attributes. |
| `sensor.cozify_energy_unknown_appliance_events` | How many events wait for a name; the list is in the attributes. |
| `sensor.cozify_energy_last_appliance_event` | The latest event. |
| `sensor.cozify_energy_active_appliances` | The appliances running now. |
| `sensor.cozify_energy_consumption_today` | Today's consumption, split per appliance in the attributes. |
| `sensor.cozify_energy_always_on_power` | The power that is always on. |
| `binary_sensor.cozify_energy_<appliance>` | On while that appliance runs. |

The select, text and button entities (*Event to name*, *Appliance name*, *Name event* and others) are used by the dashboard to name events. Entities taken over from a Cozify HAN keep their `cozify_han_…` ids.

### Events

Each event fires `cozify_appliance_detected` (recognised) or `cozify_unknown_appliance` (to be named), with `cycle_id`, `power_w`, `duration_s`, `phases`, `label`, `score` and `alternatives`. For example, a notification when the sauna is on:

```yaml
triggers:
  - trigger: event
    event_type: cozify_appliance_detected
    event_data:
      label: Sauna
actions:
  - action: notify.notify
    data:
      message: "The sauna is on ({{ trigger.event.data.power_w }} W)"
```

### Actions

These work while appliance learning runs; otherwise they say so.

| Action | What it does |
|---|---|
| `cozify.label_cycle` | Names an appliance event: `cycle_id`, `name`, `category`. |
| `cozify.ignore_cycle` | Leaves an event out of the learning: `cycle_id`. |
| `cozify.learn_from_history` | Finds events in the readings Home Assistant has already recorded: `days`, optional `phase_entities` and `entry_id`. |
| `cozify.export_signatures` | Makes a file of what may be shared about your learned appliances (type, brand and model if you wrote them, rounded numbers) for a pull request to the Cozify repository, and a preview. Nothing is sent. See [SHARED_LIBRARY.md](SHARED_LIBRARY.md). |
| `cozify.export_cycles` | Returns the learned events as a response, for checking or for a problem report: optional `days`, `offset`, `limit`. |

## Setting it up

**Appliance learning** first asks where the readings come from:

- **A Cozify HAN**: its sensors are found by themselves.
- **A meter behind a Cozify HUB**: pick the meter.
- **Another meter: pick its power sensors**.
- **Take over the appliance learning of a Cozify HAN entry**: for a HAN whose old Cozify HAN integration (1.1) learned appliances (see [Moving](../README.md#moving-from-cozify-han--cozify-hub)).

Then it asks about your home (optional):

| Field | What it is |
|---|---|
| **Cozify HAN** | The Cozify HAN entry whose readings are used. Its power per phase, export, reactive power, energy counter and total price are found by themselves. |
| **Meter** | The meter behind a Cozify HUB. The power of each phase is used when the hub shows it; otherwise the total power. |
| **Power L1** / **Power L2** / **Power L3** | Another meter's power sensors for the whole house, one per phase. Only one total power? Put it in the L1 field and leave L2 and L3 empty. |
| **Export L1** / **Export L2** / **Export L3** | Optional: the power fed to the grid, per phase (or the total export in the L1 field), when you have solar panels. It is subtracted from the import. |
| **Reactive power L1** / **Reactive power L2** / **Reactive power L3** | Optional: reactive power in var or kvar, as many as power sensors. It helps to tell motors from heaters. |
| **Total power of the house (optional)** | The meter's own total, for the dashboard. Without it the phases are added up. |
| **Energy counter, imported (optional)** | The meter's kWh counter. It gives exact daily totals; without it they are worked out from the power. |
| **Electricity price per kWh (optional)** | A sensor with the total price per kWh (EUR/kWh, c/kWh, SEK/kWh, …) for the cost of each appliance. A Cozify HAN's price is used by itself. |
| **How the home is heated** | District heating, direct electric heating, heat pump, or other (wood, oil, gas). Optional; it keeps the learning from suggesting what the home cannot have. |
| **What the home has** | The big appliances: electric car, sauna, air source heat pump, water heater, floor heating, engine heater, dishwasher, washing machine, tumble dryer. Optional. |
| **Brand and model (optional)** | Asked only for the appliances ticked above (**Car or charger**, **Sauna heater**, **Air conditioner or air source heat pump**, **Water heater**, **Floor heating**, **Engine or cabin heater**, **Dishwasher**, **Washing machine**, **Tumble dryer**), for example "Harvia Kivi PI70". A model the integration knows gets an exact starting point. |

The sensors must be power sensors in W or kW (export and import the same), reactive power in var or kvar, and the energy counter in Wh, kWh or MWh; setup says which field is wrong. Everything except the meter can be left empty and changed later under **Configure** (see [Options](#options)). The meter's sensors and the price can be changed later with **Reconfigure** (⋮ on the entry): **Change the meter's sensors**, or **Electricity price** for a Cozify HAN or HUB meter.
## Options

**Settings → Devices & services → Cozify → Configure** on an appliance learning entry.

**Devices that help**

| Option | Default | What it does |
|---|---|---|
| **Known loads to mask (e.g. EV charger status)** | none | Entities that tell when a known load, such as an EV charger, is running (a charging state); power steps while it runs are left out of the learning. |
| **Devices that give hints (switches, plugs, sensors)** | none | Entities whose changes help to name the events that happen at the same time. |
| **Use devices around the house automatically (switches, plugs, chargers, heat pumps, temperatures)** | on | Power sensors are subtracted from the readings and name events directly; switches, heat pumps and temperatures become hints. The meter's own sensors are never used. |
| **Devices to leave out** | none | Entities the automatic hints must not use, for example a second whole-house meter. |
| **Use the shared appliance library (optional)** | off | Read the library of appliance signatures that other homes have contributed from the Cozify repository on GitHub, about once a day, once Cozify has published one. Nothing about your home is sent; the file is only downloaded. Its entries are used after the built-in library and never replace it. |
| **Your own AI service (optional)** | off | An AI Task of Home Assistant that helps to understand the appliances you describe under *Tell about an appliance*. Only what you write about an appliance (name, brand and model, description) is sent to it, once, when you save the description; the answer (the kind, the time of day and how long it runs) is checked and only fills what the word list did not understand. Nothing else is sent: no readings, no room names, no addresses. With a cloud service the words leave your home. Clear the field to switch it off. |

**House and rooms**

| Option | What it does |
|---|---|
| **Name of this place** | The name of this entry (Home, Cottage). |
| **Rooms measured by this meter** | The Home Assistant areas whose devices this meter measures. Empty: all rooms. Matters with several meters; a room belongs to one meter. |
| **Test device: do not show as a house** | For a meter on a test bench. |

**Household**: **How the home is heated**, **What the home has** and **Brand and model**, the same questions as at setup.

**Tell about an appliance**: **Name**, **Brand and model** and **Description** in your own words. The learning uses what it understands to name the appliance. Writing the same name again changes the description; only the name removes it. With **Your own AI service (optional)** set under *Devices that help*, the words are also sent to that AI Task once when you save (see there); without it nothing leaves Home Assistant.

**Report a problem**: **What is it about?**, **When did it happen?**, **What happened?** and **Include the names of my appliances**. The next page gives a finished mail to Cozify support and a report file; nothing is sent from Home Assistant.

## Dashboard

**Settings → Dashboards → Add dashboard → Cozify Energy** (under *Community dashboards*) shows recognised appliances,
today's consumption and the events to name. Its options are in the dashboard's raw configuration:

```yaml
strategy:
  type: custom:cozify-energy
  advanced: false   # true adds the Learning view: learning from history, the meter, statistics
  luxury: true      # glowing cards when button-card (Marketplace) is installed
```

The dashboard follows the language of Home Assistant (English when it is not offered); it has no language setting of
its own, and one stored by an earlier version is ignored. Its last tab, **Settings**, links to *Change settings*,
*Report a problem* and *Notices and repairs*.

## Troubleshooting

- **Appliance learning says the meter's sensors were not found:** the meter's own entry must be set up and its sensors enabled. For a Cozify HAN, check that the HAN's power per phase sensors exist; for a Cozify HUB meter, that its power sensor is enabled.
- **Nothing is recognised:** the learning status sensor's `meter` attribute shows whether readings arrive. A meter that reports seldom (once a minute) misses short events; one total power recognises less than power per phase.

## The readings

The learning reads the meter's sensors whenever they change. The sensors of one reading (power per
phase, export, reactive power) change together, and the changes that arrive within half a second, or as
soon as all of them have reported, become one sample; at most one sample a second is taken, and a meter
that reports only changes is read again every ten seconds. Export is subtracted from import. **A sample
with a power value missing or unavailable is skipped**, never filled in with zeros: a gap would look like
every appliance switching off at once.

Power per phase (L1, L2, L3) gives the best recognition: an appliance is known by which phases it uses.
With one total power the learning matches on power and duration only (the phase split of the library is
ignored), and more events are asked about.

## Devices around the house

With *Use devices around the house automatically* on (default), appliance learning follows other devices in Home Assistant by itself. Nothing leaves Home Assistant.

- **Power sensors** (smart plugs, relays and EV chargers, also those behind a Cozify HUB; anything with device class `power`): when a cycle starts as a device's own power rises by about the same amount (within 45 s and 20 %), the cycle gets that device's name directly. After about three on/off changes the integration also knows which phases the device uses (learned from minute averages, so slow cloud sensors work). From then on its power is **subtracted** from the meter readings, so the rest of the house stays visible, for example while the cars charge. Cycles that start while such a device changes power are masked with its name.
- **Switches, fans, water heaters and heat pumps** (`hvac_action`): their changes are hints. A hint is counted per kind of cycle (power and phases). It is suggested from the second time it matches, and it names cycles automatically after five matches if it accounts for at least 80 % of them. Hint devices you list yourself are suggested at once, as before. A hint must be possible: a device whose name means a fridge or freezer, a sauna or a charger is counted only for consumption such an appliance can have (the range comes from the starter signatures), so a fridge thermometer that cools during a sauna evening is not a hint for 6 kW on three phases.
- **One load, counted once**: two devices whose power moves in the same minute to the same value, or whose energy counters move together to the same value, measure the same load (indoor units of one multi-split heat pump, a car and its charger). The pair is stored and one appliance is shown.
- **Estimates are corrected**: a device that belongs to a climate device works its power out instead of measuring it. The slope between its changes and the meter's gives the real level (between 0.4 and 2.5 times the reported one, after 12 observations), used for its power, energy and what is subtracted.
- **Temperatures**: a rise of 2 °C or a fall of 1 °C within 15 minutes becomes a "heating" or "cooling" hint dated to when the trend began, for example a sauna warming up or a fridge cooling. It is matched to the cycles that started around then. A temperature hint is named after the sensor's area (a sensor in the area "Bastun" suggests "Bastun").
- **Left out automatically**: estimates and sums (powercalc, template, integration, utility meter, statistics and similar), the house meter's own sensors and devices, and other integrations' copies of a Cozify HAN.
- **Areas NOT on this meter**: list other buildings in the same Home Assistant (another house, a summer cottage) so their devices are ignored. **Devices to leave out**: for example a second whole-house meter, which would otherwise hide everything.
- EV chargers that drop off the network for a moment (`unavailable`) keep their current state, so charging stays masked.

## Named appliances as entities

Every appliance you name gets its own entity, `binary_sensor.cozify_energy_<name>` (for example `binary_sensor.cozify_energy_bastun`). Appliances taken over from Cozify HAN keep their `binary_sensor.cozify_han_<name>` ids. It is **on** while the appliance runs, and stays on for 5 minutes after its last detected cycle, so loads that pulse (a sauna or a heater switching every minute) do not flicker. Attributes: `category`, `last_power_w`, `last_start`, `last_end` and `energy_today_kwh` (a rough estimate from the detected cycles). New names get their entity right away, without a restart. Use them in dashboards and automations like any other sensor.

## Learn from history

You do not have to wait for new events. `cozify.learn_from_history` looks through the meter readings Home Assistant has already recorded and finds past appliance events:

```yaml
action: cozify.learn_from_history
data:
  days: 7
```

- Home Assistant keeps detailed history for about 10 days by default (`purge_keep_days` in the recorder), so that is how far back it can look. Long-term statistics (5-minute and hourly averages) are too coarse to see appliances switching.
- The readings are replayed through the same detection as live data, one day at a time, in the background. It sends **no** events or notifications for old cycles.
- EV charging is masked using the history of the masked entities, and hint devices are matched using their history, so a past event can get a suggestion such as "switch.garage_heater".
- Events that are already stored (from live detection or an earlier run) are not added twice, so it is safe to run it again.
- The service returns a summary (cycles found, unknown, with suggestion, recognised, masked, already known).
- Optional `phase_entities`: three power sensors (L1, L2, L3), or one total, to read instead of the meter's, for example another integration's if it has longer history.
- History is replayed at the pace it was recorded (10 s steps by default; a take-over from Cozify HAN keeps its update interval).
- Gaps where the meter was unavailable are skipped. A cycle that spans a gap can be missed.

## How it works

1. Per phase, settled steps in active power are detected (default threshold 80 W). Steps on different phases within 4 s are one event.
2. An on-step is paired with the off-step that undoes it. A three-phase load that starts one phase at a time is recognised as one cycle.
3. The cycle (power per phase, reactive power if the meter has it, duration) is compared with the signature library. Personal signatures (learned from your labels) beat the generic seed.
4. A confident match is labelled automatically, otherwise the event goes to the unknown list.
5. Everything is stored in a local SQLite file in the Home Assistant `.storage` folder. Nothing leaves the machine, except the words of a description when you have picked an AI Task of your own (see *Your own AI service*).

The seed library (`nilm/library/seed.json`) is **generic starting points, not measured data**.

## Trained model (optional)

The rules above work from day one. When enough confirmed examples exist, a small model can be trained on a computer and copied to Home Assistant:

0. Without copying the database: the action `cozify.export_cycles` returns every stored event (with how it got its name), the household answers and the measured devices; `tools/fetch_cycles.py` writes them to a dated CSV over the REST API (`HA_URL` and `HA_TOKEN` from the environment). `tools/export_cycles.py --all <db>` writes the same columns from a copied database.
1. Copy `.storage/cozify_appliances_<entry id>.db` from Home Assistant (Samba or SSH add-on); each entry has its own file.
2. `python3 tools/export_cycles.py appliances.db > cycles.csv` (only events **you** named are exported, never the automatic guesses; no entity names).
3. `pip install scikit-learn numpy`, then `python3 tools/train.py cycles.csv -o appliance_model.json` (prints a cross-validation report).
4. Copy the file to the Home Assistant config folder as `cozify_appliance_model.json` (a `cozify_han_appliance_model.json` from the old Cozify HAN integration is read too) and reload the integration.

The model is a small random forest saved as JSON and evaluated in plain Python on the Home Assistant machine, so it needs no extra libraries and no cloud. It only overrides the rules when it is at least 60 % sure and never over a confident personal signature. A bad or missing file is ignored. The model can only name appliances that exist in the library (seed or personal signatures).

## Limits (be honest about them)

- Loads below roughly 80 W are not separable. Overlapping loads can be mistaken for one.
- A three-phase load whose phases switch off several seconds apart can be reported as separate single-phase cycles.
- Heaters that cycle under thermostat control look like many short events.
- With one total power, appliances of the same power on different phases cannot be told apart.
- A meter that reports seldom (once a minute or less) misses short events.

## Shared library

Signatures other homes have contributed can be read into the learning, after the built-in library and never
replacing it: [SHARED_LIBRARY.md](SHARED_LIBRARY.md). The switch **Use the shared appliance library (optional)** is
off by default, and nothing is requested from the network until Cozify has published a library. You can also contribute your own with the action `cozify.export_signatures`, which only makes a file for you to read and attach to a pull request.

## Naming events from a dashboard

Pick the event in *Event To Name*, check or write the name in *Appliance Name*, choose a *Category* and press *Name Event* (or *Ignore Event*). The ready-made dashboard shows these on the *Appliances* tab. Give the same name to the same appliance even if the power differs.

Optionally say what kind of appliance it is: *Event Type* (washing machine, tumble dryer, dishwasher, oven, hob, microwave oven, refrigerator, freezer, coffee machine, kettle, toaster, sauna heater, EV charger, air heat pump, water heater, floor heating, electric heater, TV, computer, vacuum cleaner or other), or type your own in *Event Other Type*, and its make and model in *Event Make* and *Event Model*. A type, when given, decides the group (the icon) of the appliance; *Appliance Category* keeps its eight groups and is used when no type is given. The same fields are on the appliance you pick under *Appliance To Change* (*Appliance Type*, *Appliance Make*, *Appliance Model*, *Appliance Other Type*), where an appliance seen in its own temperature (a fridge or freezer) can also be renamed. Make, model and type stay in this installation and are kept with the descriptions under *Configure → Tell about an appliance*; nothing is sent anywhere.


## Knowledge is data, not code

What the learning knows about appliances in general lives in two data files that ship with the
integration. Adding knowledge means adding a row there; the code only has general rules that read them.
Your own appliances (the names you give) stay in your own database and are never part of these files.

**`nilm/library/seed.json`: kinds of appliances.** One row per kind (kettle, sauna heater, dishwasher
heating step ...) with its power, phases and duration range from published sources, and:

| Field | Meaning |
|---|---|
| `kind` | Which household appliance it is (`sauna`, `ev`, `dishwasher` ...). A kind the household says it does not have is never guessed. |
| `elements` | `true`: equal heating elements, one per phase, that a thermostat may switch one at a time. While the appliance is running, a pulse of one element's power on one or two phases is the same appliance. |
| `hours` | Added to the score by the time of day the event started, e.g. `{"night": 0.12}` (night is 22-06). A dishwasher on a timer runs at night; an oven does not. |

**`nilm/library/models.json`: known models.** One row per brand and model, with the facts from the
manufacturer's documentation (`power_w`, `phases`, `element_w`, `elements`), where they come from
(`src`). When a user writes that
model under *Configure → Household → Brand and model*, the model gets its own narrow starting signature
(8 % tolerance instead of the kind's 35 %).

**`nilm/library/words.json`: how a free description is understood.** Words for kinds of appliances, the time of day and durations in Swedish, Finnish and English. A description the user wrote under *Configure → Tell about an appliance* that names a kind becomes a starting signature under the user's own name. Descriptions come back in `export_cycles` (`described`, with `understood_as`): a description that was not understood shows which words are missing here.

**Adding a model.**

1. The brand and model a user typed, and whether the catalogue knew it, are in the answer of
   `export_cycles` (`household.models`, `household.known_models`), together with the runs learned in
   that home.
2. Look the model up in the manufacturer's own documentation (manual, data sheet, spare parts list).
   Every row needs a `src`. Do not add a row from a measurement alone, and do not copy figures from
   a shop page when the manual says otherwise.
3. Compare with the measurement when there is one (power, phases, pulses). If the two disagree, keep
   the manual's figures. Measurements stay out of the catalogue: it is public, and a measurement
   describes one home.
4. Add the row to `models.json` and a test line in `tests/test_evidence_and_household.py`. No other
   code changes.
