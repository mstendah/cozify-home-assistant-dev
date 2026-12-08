# Cozify dashboard UI standard

The Cozify dashboards look and behave the same where they show the same kind of thing. The Cozify HUB dashboard
(`custom:cozify-hub`), the Cozify HAN dashboard (`custom:cozify-han`) and the appliance learning dashboard
(`custom:cozify-energy`) all follow this page. When a generic change is made to the look of one dashboard, the same
change is made to the others.

## Tabs and language

- Tab labels are text. With six tabs or more every tab gets an icon instead (the name stays as its label), so that the
  tab bar fits a phone. The rule is by count, so all tabs of a dashboard look alike.
- View paths are English (`home` or `overview`, `sensors`, `cost`, `appliances`, `learning`, `rules`, `technology`, `diagnostics`, `settings`), whatever the language.
- Everything shown follows the language of Home Assistant (`hass.locale.language`; English when it is not offered).
  There is no language setting of the dashboard's own, and a stored dashboard language is ignored. Names the user
  typed, and names the device gives, stay as they are.

## Settings view

- Always the last tab, shown also without the advanced tabs. Title "Settings".
- Two sections: **Features** (switches that change how the integration behaves, one card each) and **More** (links).
- A settings card is a full-width glass card (`custom:button-card`), rounded 18 px, with a glowing icon in the colour
  of the function, a bold title and a small description under it that may wrap. A switch shows its state in the title
  ("Read-only: Off") and toggles on tap; a link navigates on tap.
- Colours by function: a switch blue or violet, *Change settings* amber (255,202,40), *Report a problem* green
  (129,199,132), *Notices and repairs* red (239,154,154).
- "More" always has *Change settings*, *Report a problem* (when the integration offers it) and *Notices and repairs*.
- A grey note under the cards says what a switch costs (for example that the integration reloads for a moment), and
  the note that Cozify supports the integration on a best-effort basis.
- Without button-card the same view is made of the built-in button cards.

## Where things live

- Switches and links live on the Settings view only. The Technology view shows facts, not controls.
- The Diagnostics view keeps its own *Report a problem* button, because that is where the problem is seen.
- A dashboard finds its entities through the integration (a websocket command), never by entity id, so renaming
  entities, devices or areas does not break it. `tests/js/run-*-templates.mjs` run every button-card template of each
  dashboard in English, Swedish and Finnish.

## Entity names

Every Cozify integration follows [ENTITY_NAMES_STANDARD.md](ENTITY_NAMES_STANDARD.md): English names by default,
the option *Entity names* (English or the language of Home Assistant), ids always English.
