// Generates the Cozify HUB dashboard in every language, with and without the advanced tabs, the luxury cards,
// read-only mode and the problem report, and compiles and runs every button-card template ([[[ … ]]]) in it
// against made-up states. A template that throws renders nothing, and no Python test can see that.
// Run: node tests/js/run-hub-templates.mjs
import { readFileSync } from "node:fs";

const file = new URL("../../custom_components/cozify/frontend/cozify-hub-strategy.js", import.meta.url);
const registry = new Map();
globalThis.HTMLElement = class {};
globalThis.window = globalThis;
globalThis.location = { pathname: "/cozify-hub/home" };
Object.defineProperty(globalThis, "navigator", { value: { language: "sv" }, configurable: true }); // the browser says Swedish: the language of Home Assistant must win
globalThis.document = { createElement: () => ({}), querySelector: () => null };
let luxury = true;
globalThis.customElements = {
  define: (tag, cls) => registry.set(tag, cls),
  get: (tag) => (tag === "button-card" ? luxury || undefined : registry.get(tag)),
  whenDefined: () => new Promise(() => {}),
};
await import(file);
const strategy = registry.get("ll-strategy-dashboard-cozify-hub");
if (!strategy) throw new Error("the strategy is not registered");

// every role the strategy reads, as hub/dashboard.py sends them (one device that has them all)
const source = readFileSync(file, "utf8");
const list = (name) => JSON.parse(source.match(new RegExp(`const ${name} = (\\[[^\\]]*\\])`, "s"))[1].replace(/\s+/g, " "));
const roles = [...new Set(["CONTROL_KEYS", "STATUS_KEYS", "BADGE_KEYS", "MEASURE_KEYS", "BINARY_KEYS"].flatMap(list)
  .concat(["reachable", "battery_low"]))];
if (roles.length < 25) throw new Error(`only ${roles.length} roles found in the strategy`);
const domain = (role) => ({ light: "light", switch: "switch", climate: "climate", cover: "cover", fan: "fan", valve: "valve" }[role]
  ?? (["motion", "contact", "moisture", "smoke", "siren", "twilight", "power", "reachable", "battery_low"].includes(role) ? "binary_sensor" : "sensor"));
const entitiesOf = (prefix) => Object.fromEntries(roles.map((r) => [r, `${domain(r)}.${prefix}_${r}`]));

const hub = (entry_id, title, over = {}) => ({
  entry_id, title, hub_id: `hub-${entry_id}`, host: "192.0.2.75", loaded: true, read_only: false, invert_covers: true,
  version: "1.14.12.20", hub_key_expires: 1893456000, cloud_token_expires: 1893456000,
  hub: { connection: "sensor.hub_connection", access_mode: "sensor.hub_access_mode", version: "sensor.hub_version",
    spec_revision: "sensor.hub_spec_revision", read_only: "switch.hub_read_only" },
  rules: ["switch.hub_rule_1", "binary_sensor.hub_rule_2"], scenes: ["scene.evening", "scene.morning"],
  devices: [
    { device_id: "d1", id: "uuid-1", name: "Everything", area: "Kitchen", area_icon: "mdi:stove", entities: entitiesOf("all") },
    { device_id: "d2", id: "uuid-2", name: "Plug", area: null, area_icon: null,
      entities: { switch: "switch.plug", active_power: "sensor.plug_active_power", reachable: "binary_sensor.plug_reachable" } },
    { device_id: "d3", id: "uuid-3", name: "Meter", area: "Hall", area_icon: null, entities: { active_power: "sensor.meter_active_power" } },
    { device_id: "d4", id: "uuid-4", name: "Fridge", area: "Kitchen", area_icon: null,
      entities: { temperature: "sensor.fridge_temperature", humidity: "sensor.fridge_humidity" } },
    { device_id: "d5", id: "uuid-5", name: "", area: "Hall", area_icon: null, entities: { temperature: "sensor.unnamed_temperature" } },
  ],
  ...over,
});

