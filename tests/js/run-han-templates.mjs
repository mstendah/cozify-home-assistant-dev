// Generates the dashboard in every language, with and without the optional features, and compiles
// and runs every button-card template ([[[ … ]]]) in it against made-up states. A template that
// throws renders nothing, and no Python test can see that. Run: node tests/js/run-han-templates.mjs
const file = new URL("../../custom_components/cozify/frontend/cozify-han-strategy.js", import.meta.url);
const registry = new Map();
globalThis.HTMLElement = class {};
globalThis.window = globalThis;
globalThis.location = { pathname: "/cozify-han/overview" };
globalThis.document = { createElement: () => ({}), querySelector: () => null };
globalThis.customElements = {
  define: (tag, cls) => registry.set(tag, cls),
  get: (tag) => (registry.has(tag) || !tag.includes("cozify") ? (registry.get(tag) ?? true) : undefined),
  whenDefined: async () => true,
};
await import(file);
const strategy = [...registry.entries()].find(([tag]) => tag.startsWith("ll-strategy-dashboard-"))[1];

// every entity key the views read (e.foo, e["foo"], E.foo), enumerable, as dashboard.meters() sends
// them; keys built at run time (cost_${…}) still resolve through the proxy
const source = (await import("node:fs")).readFileSync(file, "utf8");
const keys = [...new Set([...source.matchAll(/\b[eE]\.([a-z][a-z0-9_]*)\b/g), ...source.matchAll(/\be\["([a-z][a-z0-9_]*)"\]/g)]
  .map((m) => m[1]))];
const entities = new Proxy(Object.fromEntries(keys.map((k) => [k, `sensor.han_${k}`])),
  { get: (t, key) => (typeof key === "string" ? (t[key] ?? `sensor.han_${key}`) : undefined) });
const state = (id) => ({ entity_id: id, state: "1", attributes: { unit_of_measurement: "W", friendly_name: id } });
const states = new Proxy({}, { get: (_, id) => (typeof id === "string" ? state(id) : undefined), has: () => true });

const TEXTS = (() => {
  const at = source.indexOf("const STR = {");
  return new Function(source.slice(at, source.indexOf("\n};\n", at) + 3) + "\nreturn STR;")();
})();
const allText = (out) => JSON.stringify(out);
let templates = 0;
const failures = [];
function walk(value, where) {
  if (typeof value === "string") {
    const m = value.match(/^\s*\[\[\[([\s\S]*)\]\]\]\s*$/);
    if (m) {
      templates += 1;
      try { new Function("states", "entity", "user", "hass", "variables", "html", m[1])(states, state("sensor.han_x"), { name: "u" }, { states }, {}, String); }
      catch (err) { failures.push(`${where}: ${err.message}`); }
    }
  } else if (Array.isArray(value)) value.forEach((v, i) => walk(v, `${where}[${i}]`));
  else if (value && typeof value === "object") for (const [k, v] of Object.entries(value)) walk(v, `${where}.${k}`);
}

// docs/UI_STANDARD.md: Settings is the last tab, with Features (the switches and the alarms) and More (Change
// settings, Report a problem when the integration offers it, Notices and repairs), each navigating, and the notes
function checkSettings(view, language, where, report) {
  const t = TEXTS[language], text = allText(view);
  if (view.path !== "settings" || view.title !== t.settings) failures.push(`${where}: the last view is not Settings (${view.path}, ${view.title})`);
  for (const key of ["set_features", "set_more", "set_advanced", "set_sse", "al_fuse", "al_effect", "set_price", "set_configure",
    "set_repairs", "set_note", "disclaimer"]) {
    if (!text.includes(JSON.stringify(t[key]).slice(1, -1))) failures.push(`${where}: Settings lacks ${key}`);
  }
  if (text.includes(JSON.stringify(t.set_report).slice(1, -1)) !== report) failures.push(`${where}: Report a problem ${report ? "missing" : "shown"}`);
  if (!text.includes("/config/repairs") || !text.includes("/config/integrations/integration/cozify")) failures.push(`${where}: Settings links do not navigate`);
  for (const key of ["setting_dashboard_advanced", "setting_prefer_sse", "alarm_fuse", "alarm_effect"]) {
    if (!text.includes(`sensor.han_${key}`)) failures.push(`${where}: Settings does not use ${key}`);
  }
}

