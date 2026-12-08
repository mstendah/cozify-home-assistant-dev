# Cozify HUB

A hub of the Cozify HUB family (ION, ZEN, DIN) connects lights, plugs, thermostats, sensors and other devices. This page
is the Cozify HUB part of the [Cozify integration](../README.md).

## Supported devices

The devices paired with the hub come to Home Assistant with the names and rooms they have in the Cozify app. What a
device gets depends on what it can do: a dimmer becomes a light with brightness, a smart plug a switch with its power
and energy, a meter its power, energy and per-phase readings. The hub's scenes come along as scenes.

| Platform | Devices |
|---|---|
| `light` | Dimmable lights, colour temperature, RGB/HS colour, transitions |
| `switch` | Smart plugs, relays, the hub's rules (on or off), mute and signal outputs of a device |
| `number` | Setpoints, read/write values and speaker volumes a device lets you change |
| `event` | A doorbell (`ring`) or another device that raises an alert (`pressed`) |
| `sensor` | Temperature, humidity, pressure, lux, CO₂, VOC, power, energy, and power, current and voltage per phase (L1–L3), water flow, battery, signal |
| `binary_sensor` | Motion, door/contact, smoke, moisture, CO, twilight, siren |
| `climate` | Thermostats with target temperature and on/off; air conditioners and heat pumps with modes, fan and swing (see below) |
| `cover` | Curtains, blinds and shutters with position and tilt |
| `fan` | Ventilation units, fan speed |
| `valve` | Water and gas valves with position |
| `scene` | The hub's scenes, switched on from Home Assistant |

An **air conditioner or heat pump** controlled by the hub is supported from the hub's API documentation and has
not been tried on a real device yet, so what it shows is unverified. It offers only the modes, fan settings, temperature range
and swing its model reports, and every command carries the whole state. Please report what you see.

A curtain's position is Home Assistant's 100 % open: the hub's lift 0 is open, so the position is 100 minus the
lift. A ventilation unit's fireplace function is a preset of its fan. Every platform follows the devices, scenes
and rules of the hub, also the ones added later, without a reload.

A Cozify HAN that the hub also reads is shown once: when it is set up as a Cozify HAN too, the hub adds only its status entities to that HAN's device, hidden, and leaves the measurements to the Cozify HAN entry.

## Setting it up

- **E-mail address**: the address you sign in to the Cozify app with. The Cozify cloud mails a sign-in
  code to it.
- **Sign-in code**: the one-time code in that e-mail. It is single-use and expires quickly; if it has
  expired, start again to get a new one.
- **HUB**: the hubs on your Cozify account that are not set up in Home Assistant yet, by name, with the
  local address where each was found. A single new hub is used without asking; the list is shown when
  there are several, or when a hub is set up already. The list also has an address field,
  **Or the HUB's IP address**: enter the new address of a hub set up already there to update it. To add
  another hub of the same account later, add it again: only the hubs not yet set up are offered.
- **The HUB's IP address (e.g. 192.0.2.75)**: asked only when the hub was not found on the local network
  (for example when it is at another location, or Home Assistant reaches the internet through a
  different connection than the hub). Find it in your router's list of connected devices or in the Cozify
  app. Give it a fixed address (a DHCP reservation in the router) so it does not change; if it does
  change, add the hub again and enter the new address: the existing hub takes it.

**Found by itself.** A hub that shows up on the network (its host name starts with `Cozify`) is offered as a
discovered device; after you confirm and sign in, the hub that was seen is used without a list. A hub that is set up
already follows its new address by itself: the hub's id carries its MAC address, which is how it is matched.

Before anything is saved, Home Assistant checks that the hub you chose answers at the address. The errors
say what went wrong: nothing answers at the address, something that is not a Cozify HUB answers, a
different hub answers, the hub is not on the account you signed in with, or the Cozify cloud did not list
all of the account's hubs (try again). The integration gets the hub's key through the Cozify cloud and then
talks to the hub directly on the local network.

## Options

**Settings → Devices & services → Cozify → Configure** on a hub:

- **Hub address (IP address or host name)**: the local address of the hub. It is checked (the hub that answers
  there must be this one) before it is saved. Not shown for a hub reached through the Cozify cloud.
