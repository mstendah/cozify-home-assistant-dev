// Generates the dashboard in every language, with and without the optional features, and compiles
// and runs every button-card template ([[[ … ]]]) in it against made-up states. A template that
// throws renders nothing, and no Python test can see that. Run: node tests/js/run-energy-templates.mjs
const file = new URL("../../custom_components/cozify/frontend/cozify-energy-strategy.js", import.meta.url);
const registry = new Map();
globalThis.HTMLElement = class {};
globalThis.window = globalThis;
globalThis.location = { pathname: "/cozify-energy/appliances" };
globalThis.document = { createElement: () => ({}), querySelector: () => null };
globalThis.customElements = {
  define: (tag, cls) => registry.set(tag, cls),
  get: (tag) => (registry.has(tag) || !tag.includes("cozify") ? (registry.get(tag) ?? true) : undefined),
  whenDefined: async () => true,
};
await import(file);
const strategy = registry.get("ll-strategy-dashboard-cozify-energy");
if (!strategy) {
  console.error("ll-strategy-dashboard-cozify-energy is not defined");
  process.exit(1);
}
const failures = [];
if (!registry.has("cozify-energy-strategy-editor")) failures.push("cozify-energy-strategy-editor is not defined");
const registered = (globalThis.customStrategies || []).find((s) => s.type === "cozify-energy");
if (!registered || registered.name !== "Cozify Energy") failures.push("the strategy is not registered as Cozify Energy");

// every entity key dashboard.meters() sends; the views must read no other
const KEYS = ["nilm_unknown", "nilm_last", "nilm_active", "nilm_today", "nilm_base", "nilm_status", "nilm_pick",
  "nilm_category", "nilm_edit", "nilm_period", "nilm_name", "nilm_edit_name", "nilm_label", "nilm_ignore", "nilm_skip",
  "nilm_rename", "nilm_confirm", "nilm_forget", "nilm_choice_1", "nilm_choice_2", "nilm_choice_3",
  "nilm_make", "nilm_model", "nilm_type", "nilm_type_custom", "nilm_edit_make", "nilm_edit_model", "nilm_edit_type",
  "nilm_edit_type_custom", "nilm_learning", "nilm_show_in_dashboard"];
const source = (await import("node:fs")).readFileSync(file, "utf8");
const TEXTS = (() => {
  const at = source.indexOf("const STR = {");
  return new Function(source.slice(at, source.indexOf("\n};\n", at) + 3) + "\nreturn STR;")();
})();
const read = new Set([...source.matchAll(/\b[eE]\.([a-z][a-z0-9_]*)\b/g), ...source.matchAll(/\be\["([a-z][a-z0-9_]*)"\]/g)]
  .map((m) => m[1]).filter((k) => /^(nilm|conf|pi|cost|price|data|u|i|ic|ec)_|^(ic|ec|ts)$/.test(k)));
for (const k of read) if (!KEYS.includes(k)) failures.push(`the strategy reads entities.${k}, which dashboard.meters() does not send`);
const entities = Object.fromEntries(KEYS.map((k) => [k, `sensor.energy_${k}`]));

const state = (id) => ({ entity_id: id, state: "1", attributes: { unit_of_measurement: "W", friendly_name: id } });
const states = new Proxy({}, { get: (_, id) => (typeof id === "string" ? state(id) : undefined), has: () => true });

let templates = 0;
function walk(value, where) {
  if (typeof value === "string") {
    const m = value.match(/^\s*\[\[\[([\s\S]*)\]\]\]\s*$/);
    if (m) {
      templates += 1;
      try { new Function("states", "entity", "user", "hass", "variables", "html", m[1])(states, state("sensor.energy_x"), { name: "u" }, { states }, {}, String); }
      catch (err) { failures.push(`${where}: ${err.message}`); }
    }
  } else if (Array.isArray(value)) value.forEach((v, i) => walk(v, `${where}[${i}]`));
  else if (value && typeof value === "object") for (const [k, v] of Object.entries(value)) walk(v, `${where}.${k}`);
}

// the shape of dashboard.meters()
const meterOf = ({ entry_id = "e1", title = "Koti", learning = true, role = "main", setup = true, phases = false, source = "cozify_han" } = {}) => ({
  entry_id, title, source, loaded: true, learning, role, test: false, report: true, setup,
  meter: phases ? { power: ["sensor.l1", "sensor.l2", "sensor.l3"], total: null, price: null }
    : { power: ["sensor.power"], total: "sensor.power", price: "sensor.price" },
  entities, appliances: learning ? ["binary_sensor.energy_fridge", "binary_sensor.energy_sauna"] : [],
  seed_names: [{ sv: "Kylskåp", fi: "Jääkaappi", en: "Fridge" }],
  household: { heating: "district", have: ["sauna"], models: { sauna: "Maker S-1" } },
  choices: { heating: ["district", "electric", "heat_pump", "other"], kinds: ["ev", "sauna", "washer"] },
});
const hassOf = (language, meters) => ({ language, locale: { language }, states, user: { is_admin: true },
  callWS: async () => ({ meters }) });