const ids = new Set();
const collect = (o) => {
  if (typeof o === "string") { if (/^[a-z_]+\.[a-z0-9_]+$/.test(o)) ids.add(o); }
  else if (Array.isArray(o)) o.forEach(collect);
  else if (o && typeof o === "object") Object.values(o).forEach(collect);
};

// the states a template may meet: on and off, a number, and an entity that does not answer
const VARIANTS = [
  { state: "on", attributes: { brightness: 128, current_position: 40, hvac_action: "heating", current_temperature: 21.5,
    temperature: 22, preset_mode: "home", percentage: 40, unit_of_measurement: "W", last_seen: "2030-01-01T10:00:00+00:00",
    inputs: { a: ["uuid-1"] }, outputs: { devices: ["uuid-2", "uuid-3", "uuid-4"] }, friendly_name: "Cozify HUB Rule: Night" } },
  { state: "off", attributes: { hvac_action: "idle", unit_of_measurement: "kWh" } },
  { state: "1234.5", attributes: { unit_of_measurement: "W", current_position: 0 } },
  { state: "101325", attributes: { unit_of_measurement: "Pa" } },
  { state: "unavailable", attributes: {} },
  { state: "unknown", attributes: {} },
];
const statesFor = (variant) => Object.fromEntries([...ids].map((id) => [id, { entity_id: id, ...variant, attributes: { ...variant.attributes } }]));

let templates = 0;
const failures = [];
function walk(value, where, variant, states) {
  if (typeof value === "string") {
    const m = value.match(/^\s*\[\[\[([\s\S]*)\]\]\]\s*$/);
    if (m) {
      templates += 1;
      // button-card gives a template the state of the card's entity
      const entity = { entity_id: "x", ...variant, attributes: { ...variant.attributes } };
      try { new Function("states", "entity", "user", "hass", "variables", "html", m[1])(states, entity, { name: "u" }, { states }, {}, String); }
      catch (err) { failures.push(`${where}: ${err.message}`); }
    }
  } else if (Array.isArray(value)) value.forEach((v, i) => walk(v, `${where}[${i}]`, variant, states));
  else if (value && typeof value === "object") for (const [k, v] of Object.entries(value)) walk(v, `${where}.${k}`, variant, states);
}

// every navigate action must open a view that exists, or a page of Home Assistant
function checkNavigation(out, where) {
  const paths = new Set(out.views.map((v) => v.path));
  const visit = (value) => {
    if (Array.isArray(value)) return value.forEach(visit);
    if (!value || typeof value !== "object") return;
    if (value.action === "navigate" && typeof value.navigation_path === "string") {
      const [, first, view] = value.navigation_path.split("/");
      if (first === "cozify-hub" && !paths.has(view)) failures.push(`${where}: ${value.navigation_path} opens no view (${[...paths].join(", ")})`);
      if (first !== "cozify-hub" && first !== "config") failures.push(`${where}: unexpected path ${value.navigation_path}`);
    }
    Object.values(value).forEach(visit);
  };
  visit(out);
}

