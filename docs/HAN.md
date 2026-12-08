# Cozify HAN

The Cozify HAN reads the electricity meter's HAN/P1 port and shows its readings on your local network. This page is the
Cozify HAN part of the [Cozify integration](../README.md): what it gives, how it is set up and what can be changed.

## What you get

- **Real-time Power:** Total and phase-specific (L1, L2, L3) power consumption.
- **Voltage & Current:** Per-phase monitoring.
- **Reactive Power:** Support for reactive power monitoring (VAr).
- **Energy Statistics:** Total imported and exported energy for Home Assistant Energy Dashboard.
- **Live readings:** Readings arrive as a live stream (Server-Sent Events) the moment the HAN sends them, with polling as an automatic fallback.
- **Automatic discovery:** Home Assistant finds the Cozify HAN on your network and follows it if its IP address changes. The HAN is recognised by its own unique identifier (the `uuid` it reports at `http://<address>/han`), however it was found or added.
- **Electricity Price:** The price currently in use by the HAN (the spot price when spot pricing is enabled on the device), including the known price slots.
- **Price and cost:** The price you really pay (spot margin, transfer tariff, tax, monthly fees), the cost of today and this month, and a *Cheap Electricity Now* sensor. Set up under **Configure → Price and tariffs**.
- **Alarms:** *Fuse Overload* and *Effect Tariff Alarm* problem sensors, and the event `cozify_alarm` on every change of level, for notifications of your own. See [Alarms](#alarms).
- **Ready-made dashboard:** Power, price, phases and consumption in a few clicks.
- **Appliance learning:** The HAN learns which appliances use the electricity by itself, with its learning entities (and an *Appliance learning* switch) on the HAN's device. The first HAN is the main meter; a second HAN is a group circuit subtracted from it, or the whole connection again. See [Appliance learning](APPLIANCE_LEARNING.md).

## Setting it up

| Field | What it is |
|---|---|
| **IP address** | Only when the HAN was not discovered: the address of the HAN on your network (e.g. 192.0.2.10). Your router's list of connected devices shows it (the HAN's name starts with `cozify-han-`). |
| **Name (optional)** | Empty: `Cozify HAN <serial number>`, or `Cozify HAN` when the HAN does not tell its serial number. The device has the same name; it can be renamed later. |

The address can be changed later with **Reconfigure** (⋮ on the entry); discovery also updates it by itself.

## Options

**Settings → Devices & services → Cozify → Configure** on a Cozify HAN entry.

**Integration**

| Option | Default | What it does |
|---|---|---|
| **Update interval (s)** | 5 | How often the meter is read when there is no live stream, 5 to 60 seconds. |
| **Live stream (SSE) when the HAN supports it, polling as fallback (experimental)** | on | Readings pushed by the HAN over `GET /sse`. Without `/sse`, or when the stream stops, the integration polls. |
| **Entity names** | English | *English* or *Home Assistant's language* for the names of the sensors and other entities. Entity ids stay the same. A HAN moved from Cozify HAN 1.1.1 or later that followed the language keeps following it until it is changed here. |

**Price and tariffs** (four short pages). Amounts include VAT; decimals can be written with a comma or a point; leave 0 for what does not apply.

| Option | Default | What it does |
|---|---|---|
| **Seller's margin on the spot price (c/kWh)** | 0 | Added to every spot price; not used with a fixed price. |
| **Monthly fee of the electricity contract** | 0 | Per month, in the HAN's currency. |
| **Electricity tax (c/kWh)** | 0 | Added to every kWh. |
| **Monthly fee of the transfer** | 0 | Per month, in the HAN's currency. |
| Transfer tariff | Flat | **Flat: one price all the time**, **Day and night: two prices by the hours** or **Seasonal: winter day and other time** (winter day is Monday to Saturday in the daytime hours of the winter season). The next page asks only what the choice needs. |
| **Transfer price** / **Day price** / **Winter day price (c/kWh)** | 0 | The transfer price, or the day or winter day price. |
| **Night price** / **Other time price (c/kWh)** | 0 | The price for the rest of the time (day and night, seasonal). |
| **Daytime starts (hour)** / **Daytime ends (hour)** | 7 / 22 | The daytime hours, local time (day and night, seasonal). |
| **Winter season starts (day.month)** / **Winter season ends (day.month)** | 1.11 / 31.3 | The winter season, inclusive (seasonal). |
| **Cheap hours per day** | 6 | *Cheap Electricity Now* is on during this many of the day's cheapest hours (1 to 23). |
| **Price is low below (c/kWh)** / **Price is high from (c/kWh)** | 10 / 20 | The price colours of the dashboard; low must be below high. |

**Alarms** (the limits of the two alarms; they are kept by the integration, so changing them reloads nothing).

| Option | Default | What it does |
|---|---|---|
| **Warn at this share of the main fuse (%)** | 90 | The warning level, as a share of the main fuse and of the effect tariff limit (50 to 99). |
| **Effect tariff alarm limit (kW, 0 = the highest value this month)** | 8 | The line for the effect tariff alarm. With 0 the line is the highest value of this month so far. |
| **Number of 15-minute periods in a row (4 = 60 minutes)** | 4 | How many periods the average covers (1 to 8). |

**Appliance learning of this meter**: on or off, the meter's role (main meter, group circuit or the whole connection again), rooms, household and devices that help; see [Appliance learning options](APPLIANCE_LEARNING.md#options).

**Report a problem**: **What is it about?**, **When did it happen?** and **What happened?**. The next page gives a finished mail to Cozify support and a report file; nothing is sent from Home Assistant.

## Dashboard

**Settings → Dashboards → Add dashboard → Cozify HAN** (under *Community dashboards*) shows the meter: power, price, phases
and consumption. It finds the entities itself and follows the integration's updates; choose *Take control* only if you
want to edit it by hand. Its options are in the dashboard's raw configuration:

```yaml
strategy:
  type: custom:cozify-han
  advanced: false   # true adds the Technology and Diagnostics tabs (the switch on the Settings tab does too)
  luxury: true      # glowing cards when button-card (Marketplace) is installed
```

The dashboard follows the language of Home Assistant (English when it is not offered); it has no language setting of
its own, and one stored by an earlier version is ignored. The last tab, **Settings**, is always shown: the switches
*Advanced view* and *Live stream*, the two alarms with their limits, and the links *Change settings*, *Report a
problem* and *Notices and repairs*. The tabs are named in text; with six or more tabs they get icons instead.

## Alarms

Two problem sensors watch the meter. *Fuse Overload* is on while a phase carries more than the warning share of the main
fuse (read from the HAN's configuration) for 10 seconds. *Effect Tariff Alarm* follows the average power of the last
quarter hours in a row (four, as in the Energy Authority regulation), projected to the end of the running quarter, and
is on when it is heading for the limit; the month's highest average is kept over restarts. Both have the level `ok`,
`warning` or `alarm` in their attributes.

Every change of level fires the event `cozify_alarm` with `entry_id`, `alarm` (`fuse` or `effect`), `level` and the
numbers behind it (`phase_a`, `fuse_a`, `percent` for the fuse; `projected_w`, `limit_w`, `window_average_w`,
`periods` for the effect tariff). Use it as the trigger of an automation to send a notification.

The limits are also numbers (*Alarm Warning Level*, *Effect Tariff Limit*, *Effect Tariff Periods*). Like the other
settings entities (*Update Interval*, the four price extras, *Advanced Dashboard*, *Live Stream*) they are hidden in
the device view by default; the dashboard's Settings tab uses them and so can automations.

## Electricity price sensor

`sensor.cozify_han_current_electricity_price` shows the currently active price from the HAN `/prices` endpoint in minor currency units per kWh (for example c/kWh for EUR, öre/kWh for SEK). If spot pricing is enabled on the HAN this is the current spot price, otherwise it is the fixed price. The attribute `prices` holds all known price slots as `[[start_timestamp_ms, price], ...]`.

## Live readings

With firmware that supports it (1.0.1.17 and later), the HAN pushes its readings over `GET /sse` and the integration keeps that connection open. If the stream stops, it polls `/meter` as before and returns to the stream automatically. The diagnostic sensor *Data Source* shows `sse` or `polling`. The stream can be switched off under **Configure**.

## Price and tariffs

Open **Configure → Price and tariffs** for a four-step guide: your amounts (seller's margin on the spot price, electricity tax, monthly fees), the kind of transfer tariff (flat, day and night, or seasonal), the prices for that tariff and the cheap hours. Decimals can be written with a comma or a point. The integration then provides `Total Electricity Price`, `Electricity Cost Today`, `Electricity Cost This Month`, `Cheapest Period Start` and `Cheap Electricity Now`. Until the guide is filled in they show the HAN's own price.

## Electricity Price Tracking (Example)

You can use the `sensor.cozify_han_power_import_total` sensor created by the integration to calculate the electricity price in real time. We recommend using the **Riemann sum integral** sensor to convert the instantaneous price (c/h) into cumulative consumption (c), which you can track with **Utility Meter** on a daily, weekly, and monthly basis.

## Automation - Blueprints

- Download via Home Automation Settings - Automation & scenes - Blueprints - Import Blueprint - "Enter the following address"

- Blueprint base for automation that warns when any phase exceeds the specified current limit. <https://github.com/cozify/cozify-home-assistant/blob/main/blueprints/overcurrent_notification.yaml>
- Blueprint base for automation that warns when any phase exceeds the specified power limit. <https://github.com/cozify/cozify-home-assistant/blob/main/blueprints/total_power_notification.yaml>

## About the Cozify HAN

Cozify HAN is a Nordic, Finnish key-flag product that brings real-time data from the electricity meter's HAN/P1 interface to the local network, cloud and smart systems. It is designed specifically for northern conditions, easy self-installation and extensive integration (RestAPI, MQTT and Modbus) for energy optimization, load management and automation.

- Real-time measurement data: instantaneous power (W/kW), voltage (V), current (A) and cumulative consumption figures (kWh) per phase, all data coming from the HAN/P1 bus
- Supports Ethernet (RJ45) and WiFi connection; possibility to replace the original antenna with an RP-SMA external antenna for better range
- Built-in HTTP OpenAPI server (/meter), MQTT broadcast and Modbus (TCP) interfaces for B2B integrations
- Works with Android and iOS applications, OTA firmware updates ensure further development and security
- Designed to operate in Nordic conditions –40 °C … +60 °C and with the same IP rating as the electricity meter
- Connections: RJ12 (HAN/P1), RJ45 (Ethernet), WiFi , USB‑C (additional power), RP-SMA (additional WiFi antenna)
- Self-installation; placed next to the electricity meter and attached with e.g. double-sided tape. If the meter is in a metal cabinet, an Ethernet connection or an external RP-SMA antenna is recommended to ensure a reliable connection.

## Troubleshooting

- **The HAN is not discovered:** Home Assistant and the HAN must be on the same network, and mDNS must pass between them. Add it by its IP address instead (your router's list of connected devices shows it; its name starts with `cozify-han-`).
- **Nothing answers at the HAN's address:** check that `http://<HAN address>/han` opens in a browser on the same network as Home Assistant.
- **A HAN's readings stop or the sensors are unavailable:** the diagnostic sensor *Data Source* shows `sse` or `polling` and the last stream error. Give the HAN a fixed address (a DHCP reservation in the router); if its address changes, discovery or **Reconfigure** updates it.
