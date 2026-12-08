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
  "nilm_edit_type_custom"];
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
const meterOf = ({ entry_id = "e1", title = "Koti", learning = true, elsewhere = false, setup = true, phases = false, source = "cozify_han" } = {}) => ({
  entry_id, title, source, loaded: true, learning, learning_elsewhere: elsewhere, test: false, report: true, setup,
  meter: phases ? { power: ["sensor.l1", "sensor.l2", "sensor.l3"], total: null, price: null }
    : { power: ["sensor.power"], total: "sensor.power", price: "sensor.price" },
  entities, appliances: learning ? ["binary_sensor.energy_fridge", "binary_sensor.energy_sauna"] : [],
  seed_names: [{ sv: "Kylskåp", fi: "Jääkaappi", en: "Fridge" }],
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
        ["off", meterOf({ learning: false })], ["elsewhere", meterOf({ learning: false, elsewhere: true })]]) {
        const where = `${language}/${luxury ? "lux" : "plain"}/${advanced ? "advanced" : "basic"}/${label}`;
        const out = await strategy.generate({ advanced, luxury, language }, hassOf(language, [meter]));
        const paths = out.views.map((v) => v.path);
        const want = advanced ? ["appliances", "learning", "settings"] : ["appliances", "settings"];   // Settings is always last
        if (paths.join() !== want.join()) failures.push(`${where}: views ${paths.join(", ")}, expected ${want.join(", ")}`);
        if (out.title !== "Cozify Energy") failures.push(`${where}: title ${out.title}`);
        checkSettings(out.views[out.views.length - 1], language, where, true);
        if (out.views.some((v) => v.icon)) failures.push(`${where}: tab icons with fewer than six tabs`);
        if (label === "elsewhere" && !allText(out.views).includes(TEXTS[language].learning_elsewhere)) failures.push(`${where}: no learning_elsewhere text`);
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
// Several houses: every navigate action must open a view that exists (the paths carry a per-house prefix).
for (const luxury of [true, false]) {
  const meters = [meterOf({ entry_id: "e1", title: "Home" }), meterOf({ entry_id: "e2", title: "Cottage", learning: false, elsewhere: true })];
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
