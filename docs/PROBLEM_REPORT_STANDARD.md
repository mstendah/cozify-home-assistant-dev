# Problem reports from the Cozify Home Assistant integrations: the shared standard (version 3)

Cozify HAN, Cozify HUB and appliance learning (Cozify Energy) let a user report a problem the same way, so that support finds the reports the same way in Freshdesk and one tool decodes them all. This file is the standard. They are kinds of entry of one integration, `cozify`, and each kind that offers a report follows it: a Cozify HAN in `custom_components/cozify/han/report.py`, a Cozify HUB in `custom_components/cozify/hub/report.py`, appliance learning in `custom_components/cozify/energy/report.py`, with the common parts in `custom_components/cozify/problem_report.py` and `tools/decode_report.py`. A Cozify HUB uses `product` `hub` and the subject `Cozify HUB`; it sends its own hub ID on purpose (see *The device identifier*).

Changes in version 3 (2026-12-07): the mail and the file are plain text from top to bottom. The packed block of versions 1 and 2 is gone; the JSON is only in the file, readable. Changes in version 2: a summary in the mail, the function is on in every build, rooms and other devices are never named, and address keys are matched whatever their case.

## Principle

Home Assistant cannot send mail. The integration prepares a finished mail that the user's own mail app sends. Nothing is sent by the integration, and the user sees everything that is sent.

## Where the user finds it

*Settings → Devices & services → the integration → Configure → Report a problem.* It is always there, also when nothing is known to be wrong. The dashboard's diagnostics view has one button that opens the integration page.

Two pages:

1. **What is wrong**: what it is about (a list), when it happened (a list), what happened (free text), and, where the report names things of the user's own (appliance learning), a switch for sending those names. A Cozify HUB has no such switch: its devices, rooms, rules and scenes are always numbered.
2. **Send**: a `mailto:` link with recipient, subject and text filled in, and a link to the report file with all the details (a signed link to an authenticated view, valid 30 minutes). The address and subject are also shown as text. Closing the page changes no options and reloads nothing.

## The mail

| Part | Value |
|---|---|
| To | `support@cozify.fi` |
| Subject | `<Product> HomeAssistant: <area in English> (<version>)` |

- `<Product>` is `Cozify HAN`, `Cozify HUB` or `Cozify Energy` (appliance learning), by the kind of entry the report is made from. The subject starts with it.
- The word `HomeAssistant` (one word, this spelling) is in every subject. Support searches for it.
- Example: `Cozify HAN HomeAssistant: price (1.0.0)`; for a hub `Cozify HUB HomeAssistant: devices (1.0.0)`.

Body, in this order. **Everything is plain text the user can read. Nothing is packed, encoded or compressed**: nobody wants to send information they cannot read.

```
<integration name> <version> · Home Assistant <version> · <language>
Problem: <area in English>
When: <when in English>

What happened:
<the user's own words, unchanged>

Summary of the data:
<Label>: <value>, <value>
<Label>: <value>
...

<Label of a list>: <item>; <item>; ...
Latest events (<n> of <total>; <what the columns are>):
  <one event per line, in words and numbers>

More is in the report file from the same page; attach it if you can.
```

**The summary** is the main things in the report, one line per subject (`Label: value, value`). For HAN: meter (firmware, channel, fuse, cloud), readings (source, stream status, reconnects, last error), now (power, price, cost today), today's split, the appliances with where each name comes from, the household answers, the count of events, open issues, and the latest two warnings or errors. Keep it under about 1100 characters.

**For a Cozify HUB** the first line also ends with `· Hub ID <id>`. The summary has: the hub (firmware, local or cloud, full or read-only access, the last error), the credentials (days left), the devices (the count and the count by type), the unreachable devices (as `device 3 (TYPE, make model)`), rooms, scenes and rules, the open issues, and the newest five warnings or errors, newest first. The details are the settings, the rules and scenes, the devices (for the areas about devices and values; for a new device type only the families built from the API documentation, with their raw state and `mode_capabilities`) and the older warnings. When something is left out of the mail, a line says what (`Not in this mail (they are in the report file): 12 devices, 30 log lines`).