const allText = (out) => JSON.stringify(out);

// docs/UI_STANDARD.md: the Settings view has the More section with Change settings, Report a problem (when the
// integration offers it) and Notices and repairs, each navigating, and the notes under the cards
function checkSettings(view, language, where, report) {
  const t = TEXTS[language], text = allText(view);
  if (view.path !== "settings" || view.title !== t.settings) failures.push(`${where}: the last view is not Settings (${view.path}, ${view.title})`);
  for (const key of ["set_more", "set_configure", "set_repairs", "set_note", "disclaimer"]) {
    if (!text.includes(JSON.stringify(t[key]).slice(1, -1))) failures.push(`${where}: Settings lacks ${key}`);
  }
  if (text.includes(JSON.stringify(t.set_report).slice(1, -1)) !== report) failures.push(`${where}: Report a problem ${report ? "missing" : "shown"}`);
  if (!text.includes("/config/repairs") || !text.includes("/config/integrations/integration/cozify")) failures.push(`${where}: Settings links do not navigate`);
}

for (const language of ["en", "fi", "sv"]) {
  for (const luxury of [true, false]) {
    for (const advanced of [true, false]) {
      for (const [label, meter] of [["learning", meterOf({ setup: false })], ["phases", meterOf({ phases: true, source: "entities" })],
        ["off", meterOf({ learning: false })]]) {
        const where = `${language}/${luxury ? "lux" : "plain"}/${advanced ? "advanced" : "basic"}/${label}`;
        const out = await strategy.generate({ advanced, luxury, language }, hassOf(language, [meter]));
        const paths = out.views.map((v) => v.path);
        const want = advanced ? ["appliances", "learning", "settings"] : ["appliances", "settings"];   // Settings is always last
        if (paths.join() !== want.join()) failures.push(`${where}: views ${paths.join(", ")}, expected ${want.join(", ")}`);
        if (out.title !== "Cozify Energy") failures.push(`${where}: title ${out.title}`);
        checkSettings(out.views[out.views.length - 1], language, where, true);
        if (out.views.some((v) => v.icon)) failures.push(`${where}: tab icons with fewer than six tabs`);
        if (/cozify_han_|__cozifyHan|integration\/cozify_han/.test(allText(out))) failures.push(`${where}: a cozify_han reference left in the dashboard`);
        walk(out, where);
      }
    }
  }
  // no entry at all
  const none = await strategy.generate({ language }, hassOf(language, []));
  if (!allText(none.views).includes("→ Cozify")) failures.push(`${language}: no_meter text does not point to Cozify`);
}
// The dashboard has no language of its own: a stored one is ignored, Home Assistant's language is followed
// and English is the fallback when it is not offered.
for (const [stored, locale, want] of [["fi", "sv", "sv"], ["sv", "fi", "fi"], ["fi", "de", "en"], ["xx", "en", "en"], [undefined, "sv-FI", "sv"]]) {
  const out = await strategy.generate({ advanced: true, language: stored }, hassOf(locale, [meterOf()]));
  const last = out.views[out.views.length - 1];
  if (last.title !== TEXTS[want].settings) failures.push(`stored ${stored} with Home Assistant in ${locale}: Settings is "${last.title}", expected "${TEXTS[want].settings}"`);
  if (out.views[0].title !== TEXTS[want].appliances) failures.push(`stored ${stored} with Home Assistant in ${locale}: first tab "${out.views[0].title}"`);
}
// The household card: open at the top while the setup is open, collapsed on Settings; saves over the admin command.
{
  const cards = (v) => (v.sections || []).flatMap((x) => x.cards || []).filter((c) => c.type === "custom:cozify-household-card");
  for (const setup of [false, true]) {
    const out = await strategy.generate({ luxury: true, language: "en" }, hassOf("en", [meterOf({ setup })]));
    const top = cards(out.views[0]), set = cards(out.views[out.views.length - 1]);
    if (top.length !== (setup ? 0 : 1) || (top[0] && top[0].collapsed)) failures.push(`household card at the top wrong (setup ${setup})`);
    if (set.length !== 1 || !set[0].collapsed) failures.push(`household card missing or open on Settings (setup ${setup})`);
    if (/Get started: three questions/.test(allText(out)) ) failures.push("the old Get started button is back");
  }
  const Card = registry.get("cozify-household-card");
  if (!Card) failures.push("cozify-household-card is not defined");
  else {
    const calls = [];
    const card = new Card();
    card.querySelectorAll = () => [];
    card.hass = { language: "en", locale: { language: "en" }, callWS: async (msg) => { calls.push(msg); } };
    card.setConfig({ entry_id: "e1", household: { heating: "district", have: ["sauna"], models: { sauna: " Maker S-1 ", ev: "x" } },
      choices: { heating: ["district", "electric"], kinds: ["ev", "sauna"] }, collapsed: false });
    for (const t of ["Your household", "District heating", "Electric sauna", "Brand and model", "Save"]) if (!card.innerHTML.includes(t)) failures.push(`household card lacks "${t}"`);
    await card._save();
    const want = JSON.stringify({ type: "cozify/energy_settings_save", entry_id: "e1", section: "household", values: { heating: "district", have: ["sauna"], models: { sauna: "Maker S-1" } } });
    if (JSON.stringify(calls[0]) !== want) failures.push(`household card saved ${JSON.stringify(calls[0])}`);
    if (!card.innerHTML.includes("Saved")) failures.push("household card shows no saved message");
    card.hass = { language: "sv", callWS: async () => { throw new Error("no"); } };
    await card._save();
    if (!card.innerHTML.includes("Det gick inte att spara")) failures.push("household card shows no error message");
    card.setConfig({ entry_id: "e1", household: {}, choices: { heating: ["district"], kinds: ["ev"] }, collapsed: true });
    if (card.innerHTML.includes("District heating")) failures.push("a collapsed household card shows its body");
  }
}
if (/opt_language|config\.language/.test(source)) failures.push("the strategy still has a dashboard language option");
if (source.includes('name: "language"')) failures.push("the strategy editor still offers a language");
// icons instead of names from six tabs, by count (the function is taken from the strategy as it is)
{
  const at = source.indexOf("const TAB_ICONS");
  const tabIcons = new Function(source.slice(at, source.indexOf("\n}\n", source.indexOf("function tabIcons", at)) + 3) + "\nreturn tabIcons;")();
  const make = (n) => Array.from({ length: n }, (_, i) => ({ path: i === n - 1 ? "settings" : `v${i}`, title: `t${i}` }));
  const five = make(5), six = make(6);
  tabIcons(five); tabIcons(six);
  if (five.some((v) => v.icon)) failures.push("tab icons with five tabs");
  if (six.some((v) => !v.icon) || six[5].icon !== "mdi:tune-variant" || six[5].title !== "t5") failures.push("six tabs: every tab should have an icon and keep its name");
}
// --- the short appliance name (pure helper, taken from the strategy as it is)
const shortApplianceName = (() => {
  const at = source.indexOf("function shortApplianceName");
  return new Function(source.slice(at, source.indexOf("\n}\n", at) + 3) + "\nreturn shortApplianceName;")();
})();
{
  const long = "Heat pump (Maker CS-1 multi-split (3 indoor units), Maker NZ-2)";
  const cases = [["Fridge", "Fridge"], ["Heat pump (Maker X)", "Heat pump (Maker X)"],       // short names are never cut
    [long, "Heat pump"], ["Dishwasher, Maker model 1234 with a long tail", "Dishwasher"],
    ["A".repeat(40), "A".repeat(23) + "…"], ["(Maker CS-1 multi-split of the whole house)", "(Maker CS-1 multi-split…"],
    ["Heat pump with a very long sentence as its name (x)", "Heat pump with a very l…"], ["", ""], [null, ""]];
  for (const [input, want] of cases) if (shortApplianceName(input) !== want) failures.push(`shortApplianceName(${JSON.stringify(input)}) = ${JSON.stringify(shortApplianceName(input))}, expected ${JSON.stringify(want)}`);
  for (const [input] of cases) if (shortApplianceName(input).length > 24) failures.push(`shortApplianceName(${JSON.stringify(input)}) is longer than 24`);
}