const TABS = { normal: ["home", "sensors", "settings"], advanced: ["home", "sensors", "rules", "technology", "diagnostics", "settings"] };
const HOME_TITLES = { en: "Home", sv: "Hem", fi: "Koti" };
for (const language of ["en", "sv", "fi"]) {
  for (const lux of [true, false]) {
    for (const advanced of [true, false]) {
      for (const read_only of [true, false]) {
        for (const problem_report of [true, false]) {
          luxury = lux;
          // a stored `language` in the dashboard config must be ignored, and the browser's language too
          const hass = { language, locale: { language }, states: {}, user: { is_admin: true },
            callWS: async () => ({ hubs: [hub("e1", "Cozify HUB", { read_only })], problem_report }) };
          const where = `${language}/${lux ? "lux" : "plain"}/${advanced ? "advanced" : "normal"}/${read_only ? "ro" : "rw"}/${problem_report ? "report" : "noreport"}`;
          const first = await strategy.generate({ advanced, luxury: lux, language: language === "en" ? "sv" : "en" }, { ...hass, states: {} });
          const want = TABS[advanced ? "advanced" : "normal"];
          const got = first.views.map((v) => v.path);
          if (JSON.stringify(got) !== JSON.stringify(want)) failures.push(`${where}: views ${got}, expected ${want}`);
          if (first.views[0].title !== HOME_TITLES[language]) failures.push(`${where}: Home tab is "${first.views[0].title}"`);
          // tabs are text; icons only from six tabs up
          if (first.views.some((v) => ("icon" in v) !== advanced)) failures.push(`${where}: tab icons wrong`);
          ids.clear(); collect(first); collect(hub("e1", "x"));
          for (const variant of VARIANTS) {
            const states = statesFor(variant);
            const out = await strategy.generate({ advanced, luxury: lux }, { ...hass, states });
            walk(out, `${where}/${variant.state}`, variant, states);
          }
          checkNavigation(first, where);
          const settings = first.views.at(-1);
          const text = JSON.stringify(settings);
          if (!text.includes("/config/repairs") || !text.includes("/config/integrations/integration/cozify")) failures.push(`${where}: Settings links missing`);
          if (text.includes("Report a problem") === false && language === "en" && problem_report) failures.push(`${where}: no report link`);
          if (language === "en" && !problem_report && text.includes("Report a problem")) failures.push(`${where}: report link without the flag`);
          if (!text.includes("hub_read_only")) failures.push(`${where}: no read-only switch in Settings`);
          if (lux !== text.includes("custom:button-card")) failures.push(`${where}: luxury cards mismatch`);
        }
      }
    }
  }
}
luxury = true;
// Several hubs: the dashboard follows entry_id; a hub that answers nothing gives the "no hub" page.
{
  const hass = { language: "en", locale: { language: "en" }, states: {}, callWS: async () => ({ hubs: [hub("e1", "Home"), hub("e2", "Cottage")] }) };
  const out = await strategy.generate({ entry_id: "e2", advanced: true }, hass);
  if (out.title !== "Cottage") failures.push(`two hubs: title "${out.title}"`);
  const empty = await strategy.generate({}, { ...hass, callWS: async () => ({ hubs: [] }) });
  if (!JSON.stringify(empty).includes("No Cozify HUB found")) failures.push("no hub: text missing");
  const failed = await strategy.generate({}, { ...hass, callWS: async () => { throw new Error("x"); } });
  if (!JSON.stringify(failed).includes("No Cozify HUB found")) failures.push("websocket failure: text missing");
}