**The details** follow as far as they fit: the settings, the lists behind the summary, and the latest events, one per line with the time in the user's time zone. HAN writes an event as `12-07 05:48 0.1 min L2 620 W unknown (-, new)`.

**The length is limited and we live with that.** A `mailto:` link holds about 6000 characters. Try with fewer events and then without the other lists until it fits (HAN tries 40, 25, 15 and 8 events with the lists, then 8 and 0 without; HUB tries 60, 30, 15, 8 and 0 devices, with the settings, rules and scenes and the older log lines to start with). The summary always fits. The user's own words are never cut.

The labels are in English whatever the user's language, so support reads every report the same way. Names are shown or hidden in the text exactly as in the JSON, because the text is built from it.

**The file** has the same head and summary, then all the details with every event, and last the whole report as indented JSON between the lines `-----BEGIN COZIFY HOMEASSISTANT REPORT-----` and `-----END COZIFY HOMEASSISTANT REPORT-----`. It is plain text too, and starts with `Subject:` and `To:` lines. The mail never contains the JSON or the marker lines. Attaching the file is optional: the mail is complete in itself.

## The JSON

```json
{
  "schema": 1,
  "product": "han",
  "kind": "problem",
  "integration": {"domain": "...", "name": "...", "version": "..."},
  "ha": {"version": "...", "language": "...", "time_zone": "...", "currency": "..."},
  "report": {"area": "...", "when": "hour|today|day|week", "made": "<UTC ISO time>", "names": true, "text": "..."},
  "data": { }
}
```

- `product`: `han`, `hub` or `energy`. `kind`: `problem` (a beta test report would be `beta`).
- `report.area`: shared ids `values`, `connection`, `dashboard`, `other`; each product adds its own (`price` for HAN; for example `devices`, `rules`, `scenes` for HUB; `appliances`, `price` and `meter` for Energy, which has no `connection` of its own).
- `data` is the product's own. Keep it flat and named by what things are, never by entity id. A hub's `data.hub_id` is the one id in it (see below).
- `data.log`: the integration's own warnings and errors since start (at most 40 lines), and `data.issues`: the kinds of open repair issues. Both products have these.

## The device identifier

A report from a Cozify HUB carries the hub's own ID (in the first line of the mail and in `data.hub_id`). **This is deliberate**: support needs it to find the hub. The ID is put in after the report has been cleaned, because the cleaning masks every UUID. It is the only identifier sent; a HAN or appliance learning has none.

## Never in the report

Apart from the hub ID above: serial numbers, MAC and IP addresses (check keys case-insensitively: HAN's own key for its wired address is `conf_ethIp`), Wi-Fi names, host names, tokens and keys, mail addresses, entity ids, config entry ids, and the names of rooms and of devices that are not the subject of the report (a device that only changed at the same time as the consumption is written `device 1`, `device 2`). Options that hold such things are reported as "set" or as a count. UUIDs, entity ids, mail addresses and names are never sent: the devices, rooms, rules and scenes of a hub are written `device 1`, `room 1`, `rule 1`, `scene 1` (numbered by their sorted ids, so the numbers stay the same from one report to the next), and a name found in a log line or a value is replaced by `[name]`; short room names (3 or 4 characters) only as whole words.

The user's own names for the things the report is about (appliances, for appliance learning) are included by default, because a fault such as "the dishwasher is called a washing machine" cannot be found without them. The switch on the first page replaces them with `appliance 1`, `appliance 2` (use a fitting word per product).

A test must prove it: build a report from a setup with known private values and search the whole report for each of them.

## One switch

A constant (`PROBLEM_REPORT` in `problem_report.py`) turns the whole feature off: the menu item, the dashboard button, the view. It is on in every build, the production one too: the report is a support function, not a test function.

## Texts

Swedish, Finnish and English. No apostrophes in the texts of the pages (they break Home Assistant's text formatting).

## Reading a report

The mail is read as it is, by support and by the developer, and can be pasted into a chat as it is. `python tools/decode_report.py report-file.txt` prints the JSON from the file. It also accepts a file that was quoted (`> `) or has CRLF line ends, reports from development builds before 1.1.0, which had the data packed, and the JSON after a `Complete data:` line (Cozify HUB development builds). `--fixture path.json` saves it as a test fixture with the user's text removed. The tool needs only Python and is the same for every product.
