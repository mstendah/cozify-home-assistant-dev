# Report a problem

When something is wrong, you can send a report to Cozify's support with the data needed to find the fault already in it.

1. Open *Settings → Devices & services → Cozify → Configure* on the entry the problem is in (a Cozify HAN, a Cozify HUB or appliance learning) *→ Report a problem*. The dashboards have a button that takes you to the integration page.
2. Choose what it is about and when it happened, and write what happened in your own words.
3. On the next page, press *Open the mail*. Your mail app opens a finished mail to support@cozify.fi. Read it, add anything you like, and send it.

Nothing is sent by Home Assistant. Your own mail app sends the mail, and you see everything in it first.

If your mail app does not open, or there is more data than fits in a mail link, download the report file from the same page and attach it to a mail to support@cozify.fi. The download link works for 30 minutes.

The feature is in every build, the production one too. A constant (`PROBLEM_REPORT` in `problem_report.py`) can turn it off; where it is off, *Report a problem* is not in the menu.

## What the report contains

- Versions of the integration and Home Assistant, language, time zone and currency.
- The meter as the integration sees it: for a Cozify HAN its firmware, connection, readings and price; for a Cozify HUB its firmware, connection and access, how many devices of each type it has, which devices do not answer, rules, scenes and the latest warnings, and for the devices of new families their raw state; for appliance learning which kind of meter, the power now, whether its readings arrive, and today's consumption; for a Cozify HAN also the state of its two alarms as levels and numbers (the share of the fuse, the window average, the limit and this month's peak). Never entity ids.
- Your settings in the integration (which features are on; not names or addresses).
- The integration's own warnings and errors since Home Assistant started.
- For appliance learning: whether the shared appliance library is switched on, how many of its entries are in use and how the last read went (words and numbers, never an address), and whether an AI Task is set (never which one); your appliances and how each is known, today's split, the events in the period you chose (time, power per phase, length, the name given and why), measured devices, the household answers, and what you have told about your appliances.

## What it never contains

The one exception is deliberate: a report from a Cozify HUB carries the hub's own ID, so that support can find the hub. Other than that: serial number, MAC and IP addresses, Wi-Fi name, passwords or keys, mail addresses, entity ids, and the names of rooms and other devices. A hub's devices, rooms, rules and scenes are written as "device 1", "room 1", "rule 1", "scene 1".

For appliance learning, the names of your appliances are included, because a fault such as "the dishwasher is called a washing machine" cannot be found without them. Turn off *Include the names of my appliances* to send them as "appliance 1", "appliance 2".

## For support and developers

Everything in the mail is plain text: your own words, a summary (meter, today, the appliances, the household answers, the latest warnings), the lists behind it and the latest events, one per line. Nothing is packed or encoded. A mail link holds about 6000 characters, so the mail has the latest events only; the report file from the same page has everything, also as plain text, and ends with the whole report as JSON for the developer.

To get the JSON out of a saved report file: `python tools/decode_report.py cozify-energy-report-....txt`.

The format is the same for every kind of Cozify entry: see [PROBLEM_REPORT_STANDARD.md](PROBLEM_REPORT_STANDARD.md).