if (keys.length < 15) failures.push(`only ${keys.length} entity keys found in the strategy`);
for (const language of ["en", "fi", "sv"]) {
  for (const on of [true, false]) {
    // the shape of dashboard.meters()
    const meter = { entry_id: "e1", title: "Koti", host: "192.0.2.10", loaded: true, learning: on, test: false, report: on,
      setup: on, sse: on, pricing: { configured: on, tariffs: on, low: 10, high: 20, cheap_hours: 3 },
      entities, appliances: on ? ["sensor.han_fridge"] : [], seed_names: on ? [{ sv: "Kylskåp", fi: "Jääkaappi", en: "Fridge" }] : [] };
    const hass = { language, locale: { language }, states, user: { is_admin: true },
      callWS: async () => ({ meters: [meter] }) };
    const out = await strategy.generate({ advanced: true, language }, hass);
    // overview, cost, technology, diagnostics (the appliances are in the learning's own dashboard), Settings last
    const where = `${language}/${on ? "all" : "minimal"}`;
    if (out.views.map((v) => v.path).join() !== "overview,cost,technology,diagnostics,settings") failures.push(`${where}: views ${out.views.map((v) => v.path)}`);
    if (out.views.some((v) => v.icon)) failures.push(`${where}: tab icons with fewer than six tabs`);
    checkSettings(out.views[out.views.length - 1], language, where, on);
    // an alarm shows on the Overview while it is on (a conditional card on the alarm sensor)
    if (!allText(out.views[0]).includes('"entity":"sensor.han_alarm_fuse"') || !allText(out.views[0]).includes("sensor.han_alarm_effect")) failures.push(`${where}: no alarm cards on the Overview`);
    walk(out, where);
    // without the advanced option and without the switch: Settings is still there, and still last
    const basic = await strategy.generate({}, hass);
    if (basic.views.map((v) => v.path).join() !== "overview,cost,settings") failures.push(`${where}: basic views ${basic.views.map((v) => v.path)}`);
    // the switch on the Settings tab (the payload's advanced) adds them without the dashboard option
    const switched = await strategy.generate({}, { ...hass, callWS: async () => ({ meters: [{ ...meter, advanced: true }] }) });
    if (switched.views.length !== 5) failures.push(`${where}: the advanced switch gave ${switched.views.length} views`);
    walk(basic, `${where}/basic`);
    // without button-card: the built-in cards
    const plain = await strategy.generate({ advanced: true, luxury: false }, hass);
    if (plain.views.map((v) => v.path).join() !== "overview,cost,technology,diagnostics,settings") failures.push(`${where}/plain: views ${plain.views.map((v) => v.path)}`);
    checkSettings(plain.views[plain.views.length - 1], language, `${where}/plain`, on);
    if (!allText(plain.views[0]).includes("sensor.han_alarm_fuse")) failures.push(`${where}/plain: no alarm cards on the Overview`);
    walk(plain, `${where}/plain`);
  }
}
// The dashboard has no language of its own: a stored one is ignored, Home Assistant's language is followed
// and English is the fallback when it is not offered.
for (const [stored, locale, want] of [["fi", "sv", "sv"], ["sv", "fi", "fi"], ["fi", "de", "en"], ["xx", "en", "en"], [undefined, "sv-FI", "sv"]]) {
  const meter = { entry_id: "e1", title: "Home", host: "192.0.2.10", loaded: true, test: false, report: true, sse: true,
    pricing: { configured: true, tariffs: false, low: 10, high: 20, cheap_hours: 3 }, entities };
  const hass = { language: locale, locale: { language: locale }, states, user: { is_admin: true }, callWS: async () => ({ meters: [meter] }) };
  const out = await strategy.generate({ language: stored }, hass);
  if (out.views[0].title !== TEXTS[want].overview || out.views[out.views.length - 1].title !== TEXTS[want].settings) {
    failures.push(`stored ${stored} with Home Assistant in ${locale}: tabs "${out.views.map((v) => v.title)}", expected ${want}`);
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
// the texts: the same keys in every language
{
  const en = Object.keys(TEXTS.en).sort().join();
  for (const l of ["sv", "fi"]) if (Object.keys(TEXTS[l]).sort().join() !== en) failures.push(`STR.${l} has other keys than STR.en`);
}
// Several HANs: every navigate action must open a view that exists (the paths carry a per-HAN prefix).
{
  const house = (entry_id, title) => ({ entry_id, title, host: "192.0.2.10", loaded: true, learning: false,
    test: false, report: false, setup: true, sse: true, pricing: { configured: true, tariffs: false, low: 10, high: 20, cheap_hours: 3 },
    entities, appliances: [], seed_names: [] });
  const hass = { language: "en", locale: { language: "en" }, states, user: { is_admin: true },
    callWS: async () => ({ meters: [house("e1", "Cozify HAN"), house("e2", "Cozify HAN SN-A01-0000")] }) };
  const out = await strategy.generate({ advanced: true, language: "en" }, hass);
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
  if (!checked) failures.push("two houses: no navigate action inside the dashboard found");
  if (![...paths].some((p) => p.endsWith("-settings"))) failures.push("two houses: no per-house settings view");
  if (![...paths].some((p) => p.endsWith("-diagnostics"))) failures.push("two houses: no per-house diagnostics view");
}

// The number format: one decimal mark (that of the language) and fixed decimals, for gauges and cards alike.
{
  const at = source.indexOf("function fmtNum(");
  const fmtNum = new Function(source.slice(at, source.indexOf("\n}\n", at) + 3) + "\nreturn fmtNum;")();
  const eq = (got, want, what) => { if (got !== want) failures.push(`${what}: "${got}" instead of "${want}"`); };
  eq(fmtNum(1.5, 1, "en"), "1.5", "fmtNum en");
  eq(fmtNum(1.5, 1, "sv"), "1,5", "fmtNum sv");
  eq(fmtNum(1.5, 1, "fi"), "1,5", "fmtNum fi");
  eq(fmtNum(1.1, 1, "sv"), "1,1", "fmtNum 1,10 becomes one decimal");
  eq(fmtNum(2, 1, "en"), "2.0", "fmtNum pads");
  eq(fmtNum("3.14159", 2, "en"), "3.14", "fmtNum string");
  eq(fmtNum(12.34, 0, "en"), "12", "fmtNum no decimals");
  eq(fmtNum(NaN, 1, "en"), "–", "fmtNum NaN");
  eq(fmtNum("unavailable", 1, "en"), "–", "fmtNum unavailable");
  eq(fmtNum(null, 1, "en"), "–", "fmtNum null");
  // the dashboards never format with toFixed + replace any more
  if (/toFixed\([^)]*\)\.replace\(/.test(source)) failures.push("toFixed(...).replace(...) is still used for a number format");
  // Report a problem: the same button in Diagnostics and Settings
  for (const language of ["en", "sv", "fi"]) {
    const out = await strategy.generate({ luxury: true, advanced: true }, { language, locale: { language }, states, user: { is_admin: true },
      callWS: async () => ({ meters: [{ entry_id: "e1", title: "Home", host: "192.0.2.10", loaded: true, test: false, report: true, advanced: true, sse: true,
        setup: true, pricing: { configured: true, tariffs: false, low: 10, high: 20, cheap_hours: 3 }, fuse: 25, entities }] }) });
    const reports = [];
    const find = (v) => { if (Array.isArray(v)) v.forEach(find); else if (v && typeof v === "object") {
      if (v.type === "custom:button-card" && v.name === TEXTS[language].set_report) reports.push(v);
      Object.values(v).forEach(find); } };
    find(out);
    if (reports.length < 2) failures.push(`${language}: Report a problem is not in both Diagnostics and Settings (${reports.length})`);
    else if (new Set(reports.map((r) => JSON.stringify(r))).size !== 1) failures.push(`${language}: the Report a problem buttons differ`);
    if (JSON.stringify(out).includes(": Configure")) failures.push(`${language}: instruction-style report label`);
  }
}
if (failures.length) {
  console.error(`${failures.length} of ${templates} templates throw:\n` + [...new Set(failures)].join("\n"));
  process.exit(1);
}
console.log(`${templates} templates run`);