// Pure helpers, taken from the source: relative last-seen time, scene order, rule names.
{
  const fn = (name) => { const at = source.indexOf(`function ${name}(`); return source.slice(at, source.indexOf("\n}\n", at) + 3); };
  const { relTime, orderScenes, stripRuleWord } = new Function(`${fn("relTime")}\nconst HOME_WORD = ${source.match(/const HOME_WORD = (.*);/)[1]};\n${fn("orderScenes")}\n${fn("stripRuleWord")}\nreturn { relTime, orderScenes, stripRuleWord };`)();
  const eq = (got, want, what) => { if (got !== want) failures.push(`${what}: "${got}" instead of "${want}"`); };
  const now = new Date(2026, 11, 10, 12, 0), at = (d, h, m) => new Date(2026, 11, d, h, m).toISOString();
  eq(relTime(at(10, 3, 0), now, "en"), "today 03:00", "relTime today");
  eq(relTime(at(9, 22, 10), now, "en"), "yesterday 22:10", "relTime yesterday");
  eq(relTime(at(8, 22, 10), now, "en"), "2 days ago", "relTime 2 days");
  eq(relTime(at(1, 22, 10), now, "en"), "9 days ago", "relTime 9 days");
  eq(relTime(at(8, 22, 10), now, "sv"), "för 2 dagar sedan", "relTime sv");
  eq(relTime(at(8, 22, 10), now, "fi"), "2 päivää sitten", "relTime fi");
  eq(relTime(at(10, 13, 0), now, "en"), "today 13:00", "relTime a little ahead");
  eq(relTime("", now, "en"), "", "relTime empty");
  eq(relTime("not a time", now, "en"), "", "relTime invalid");
  const scenes = (names) => orderScenes(names.map((n) => ({ id: `scene.${n.toLowerCase().replace(/\W+/g, "_")}`, name: n })), "en");
  eq(scenes(["AWAY", "Dimmed", "HOME"]).join(), "scene.home,scene.away,scene.dimmed", "scene order");
  eq(scenes(["Zeta", "alpha", "Beta"]).join(), "scene.alpha,scene.beta,scene.zeta", "scene order without home");
  eq(orderScenes([{ id: "scene.x_home", name: "Evening" }, { id: "scene.a", name: "Away" }], "en").join(), "scene.x_home,scene.a", "scene id with home");
  eq(orderScenes([{ id: "scene.a", name: "Away" }, { id: "scene.k", name: "Koti" }], "fi").join(), "scene.k,scene.a", "scene Finnish home");
  eq(stripRuleWord("Rule: Damage prevention"), "Damage prevention", "rule word");
  eq(stripRuleWord("(dev) Rule: Damage prevention off by power current"), "(dev) Damage prevention off by power current", "rule word after (dev)");
  eq(stripRuleWord("Damage prevention"), "Damage prevention", "rule without the word");
  {
    const { shortName } = new Function(`${fn("stripRuleWord")}\n${fn("shortName")}\nreturn { shortName };`)();
    const hass = { states: { "switch.r": { attributes: { friendly_name: "Cozify Hub Home, Mikael (dev) Rule: Fridge too warm" } } } };
    eq(shortName(hass, "switch.r", { title: "Cozify Hub Home, Mikael (dev)" }, true), "Fridge too warm", "rule name, hub name stripped");
    eq(shortName(hass, "switch.r", { title: "Cozify Hub Upstairs, Mikael" }, true), "(dev) Fridge too warm", "rule name after the entry was renamed");
  }
}
const STRINGS = (() => { const at = source.indexOf("const STR = {"); return new Function(source.slice(at, source.indexOf("\n};\n", at) + 3) + "\nreturn STR;")(); })();
// One Report a problem look in Diagnostics and Settings; one rule per line; two sensor tiles per row.
for (const language of ["en", "sv", "fi"]) {
  const hass = { language, locale: { language }, states: {}, callWS: async () => ({ hubs: [hub("e1", "Home")], problem_report: true }) };
  const out = await strategy.generate({ advanced: true, luxury: true }, hass);
  const reports = [];
  const find = (v) => { if (Array.isArray(v)) v.forEach(find); else if (v && typeof v === "object") {
    if (v.type === "custom:button-card" && v.tap_action?.navigation_path === "/config/integrations/integration/cozify" && v.icon === "mdi:email-fast-outline") reports.push(v);
    Object.values(v).forEach(find); } };
  find(out);
  const diagnostics = JSON.stringify(out.views.find((v) => v.path === "diagnostics")), settings = JSON.stringify(out.views.at(-1));
  const label = STRINGS[language].report_problem;
  if (!diagnostics.includes(JSON.stringify(label).slice(1, -1)) || !diagnostics.includes("129,199,132")) failures.push(`${language}: Diagnostics report button differs`);
  if (reports.length !== 2) failures.push(`${language}: ${reports.length} identical report buttons instead of 2`);
  else if (JSON.stringify(reports[0]) !== JSON.stringify(reports[1])) failures.push(`${language}: report buttons differ`);
  if (!settings.includes("129,199,132")) failures.push(`${language}: Settings report button missing`);
  const rules = JSON.stringify(out.views.find((v) => v.path === "rules"));
  if (!rules.includes('"columns":"full"')) failures.push(`${language}: rules are not full width`);
  if (JSON.stringify(out.views.find((v) => v.path === "sensors")).includes('"type":"grid","columns":2')) failures.push(`${language}: sensors still in a nested grid`);
}
if (failures.length) {
  console.error(`${failures.length} problems in ${templates} templates:\n` + [...new Set(failures)].join("\n"));
  process.exit(1);
}
console.log(`${templates} templates run`);