// --- views with data: Settings switches, Learning and the question panel
{
  const find = (value, test, out = []) => {
    if (Array.isArray(value)) value.forEach((v) => find(v, test, out));
    else if (value && typeof value === "object") { if (test(value)) out.push(value); Object.values(value).forEach((v) => find(v, test, out)); }
    return out;
  };
  const meter = meterOf();
  for (const language of ["en", "sv", "fi"]) {
    const t = TEXTS[language];
    const out = await strategy.generate({ advanced: true, luxury: true, language }, hassOf(language, [meter]));
    const settings = out.views[out.views.length - 1], learning = out.views.find((v) => v.path === "learning"), appl = out.views[0];
    const cards = settings.sections[0].cards;
    const names = cards.map((c) => c.heading || c.name || "");
    const iF = cards.findIndex((c) => c.heading === t.set_features), iM = cards.findIndex((c) => c.heading === t.set_more);
    if (iF !== 0 || iM < 3) failures.push(`${language}: Features is not above More in Settings (${iF}, ${iM})`);
    const sw = cards.filter((c) => c.entity && c.tap_action && c.tap_action.action === "toggle");
    if (sw.map((c) => c.entity).join() !== "sensor.energy_nilm_learning,sensor.energy_nilm_show_in_dashboard") failures.push(`${language}: Settings switches ${sw.map((c) => c.entity)}`);
    for (const [c, label] of [[sw[0], t.set_learn], [sw[1], t.set_show]]) {
      if (!String(c.name).includes(label + ": ") || !String(c.name).includes(t.set_on) || !String(c.name).includes(t.set_off)) failures.push(`${language}: switch "${label}" lacks the 'Name: On/Off' title`);
    }
    if (!cards.some((c) => c.name === t.set_rooms && c.tap_action.navigation_path === "/config/integrations/integration/cozify")) failures.push(`${language}: no Rooms link in More`);
    // Report a problem: the same button (label, look) in Learning and in Settings
    const rep = (v) => find(v, (c) => c.name === t.set_report && c.type === "custom:button-card");
    const [a1] = rep(settings), [a2] = rep(learning);
    if (!a1 || !a2 || JSON.stringify(a1) !== JSON.stringify(a2)) failures.push(`${language}: Report a problem differs between Learning and Settings`);
    const lt = JSON.stringify(learning);
    if (lt.includes(": Configure") || lt.includes("Configure →")) failures.push(`${language}: Learning still has the long report label`);
    if (!find(learning, (c) => c.name === t.choose_rooms && c.tap_action && c.tap_action.navigation_path === "/config/integrations/integration/cozify").length) failures.push(`${language}: no Choose rooms button in Learning`);
    if (lt.includes("named_appliances")) failures.push(`${language}: Learning still has the Named appliances row`);
    // hints: closed until tapped, with their number
    const hintBody = find(learning, (c) => c.custom_fields && typeof c.custom_fields.body === "string" && c.custom_fields.body.includes("<details>"))[0];
    if (!hintBody) failures.push(`${language}: hints are not collapsed`);
    else {
      const html = new Function("states", "entity", "user", "hass", "variables", "html", hintBody.custom_fields.body.replace(/^\s*\[\[\[/, "").replace(/\]\]\]\s*$/, ""))(
        { "sensor.energy_nilm_status": { state: "ok", attributes: { hints: [
          { name: "Pump", power_w: 300, phases: 1, count: 3 }, { name: "Pump (Maker " + "x".repeat(40) + ")", power_w: 1, phases: null, count: 2 }] } } },
        { entity_id: "sensor.energy_nilm_status", state: "ok", attributes: {} }, {}, { states: {} }, {}, String);
      if (!html.includes(t.hints_n.replace("{0}", "2")) || !html.includes("<details>") || html.includes("<details open")) failures.push(`${language}: the hints summary is wrong: ${html.slice(0, 120)}`);
      if (!html.includes('title="Pump (Maker ') || html.includes("x".repeat(40) + ")</span>")) failures.push(`${language}: a long hint name is not shortened with its full name in the tooltip`);
    }
    // the Last 7 days and this month table: the cost is on every row with energy for the month, or on none
    const period = find(appl, (c) => c.custom_fields && typeof c.custom_fields.body === "string" && c.custom_fields.body.includes(t.p_week + " kWh"))[0];
    if (!period) failures.push(`${language}: no period table`);
    else {
      const render = (month, week = { total_kwh: 20, base_kwh: 3, appliances: [] }) => new Function("states", "entity", "user", "hass", "variables", "html",
        period.custom_fields.body.replace(/^\s*\[\[\[/, "").replace(/\]\]\]\s*$/, ""))(
        {}, { entity_id: "sensor.energy_nilm_today", state: "1", attributes: { currency: "EUR", week, month } }, {}, { states: {} }, {}, String);
      const rows = (html) => html.split("<tr").slice(2).map((r) => ({ text: r.replace(/<[^>]+>/g, " "), eur: r.includes("€") }));
      const base = { total_kwh: 60, base_kwh: 10, appliances: [{ name: "Oven", kwh: 12, cost: 2.4 }, { name: "Fridge", kwh: 8, cost: 1.6 }] };
      const all = rows(render(base));
      if (!all.length || !all.every((r) => r.eur)) failures.push(`${language}: all priced, but not every row has a cost: ${JSON.stringify(all)}`);
      const part = rows(render({ ...base, appliances: [{ name: "Oven", kwh: 12, cost: 2.4 }, { name: "Fridge", kwh: 8, cost: null }] }));
      if (part.some((r) => r.eur)) failures.push(`${language}: a missing cost on one row, but others show one`);
      // not identified: the day-by-day figure from the integration is shown, 6.8 stays 6.8
      const unk = rows(render({ ...base, unknown_kwh: 6.8 })).find((r) => r.text.includes(t.flow_unknown));
      if (!unk || !unk.text.includes(language === "en" ? "6.8" : "6,8")) failures.push(`${language}: not identified does not use unknown_kwh`);
    }
    // the question: suggested names, one Something else button, no always-open form
    const q = JSON.stringify(appl);
    if (!q.includes(t.q_else)) failures.push(`${language}: no "Something else" button in the question`);
    for (const k of ["fix_make", "fix_model", "q_other"]) if (find(appl, (c) => c.type === "entities" && JSON.stringify(c).includes("nilm_make")).length) failures.push(`${language}: the question still has the always-open form (${k})`);
    if (!q.includes(t.q_later) || !q.includes(t.q_never)) failures.push(`${language}: Ask me later / Never ask are not visible`);
  }
}
// Two meters with the same title get numbered tabs.
{
  const same = [meterOf({ entry_id: "e1", title: "Meter" }), meterOf({ entry_id: "e2", title: "Meter" }), meterOf({ entry_id: "e3", title: "Meter" })];
  const out = await strategy.generate({ advanced: false, luxury: false, language: "en" }, hassOf("en", same));
  const titles = out.views.filter((v) => !v.subview).map((v) => v.title).join("|");
  if (titles !== "Meter|Meter (2)|Meter (3)") failures.push(`same titles: ${titles}`);
}
// Several meters (a main meter and a group circuit): every navigate action must open a view that exists (the
// paths carry a per-meter prefix).
for (const luxury of [true, false]) {
  const meters = [meterOf({ entry_id: "e1", title: "Home" }), meterOf({ entry_id: "e2", title: "Heat pump circuit", role: "group" })];
  const out = await strategy.generate({ advanced: true, luxury, language: "en" }, hassOf("en", meters));
  const paths = new Set(out.views.map((v) => v.path));
  let checked = 0;
  const visit = (value) => {
    if (Array.isArray(value)) return value.forEach(visit);
    if (!value || typeof value !== "object") return;
    if (value.action === "navigate" && typeof value.navigation_path === "string") {
      let to = value.navigation_path;
      const m = to.match(/^\s*\[\[\[([\s\S]*)\]\]\]\s*$/);
      if (m) to = new Function(m[1])();
      const [, dash, view] = to.split("/");
      if (dash === window.location.pathname.split("/")[1]) {
        checked += 1;
        if (!paths.has(view)) failures.push(`two houses: ${to} opens no view (views: ${[...paths].join(", ")})`);
      }
    }
    Object.values(value).forEach(visit);
  };
  visit(out);
  walk(out, `two houses/${luxury ? "lux" : "plain"}`);
  if (!checked) failures.push("two houses: no navigate action inside the dashboard found");
  if (![...paths].some((p) => p.endsWith("-learning"))) failures.push("two houses: no per-house learning view");
  if (out.views.length !== 6) failures.push(`two houses: ${out.views.length} views, expected 6`);
  if (![...paths].some((p) => p.endsWith("-settings"))) failures.push("two houses: no per-house settings view");
  // without advanced there is nothing to link to
  const basic = await strategy.generate({ advanced: false, luxury, language: "en" }, hassOf("en", meters));
  if (basic.views.length !== 4) failures.push(`two houses, basic: ${basic.views.length} views, expected 4`);
  walk(basic, `two houses basic/${luxury ? "lux" : "plain"}`);
}
// the texts: the same keys in every language
{
  const start = source.indexOf("const STR = {");
  const STR = new Function(source.slice(start, source.indexOf("\n};\n", start) + 3) + "\nreturn STR;")();
  const en = Object.keys(STR.en).sort().join();
  for (const l of ["sv", "fi"]) if (Object.keys(STR[l]).sort().join() !== en) failures.push(`STR.${l} has other keys than STR.en`);
}
if (failures.length) {
  console.error(`${failures.length} failures (${templates} templates run):\n` + [...new Set(failures)].join("\n"));
  process.exit(1);
}
console.log(`${templates} templates run`);