- **Read-only (never write to the hub)**: nothing is ever sent to the hub. Lights, switches, thermostats,
  curtains, valves, fans, air conditioners and scenes are not made while it is on, and what they showed is shown
  as sensors and binary sensors instead: the on/off state, the target temperature, a curtain's position, a valve's
  opening, the ventilation and air conditioner modes, the writable values and whether each rule is enabled. The
  controlling entities stay in the registry and come back, with their entity ids and history, when read-only is
  turned off. The same setting is the entity **Read-only mode** on the hub's device.
- **Entity names**: *English* (the default) or the language of Home Assistant. Entity ids are English either way,
  and a name you gave yourself is never changed. A name the hub gives (a device, a scene, a rule) is the hub's own
  text.
- **Reverse curtain and blind positions**: shown when the hub has curtains. By default a curtain's position is 100
  minus the hub's lift (the hub's 0 is open). Turn this on for curtains whose lift counts like Home Assistant's
  position.

A change reloads the integration.

## Dashboard

A ready-made dashboard for a hub is under **Settings → Dashboards → Add dashboard → Community dashboards → Cozify HUB**
(or `strategy: {type: custom:cozify-hub}` in a dashboard's YAML). It needs nothing but the integration; the glowing
cards use the *button-card* of the Marketplace when it is installed, and the built-in cards are used otherwise.

- **Home**: the hub's scenes, then one section for each room (the rooms are the Home Assistant areas of the devices)
  with a tile for everything that can be controlled, and the room's temperature, humidity and CO₂ in its heading.
  Devices that do not answer are left out and listed under Diagnostics.
- **Sensors**: the measurements and detectors of each room.
- **Settings**: the *Read-only* switch, and links to **Change settings**, **Report a problem** and **Notices and
  repairs**. It is always the last tab.
- With **Advanced** on (the dashboard's editor) there are three more tabs, **Rules** (the hub's rules, which can be
  switched on and off), **Technology** (address, firmware, the age of the hub key and the cloud session) and
  **Diagnostics** (devices that do not answer or have a low battery, and a *Report a problem* button).

Tabs are named in text; with six tabs or more every tab gets an icon instead, so that the tab bar fits a phone. The
dashboard follows the language of Home Assistant (English when it is not offered): it has no language setting of its
own. The entities are found through the integration, so renaming entities, devices or areas does not break it.
See [UI_STANDARD.md](UI_STANDARD.md).

## Report a problem

**Configure → Report a problem** on a hub prepares a mail to Cozify support with what the integration knows about
the hub, and a report file with the full data. Nothing is sent from Home Assistant: you read the mail and the file,
and your own mail app sends them. The form asks **What is it about?** (a device, a device type that is not supported
well, rules, scenes, wrong values, the connection, the dashboard or something else), **When did it happen?** and
**What happened?**. The hub's ID is sent on purpose, so that support can find the hub; other serial numbers, network
and MAC addresses, keys, mail addresses, entity ids and the names of rooms, devices, rules and scenes are not (they
are written as device 1, rule 1 and so on). A new kind of device that works badly is reported the same way: choose
*A device type that is not supported well*, and the report carries what the hub says about it.

## Actions and triggers

Under Developer tools → Actions (all take an optional `config_entry_id` when there are several hubs):

| Action | What it does |
|---|---|
| `cozify.run_scene` | Turn a scene of the hub on or off, by name or id. |
| `cozify.set_rule_state` | Enable or disable a rule of the hub. |
| `cozify.delete_rule` | Delete a rule; `confirm` must be true. |
| `cozify.deploy_custom_rule` | Install or upgrade a custom rule (source text or a file in an allowed folder); its instances are recreated with their settings. |
| `cozify.get_rule_log` | Read the hub's rule log. |
| `cozify.get_rule_proposals` | Ask the hub which rules it suggests for devices (also in read-only mode: nothing is changed). |
| `cozify.create_rule_from_proposal` | Create a rule from such a proposal. |
| `cozify.suggest_workload_split` | Look at your automations and say which could run in the hub, which need Home Assistant and which should be split. |
| `cozify.send_command` | Send raw device commands as the hub API documents them. |

Everything that writes is refused in read-only mode. The hub's own device also offers automation triggers
for a scene switched on or off and a rule enabled or disabled (also in read-only mode).

## Examples

A doorbell press (or another alert from the hub) and what happens in the hub are announced on the event bus as
`cozify_hub_event`, whatever started it:

```yaml
triggers:
  - trigger: event
    event_type: cozify_hub_event
    event_data:
      type: alert            # or scene_activated, scene_deactivated, rule_enabled, rule_disabled
conditions: []
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.event.data.name }} raised an alert"
```

The event carries `hub_id`, `type`, `name` and the id of what happened (`device_id`, `scene_id` or `rule_id`, and
`rule_type` for a rule). The hub's device also offers automation triggers for a scene switched on or off and a rule
enabled or disabled, so no event data has to be written by hand.

Switch a scene of the hub from an automation, by its name as the Cozify app shows it:

```yaml
actions:
  - action: cozify.run_scene
    data:
      scene: Evening
```

Keep an eye on the whole house with *Read-only* on: the hub is shown and recorded, and nothing Home Assistant does
can change it.

## What you can do with it

- Control the lights, plugs, curtains, thermostats and ventilation of the hub from Home Assistant, from one
  dashboard, with voice assistants or in automations.
- Use the hub's rules from Home Assistant: switch them on and off (an *Away* rule on when you leave), and ask which of
  your Home Assistant automations would be safer as rules in the hub, where they keep working when Home Assistant is
  down (`cozify.suggest_workload_split`).
- Follow temperature, humidity, CO₂, power and energy of every room, with history, and use the meters behind the hub
  as the house meter of [appliance learning](APPLIANCE_LEARNING.md).
- Be told when a device stops answering or a battery runs low (the Diagnostics tab of the dashboard).

## How it works

- Sign-in: e-mail and one-time code → a Cozify cloud token → the hubs' own keys, from both Cozify clouds
  (one account and one sign-in serve both). The hubs are shown by the name in their key.
- Finding the hub: the Cozify cloud lists the local addresses of the hubs behind the same public internet
  address as Home Assistant (`GET /ui/0.2/hub/lan_ip`). Each address is asked who it is
  (`http://<address>:8893/hub`, no key needed), and only the hubs on your account are used. The hub id
  from that answer is the hub's identity in Home Assistant.
- The hub is a device of its own in Home Assistant (name and firmware version from the hub); the devices
  connected to it are shown as connected via the hub.
- The hub is polled over its local API, `http://<hub-ip>:8893/cc/<api version>/`, on the local network, every
  2 seconds (every 5 seconds through the cloud). A poll asks only for what changed since the last one
  (`GET /hub/poll?ts=...`), and a change made from Home Assistant is read back right away. Scenes switching on
  or off, rules being enabled or disabled and alerts (a doorbell) are announced on the event bus as
  `cozify_hub_event`.
- The cloud session and the hub key last four weeks. The integration renews them when less than two weeks
  remain, and fetches a new hub key when the hub refuses the one it has. Home Assistant asks you to sign in
  again only after three polls in a row were refused.
- The hub's firmware version picks the API version (`1.14.12.20` → `1.14`) and the Cozify cloud the hub uses
  (`api.cozify.fi` before 1.14.15, `cloudapi.cozify.io` from 1.14.15). When the hub is updated, the integration
  notices, reads the new version and carries on.
- If the hub refuses the key, Home Assistant asks you to sign in again (Settings → Devices & services).
- If the hub stops answering, its entities become unavailable. The log says so once, and once more when
  the hub is back, not on every poll. A device the hub reports unreachable is unavailable on its own.
- A command the hub does not take fails the action with an error, so automations and scripts see it.
- A device paired with the hub later appears at once; a device removed from the hub stays in Home Assistant
  until it is deleted there. A scene or a rule removed from the hub is removed from Home Assistant.

## Troubleshooting

- **Could not connect to the Cozify cloud** (Cozify HUB): check Home Assistant's internet connection and try again.
- **Nothing answers at the hub's address:** check that the hub answers at `http://<hub-ip>:8893/hub` in a
  browser on the same network as Home Assistant.
- **Invalid code** (Cozify HUB): one-time codes are single-use and expire quickly; request a new one.
