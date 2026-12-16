/*
 * Cozify HAN: a ready-made dashboard.
 *
 * Served by the integration and loaded on every page. From Home Assistant 2026.5
 * it is offered under Community dashboards when adding a dashboard. On older
 * versions use:   strategy:
 *                   type: custom:cozify-han
 *
 * Options (Edit dashboard -> the strategy editor, or YAML):
 *   advanced: false   true adds the Technology and Diagnostics tabs (also set by the switch on the Settings tab)
 *   luxury:   true    glowing cards when button-card is installed (from the Marketplace);
 *                     built-in cards otherwise
 *   entry_id:         which meter, when there are several
 *
 * The entities are looked up with the websocket command cozify/han_dashboard,
 * so renaming them does not break the dashboard.
 */
// Loaded with this file's own "?v=<version>", so that a browser never keeps an old copy of it.
const { costView, PERIODS: COST_PERIODS } = await import(`./cost_view.js${new URL(import.meta.url).search}`);

const TYPE = "cozify-han";
const DOMAIN = "cozify";
const WS = `${DOMAIN}/han_dashboard`;

const STR = {
  en: {
    overview: "Overview", appliances: "Appliances", tech: "Technology", diagnostics: "Diagnostics",
    power_now: "Power", price_now: "Price", phase_max: "Phases",
    phases: "Phase currents", phase: "Phase", price_power: "Price and power, today",
    per_day: "Consumption per day", power_24h: "Power, 24 h",
    running: "Recognised appliances", none_named: "No appliances named yet. Name an event below and it gets its own card here.",
    name_events: "Name events", pick: "Event to name", name: "Name", category: "Category",
    do_name: "Name it", do_ignore: "Ignore", unknown: "Unknown events",
    unknown_help: "Pick an event, write what it was and press Name it. Give the same name to the same appliance, even if the power differs.",
    no_unknown: "No unknown events right now.",
    learning_off: "Appliance learning is off",
    learning_off_text: "Turn it on to see which appliances are running: **Settings → Devices & services → Cozify HAN → Configure → Appliance learning**. Everything stays in your Home Assistant.",
    integration: "Integration", webui: "HAN WebUI", learn_history: "Learn from history",
    learn_confirm: "Look through the last 7 days of history for appliances? It takes a few minutes and sends no notifications.",
    learning_running: "Learning…", days: "days",
    live: "Live stream (SSE)", sse_off: "The live stream is off in the integration options.",
    source: "Data source", sse: "Live stream (SSE)", polling: "Polling (fallback)", stream_status: "Stream status",
    messages: "Messages since start", reconnects: "Reconnects", last_message: "Last message", last_error: "Last error",
    st_connected: "connected", st_unsupported: "not in firmware", st_error: "error, retrying", st_starting: "starting", st_stopped: "stopped",
    sse_or_polling: "SSE or polling, 24 h",
    learning: "Learning", unknown_cycles: "Unknown cycles", auto: "Recognised automatically", labelled: "Named by you",
    masked: "Masked (EV etc.)", ignored: "Ignored", followed: "Followed devices", power_w: "power",
    temperature: "temperature", switches: "switches/climate", subtracted: "Subtracted power now",
    named: "Named appliances", model: "Trained model", loaded: "loaded", none: "none",
    history_running: "Learning from history", day_of: "day {0} of {1}", cycles_so_far: "cycles so far", started: "started",
    history_last: "Last learning from history", cycles: "cycles", unknown_l: "unknown", known_l: "already known",
    metered: "Metered devices", device: "Device", now: "Now", status: "Status", subtracting: "subtracted",
    learning_n: "learning", mirror: "the meter itself", no_metered: "No metered devices found.",
    hints: "Hints", phase_short: "phase",
    
    
    
    connection: "Connection", voltage: "Voltage", energy: "Energy",
    import_total: "Imported", export_total: "Exported", peak_import: "Peak import", device_info: "Device",
    cloud_7d: "Cloud connection, 7 days", max: "Max",
    no_meter: "No Cozify HAN found. Add the integration first.",
    settings: "Settings", set_on: "On", set_off: "Off", set_features: "Features", set_more: "More",
    set_advanced: "Advanced view", set_advanced_d: "Shows the Technology and Diagnostics tabs.",
    set_sse: "Live stream", set_sse_d: "Readings arrive at once when the HAN supports it.",
    set_alarms: "Alarms", al_fuse: "Fuse overload", al_effect: "Demand charge alarm", al_warning: "warning", al_alarm: "alarm", al_of: "of",
    al_warns: "Warns at", al_fuse_d: "of the main fuse. Tap to change.", al_limit: "Limit", al_month: "highest of the month",
    al_own: "your own limit", al_proj: "now heading for",
    set_price: "Price", set_margin: "margin", set_tax: "tax", set_fees: "fees",
    set_configure: "Change settings", set_configure_d: "Price and tariffs, update interval, alarm limits, entity names",
    set_report: "Report a problem", set_report_d: "A finished mail to support",
    set_repairs: "Notices and repairs", set_repairs_d: "Things that need your attention",
    set_note: "Changing Advanced or Live stream reloads the integration for a moment. Refresh the page after changing Advanced.",
    opt_advanced: "Advanced: Technology and Diagnostics tabs", opt_luxury: "Luxury cards (needs button-card from the Marketplace)",
    opt_entry_id: "Meter",
    when: "When", suggestion: "Suggestion", phases_tbl: "Phases",
    n_conf_online: "Cloud", n_conf_v: "Firmware", n_ip_address: "IP address", n_conf_wifi_ssid: "Wi-Fi",
    n_serial_number: "Serial number", n_mac_address: "MAC", n_conf_fuse: "Main fuse", n_conf_channel: "Update channel",
    n_conf_timezone: "Time zone", n_ts: "Last reading",
    meter_down: "Meter not answering", stream_down: "Live stream down", 
    
    q_title: "What was it?", 
    u_title: "How it is used", u_runs: "Runs about {0} times a day", u_runs_rare: "Has run {0} times in two weeks", u_len: "for about {0} each time", u_every: "about every {0}", u_power: "draws about {0}", u_phase1: "on one phase", u_phaseN: "on {0} phases", u_instant: "starts at full power at once", u_ramps: "ramps up slowly", u_resistive: "pure heat (no motor)", u_motor: "has a motor or compressor", u_part_night: "mostly at night", u_part_morning: "mostly in the morning", u_part_day: "mostly in the daytime", u_part_evening: "mostly in the evening", u_last: "Latest starts", u_none: "Not enough runs yet to describe how it is used.", u_min: "min", u_h: "h", u_use: "Consumption",
    setup_hint: "Get started: three questions about your home", d_tap: "Tap an appliance for its consumption and cost.", d_now: "Now", d_today: "Today", d_week: "7 days", d_month: "This month", d_measured: "Measured by the device itself", d_derived: "Seen in its own temperature", d_named: "Named by you", d_guess: "A guess: confirm it if it is right", 
    flow_base: "Always on", period_title: "Last 7 days and this month", p_week: "7 days", p_month: "Month", p_none: "Collected from today on. Come back tomorrow.", per_total: "Total", fix_new: "New name", fix_rename: "Rename", fix_confirm: "It is right", fix_remove: "Remove", fix_wrong: "Wrong or unknown", fix_wrong_q: "Is the guess wrong, or do you not know what this is? These events are asked about again, and this guess is not made for this kind of consumption any more.", fix_remove_q: "Remove this appliance? Its events are asked about again.", misplaced: "The meter never reacts to {0} devices. Are they in the right rooms? (Configure → House and rooms)",
    q_started: "something started that drew", q_for: "for", q_times: "This has happened {0} times lately. Name it once and all of them are named.", q_tap: "Tap what it was:", q_other: "Something else? Write its name", q_save: "Save name", q_later: "Ask me later", q_never: "Never ask about this", q_done: "All caught up. New events show up here when something unknown starts.", q_phase1: "one phase", q_phaseN: "{0} phases",
    cost_tab: "Cost", cost_total: "TOTAL COST", cost_period: "Period", cost_charts: "Consumption and price", cost_history: "History", cost_collecting: "collecting history", cost_per_day: "Cost per day", cost_per_week: "Cost per week", cost_per_month: "Cost per month", price_power_t: "Power and price", power_per_phase: "Power per phase", cp_today: "Today", cp_24h: "24 h", cp_7d: "7 d", cp_month: "Month", cp_year: "Year", cpt_today: "TODAY", cpt_24h: "LAST 24 H", cpt_7d: "LAST 7 DAYS", cpt_month: "THIS MONTH", cpt_year: "THIS YEAR", disclaimer: "Cozify supports this integration on a best-effort basis. It is a contribution to the ecosystem by Cozify and open to the community for further development.", today_flow: "Where the electricity went today", flow_title: "Where it went", flow_week: "7 days", flow_month: "Month", flow_unknown: "Not identified", flow_known: "identified", flow_none: "No consumption measured yet today", flow_total: "Today",
    
    q_waiting: "{0} more waiting", q_today: "Today", q_yesterday: "Yesterday", q_min: "min", 
    running_w: "Running", off_w: "Off", today_w: "today", needs_attention: "Needs attention", all_ok: "Everything works",
    cloud_offline: "Not connected to the Cozify cloud", voltage_out: "{0}: voltage {1} V", near_fuse: "{0}: {1} A of the {2} A fuse",
    stream_err: "Live stream: {0}", meter_err: "The meter does not answer", followed_more: "{0} more devices followed, not yet used",
    phases_w: "Phases", fuse_w: "fuse", kw_axis: "kW", price_axis: "c/kWh",
    
    cheap_chip: "Cheap electricity now", price_panel: "Price and cost", p_energy: "Energy", p_spot: "Spot", p_margin: "Margin",
    p_transfer: "Transfer", p_tax: "Tax", p_total: "Total now", cost_today: "Cost today", cost_month: "Cost this month",
    fees_incl: "of which fixed fees", cheapest: "Cheapest {0} h start", 
    t_flat: "Flat", t_day: "Day", t_night: "Night", t_winter_day: "Winter day", t_other_time: "Other time",
    price_setup: "Add transfer, tax and margin under Settings → Devices & services → Cozify → Configure → Price and tariffs to see the real price and cost.",
    strategy_desc: "Power, price, cost and phases of a Cozify HAN, and the appliances it recognises. Switch on Advanced for technology and diagnostics.",
  },
  sv: {
    overview: "Översikt", appliances: "Apparater", tech: "Teknik", diagnostics: "Diagnostik",
    power_now: "Effekt", price_now: "Elpris", phase_max: "Fas max",
    phases: "Fasström", phase: "Fas", price_power: "Pris och effekt i dag",
    per_day: "Förbrukning per dygn", power_24h: "Effekt, 24 h",
    running: "Igenkända apparater", none_named: "Inga apparater döpta ännu. Döp en händelse nedan så får den ett eget kort här.",
    name_events: "Döp händelser", pick: "Händelse att döpa", name: "Namn", category: "Kategori",
    do_name: "Döp", do_ignore: "Ignorera", unknown: "Okända händelser",
    unknown_help: "Välj en händelse, skriv vad det var och tryck Döp. Ge samma namn till samma apparat, även om effekten skiljer sig.",
    no_unknown: "Inga okända händelser just nu.",
    learning_off: "Appinlärningen är avstängd",
    learning_off_text: "Slå på den för att se vilka apparater som är igång: **Inställningar → Enheter och tjänster → Cozify HAN → Konfigurera → Appinlärning**. Allt stannar i ditt Home Assistant.",
    integration: "Integration", webui: "HAN WebUI", learn_history: "Lär från historik",
    learn_confirm: "Gå igenom de senaste 7 dygnens historik efter apparater? Det tar några minuter och skickar inga notiser.",
    learning_running: "Lär sig…", days: "dygn",
    live: "Liveström (SSE)", sse_off: "Livströmmen är avstängd i integrationens inställningar.",
    source: "Datakälla", sse: "Liveström (SSE)", polling: "Polling (reserv)", stream_status: "Strömmens status",
    messages: "Meddelanden sedan start", reconnects: "Återanslutningar", last_message: "Senaste meddelande", last_error: "Senaste fel",
    st_connected: "ansluten", st_unsupported: "saknas i firmware", st_error: "fel, försöker igen", st_starting: "startar", st_stopped: "stoppad",
    sse_or_polling: "SSE eller polling, 24 h",
    learning: "Inlärning", unknown_cycles: "Okända cykler", auto: "Igenkända automatiskt", labelled: "Döpta av dig",
    masked: "Maskade (elbil m.m.)", ignored: "Ignorerade", followed: "Följda enheter", power_w: "effekt",
    temperature: "temperatur", switches: "brytare/klimat", subtracted: "Avdragen effekt nu",
    named: "Namngivna apparater", model: "Tränad modell", loaded: "laddad", none: "ingen",
    history_running: "Historikinlärning pågår", day_of: "dygn {0} av {1}", cycles_so_far: "cykler hittills", started: "startade",
    history_last: "Senaste historikinlärning", cycles: "cykler", unknown_l: "okända", known_l: "redan kända",
    metered: "Mätande enheter", device: "Enhet", now: "Nu", status: "Status", subtracting: "dras av",
    learning_n: "lär sig", mirror: "mätaren själv", no_metered: "Inga effektmätta enheter hittade.",
    hints: "Ledtrådar", phase_short: "fas",
    
    
    
    connection: "Anslutning", voltage: "Spänning", energy: "Energi",
    import_total: "Import totalt", export_total: "Export totalt", peak_import: "Maxeffekt import", device_info: "Enhet",
    cloud_7d: "Molnanslutning, 7 dygn", max: "Max",
    no_meter: "Ingen Cozify HAN hittades. Lägg till integrationen först.",
    settings: "Inställningar", set_on: "På", set_off: "Av", set_features: "Funktioner", set_more: "Mer",
    set_advanced: "Avancerad vy", set_advanced_d: "Visar flikarna Teknik och Diagnostik.",
    set_sse: "Direktström", set_sse_d: "Värdena kommer direkt när HAN stöder det.",
    set_alarms: "Larm", al_fuse: "Säkringsöverlast", al_effect: "Effektavgiftslarm", al_warning: "varning", al_alarm: "larm", al_of: "av",
    al_warns: "Varnar vid", al_fuse_d: "av huvudsäkringen. Tryck för att ändra.", al_limit: "Gräns", al_month: "månadens högsta",
    al_own: "din egen gräns", al_proj: "nu på väg mot",
    set_price: "Pris", set_margin: "marginal", set_tax: "skatt", set_fees: "avgifter",
    set_configure: "Ändra inställningar", set_configure_d: "Pris och tariffer, uppdateringsintervall, larmgränser, entitetsnamn",
    set_report: "Rapportera ett fel", set_report_d: "Ett färdigt mejl till supporten",
    set_repairs: "Meddelanden och reparationer", set_repairs_d: "Sådant som behöver din uppmärksamhet",
    set_note: "När du ändrar Avancerad vy eller Direktström laddas integrationen om en kort stund. Uppdatera sidan efter att du ändrat Avancerad vy.",
    opt_advanced: "Avancerat: flikarna Teknik och Diagnostik", opt_luxury: "Lyxkort (kräver button-card från Marketplace)",
    opt_entry_id: "Mätare",
    when: "När", suggestion: "Förslag", phases_tbl: "Faser",
    n_conf_online: "Moln", n_conf_v: "Programversion", n_ip_address: "IP-adress", n_conf_wifi_ssid: "Wi-Fi",
    n_serial_number: "Serienummer", n_mac_address: "MAC", n_conf_fuse: "Huvudsäkring", n_conf_channel: "Uppdateringskanal",
    n_conf_timezone: "Tidszon", n_ts: "Senaste mätning",
    meter_down: "Mätaren svarar inte", stream_down: "Liveströmmen nere", 
    
    q_title: "Vad var det?", 
    u_title: "Så används den", u_runs: "Går ungefär {0} gånger per dygn", u_runs_rare: "Har gått {0} gånger på två veckor", u_len: "i ungefär {0} åt gången", u_every: "ungefär var {0}", u_power: "drar ungefär {0}", u_phase1: "på en fas", u_phaseN: "på {0} faser", u_instant: "startar på full effekt direkt", u_ramps: "ökar långsamt", u_resistive: "ren värme (ingen motor)", u_motor: "har motor eller kompressor", u_part_night: "mest på natten", u_part_morning: "mest på morgonen", u_part_day: "mest på dagen", u_part_evening: "mest på kvällen", u_last: "Senaste starter", u_none: "För få körningar ännu för att beskriva hur den används.", u_min: "min", u_h: "h", u_use: "Förbrukning",
    setup_hint: "Kom igång: tre frågor om ditt hem", d_tap: "Tryck på en apparat för att se förbrukning och kostnad.", d_now: "Nu", d_today: "I dag", d_week: "7 dagar", d_month: "Den här månaden", d_measured: "Mäts av enheten själv", d_derived: "Syns i sin egen temperatur", d_named: "Namngiven av dig", d_guess: "En gissning: bekräfta om den stämmer", 
    flow_base: "Alltid på", period_title: "Senaste 7 dagarna och den här månaden", p_week: "7 dagar", p_month: "Månad", p_none: "Samlas in från och med i dag. Titta igen i morgon.", per_total: "Totalt", fix_new: "Nytt namn", fix_rename: "Byt namn", fix_confirm: "Den stämmer", fix_remove: "Ta bort", fix_wrong: "Fel eller okänd", fix_wrong_q: "Är gissningen fel, eller vet du inte vad det här är? Händelserna frågas om igen, och den här gissningen görs inte längre för den här sortens förbrukning.", fix_remove_q: "Ta bort den här apparaten? Dess händelser frågas om igen.", misplaced: "Mätaren reagerar aldrig på {0} enheter. Ligger de i rätt rum? (Konfigurera → Hus och rum)",
    q_started: "startade något som drog", q_for: "i", q_times: "Det här har hänt {0} gånger på sistone. Döp det en gång, så får alla namnet.", q_tap: "Tryck på vad det var:", q_other: "Något annat? Skriv namnet", q_save: "Spara namn", q_later: "Fråga senare", q_never: "Fråga aldrig om detta", q_done: "Allt är besvarat. Nya händelser visas här när något okänt startar.", q_phase1: "en fas", q_phaseN: "{0} faser",
    cost_tab: "Kostnad", cost_total: "TOTAL KOSTNAD", cost_period: "Period", cost_charts: "Förbrukning och pris", cost_history: "Historik", cost_collecting: "samlar historik", cost_per_day: "Kostnad per dygn", cost_per_week: "Kostnad per vecka", cost_per_month: "Kostnad per månad", price_power_t: "Effekt och elpris", power_per_phase: "Effekt per fas", cp_today: "Idag", cp_24h: "24 h", cp_7d: "7 d", cp_month: "Månad", cp_year: "År", cpt_today: "IDAG", cpt_24h: "SENASTE 24 H", cpt_7d: "SENASTE 7 DYGN", cpt_month: "DENNA MÅNAD", cpt_year: "DETTA ÅR", disclaimer: "Cozify stöder den här integrationen i mån av möjlighet. Den är ett bidrag till ekosystemet från Cozify och är öppen för gemenskapen att utveckla vidare.", today_flow: "Vart elen gick i dag", flow_title: "Vart elen gick", flow_week: "7 dagar", flow_month: "Månad", flow_unknown: "Inte identifierat", flow_known: "identifierat", flow_none: "Ingen förbrukning uppmätt ännu i dag", flow_total: "I dag",
    
    q_waiting: "{0} till väntar", q_today: "Idag", q_yesterday: "Igår", q_min: "min", 
    running_w: "Igång", off_w: "Av", today_w: "i dag", needs_attention: "Behöver åtgärd", all_ok: "Allt fungerar",
    cloud_offline: "Inte ansluten till Cozifys moln", voltage_out: "{0}: spänning {1} V", near_fuse: "{0}: {1} A av säkringens {2} A",
    stream_err: "Liveström: {0}", meter_err: "Mätaren svarar inte", followed_more: "{0} enheter till följs, används inte än",
    phases_w: "Faser", fuse_w: "säkring", kw_axis: "kW", price_axis: "c/kWh",
    
    cheap_chip: "Billig el nu", price_panel: "Pris och kostnad", p_energy: "Energi", p_spot: "Spot", p_margin: "Marginal",
    p_transfer: "Överföring", p_tax: "Skatt", p_total: "Totalt nu", cost_today: "Kostnad i dag", cost_month: "Kostnad denna månad",
    fees_incl: "varav fasta avgifter", cheapest: "Billigaste {0} h börjar", 
    t_flat: "Allmän", t_day: "Dag", t_night: "Natt", t_winter_day: "Vinterdag", t_other_time: "Övrig tid",
    price_setup: "Lägg till överföring, skatt och marginal under Inställningar → Enheter och tjänster → Cozify → Konfigurera → Pris och tariffer för att se verkligt pris och kostnad.",
    strategy_desc: "Effekt, pris, kostnad och faser för en Cozify HAN samt apparaterna den känner igen. Slå på Avancerat för teknik och diagnostik.",
  },
  fi: {
    overview: "Yleiskatsaus", appliances: "Laitteet", tech: "Tekniikka", diagnostics: "Diagnostiikka",
    power_now: "Teho", price_now: "Hinta", phase_max: "Vaiheet",
    phases: "Vaihevirrat", phase: "Vaihe", price_power: "Hinta ja teho tänään",
    per_day: "Kulutus päivittäin", power_24h: "Teho, 24 h",
    running: "Tunnistetut laitteet", none_named: "Laitteita ei ole vielä nimetty. Nimeä tapahtuma alla, niin se saa oman korttinsa tähän.",
    name_events: "Nimeä tapahtumia", pick: "Nimettävä tapahtuma", name: "Nimi", category: "Luokka",
    do_name: "Nimeä", do_ignore: "Ohita", unknown: "Tuntemattomat tapahtumat",
    unknown_help: "Valitse tapahtuma, kirjoita mikä se oli ja paina Nimeä. Anna samalle laitteelle sama nimi, vaikka teho vaihtelisi.",
    no_unknown: "Ei tuntemattomia tapahtumia juuri nyt.",
    learning_off: "Laitteiden tunnistus on pois päältä",
    learning_off_text: "Ota se käyttöön nähdäksesi mitkä laitteet ovat päällä: **Asetukset → Laitteet ja palvelut → Cozify HAN → Määritä → Laitteiden tunnistus**. Kaikki pysyy omassa Home Assistantissasi.",
    integration: "Integraatio", webui: "HAN WebUI", learn_history: "Opi historiasta",
    learn_confirm: "Käydäänkö viimeisen 7 vuorokauden historia läpi laitteiden varalta? Se kestää muutaman minuutin eikä lähetä ilmoituksia.",
    learning_running: "Oppii…", days: "vrk",
    live: "Livevirta (SSE)", sse_off: "Livevirta on pois päältä integraation asetuksissa.",
    source: "Tietolähde", sse: "Livevirta (SSE)", polling: "Kysely (varalla)", stream_status: "Virran tila",
    messages: "Viestejä käynnistyksestä", reconnects: "Uudelleenyhdistykset", last_message: "Viimeisin viesti", last_error: "Viimeisin virhe",
    st_connected: "yhdistetty", st_unsupported: "ei laiteohjelmistossa", st_error: "virhe, yritetään uudelleen", st_starting: "käynnistyy", st_stopped: "pysäytetty",
    sse_or_polling: "SSE vai kysely, 24 h",
    learning: "Oppiminen", unknown_cycles: "Tuntemattomat jaksot", auto: "Tunnistettu automaattisesti", labelled: "Sinun nimeämäsi",
    masked: "Maskattu (sähköauto ym.)", ignored: "Ohitettu", followed: "Seuratut laitteet", power_w: "teho",
    temperature: "lämpötila", switches: "kytkimet/ilmasto", subtracted: "Vähennetty teho nyt",
    named: "Nimetyt laitteet", model: "Koulutettu malli", loaded: "ladattu", none: "ei",
    history_running: "Historiasta oppiminen käynnissä", day_of: "vrk {0}/{1}", cycles_so_far: "jaksoa tähän mennessä", started: "alkoi",
    history_last: "Viimeisin historiasta oppiminen", cycles: "jaksoa", unknown_l: "tuntematonta", known_l: "jo tunnettua",
    metered: "Mittaavat laitteet", device: "Laite", now: "Nyt", status: "Tila", subtracting: "vähennetään",
    learning_n: "oppii", mirror: "mittari itse", no_metered: "Tehoa mittaavia laitteita ei löytynyt.",
    hints: "Vihjeet", phase_short: "vaihe",
    
    
    
    connection: "Yhteys", voltage: "Jännite", energy: "Energia",
    import_total: "Ostettu yhteensä", export_total: "Myyty yhteensä", peak_import: "Huipputeho", device_info: "Laite",
    cloud_7d: "Pilviyhteys, 7 vrk", max: "Maks.",
    no_meter: "Cozify HAN -integraatiota ei löytynyt. Lisää integraatio ensin.",
    settings: "Asetukset", set_on: "Päällä", set_off: "Pois", set_features: "Toiminnot", set_more: "Lisää",
    set_advanced: "Laaja näkymä", set_advanced_d: "Näyttää Tekniikka- ja Diagnostiikka-välilehdet.",
    set_sse: "Suora virta", set_sse_d: "Lukemat tulevat heti, kun HAN tukee sitä.",
    set_alarms: "Hälytykset", al_fuse: "Sulakkeen ylikuorma", al_effect: "Tehomaksuhälytys", al_warning: "varoitus", al_alarm: "hälytys", al_of: "/",
    al_warns: "Varoittaa", al_fuse_d: "pääsulakkeesta. Napauta muuttaaksesi.", al_limit: "Raja", al_month: "kuukauden suurin",
    al_own: "oma rajasi", al_proj: "nyt matkalla kohti",
    set_price: "Hinta", set_margin: "marginaali", set_tax: "vero", set_fees: "maksut",
    set_configure: "Muuta asetuksia", set_configure_d: "Hinta ja tariffit, päivitysväli, hälytysrajat, entiteettien nimet",
    set_report: "Ilmoita viasta", set_report_d: "Valmis viesti tukeen",
    set_repairs: "Ilmoitukset ja korjaukset", set_repairs_d: "Asiat, jotka tarvitsevat huomiotasi",
    set_note: "Kun muutat Laaja näkymä- tai Suora virta -asetusta, integraatio latautuu hetkeksi uudelleen. Päivitä sivu, kun olet muuttanut Laaja näkymä -asetusta.",
    opt_advanced: "Edistynyt: Tekniikka- ja Diagnostiikka-välilehdet", opt_luxury: "Ylelliset kortit (vaatii button-cardin Marketplacesta)",
    opt_entry_id: "Mittari",
    when: "Milloin", suggestion: "Ehdotus", phases_tbl: "Vaiheet",
    n_conf_online: "Pilvi", n_conf_v: "Laiteohjelmisto", n_ip_address: "IP-osoite", n_conf_wifi_ssid: "Wi-Fi",
    n_serial_number: "Sarjanumero", n_mac_address: "MAC", n_conf_fuse: "Pääsulake", n_conf_channel: "Päivityskanava",
    n_conf_timezone: "Aikavyöhyke", n_ts: "Viimeisin lukema",
    meter_down: "Mittari ei vastaa", stream_down: "Livevirta katkennut", 
    
    q_title: "Mikä se oli?", 
    u_title: "Näin sitä käytetään", u_runs: "Käy noin {0} kertaa vuorokaudessa", u_runs_rare: "On käynyt {0} kertaa kahdessa viikossa", u_len: "noin {0} kerrallaan", u_every: "noin {0} välein", u_power: "ottaa noin {0}", u_phase1: "yhdellä vaiheella", u_phaseN: "{0} vaiheella", u_instant: "käynnistyy heti täydellä teholla", u_ramps: "teho nousee hitaasti", u_resistive: "pelkkää lämpöä (ei moottoria)", u_motor: "siinä on moottori tai kompressori", u_part_night: "enimmäkseen yöllä", u_part_morning: "enimmäkseen aamulla", u_part_day: "enimmäkseen päivällä", u_part_evening: "enimmäkseen illalla", u_last: "Viimeisimmät käynnistykset", u_none: "Käyttökertoja on vielä liian vähän käytön kuvaamiseen.", u_min: "min", u_h: "h", u_use: "Kulutus",
    setup_hint: "Aloita: kolme kysymystä kodistasi", d_tap: "Napauta laitetta nähdäksesi kulutuksen ja kustannuksen.", d_now: "Nyt", d_today: "Tänään", d_week: "7 päivää", d_month: "Tämä kuukausi", d_measured: "Laite mittaa itse", d_derived: "Näkyy omassa lämpötilassaan", d_named: "Sinun nimeämäsi", d_guess: "Arvaus: vahvista, jos se on oikein", 
    flow_base: "Aina päällä", period_title: "Viimeiset 7 päivää ja tämä kuukausi", p_week: "7 päivää", p_month: "Kuukausi", p_none: "Kerätään tästä päivästä alkaen. Katso huomenna uudelleen.", per_total: "Yhteensä", fix_new: "Uusi nimi", fix_rename: "Nimeä uudelleen", fix_confirm: "Se on oikein", fix_remove: "Poista", fix_wrong: "Väärä tai tuntematon", fix_wrong_q: "Onko arvaus väärä, tai etkö tiedä mikä tämä on? Tapahtumista kysytään uudelleen, eikä tätä arvausta enää tehdä tällaiselle kulutukselle.", fix_remove_q: "Poistetaanko tämä laite? Sen tapahtumista kysytään uudelleen.", misplaced: "Mittari ei koskaan reagoi {0} laitteeseen. Ovatko ne oikeissa huoneissa? (Määritä → Talo ja huoneet)",
    q_started: "käynnistyi jotain, joka otti", q_for: "", q_times: "Tämä on tapahtunut {0} kertaa viime aikoina. Nimeä kerran, niin kaikki saavat nimen.", q_tap: "Napauta, mikä se oli:", q_other: "Jokin muu? Kirjoita nimi", q_save: "Tallenna nimi", q_later: "Kysy myöhemmin", q_never: "Älä kysy tästä enää", q_done: "Kaikkeen on vastattu. Uudet tapahtumat näkyvät tässä, kun jotain tuntematonta käynnistyy.", q_phase1: "yksi vaihe", q_phaseN: "{0} vaihetta",
    cost_tab: "Kustannus", cost_total: "KOKONAISKUSTANNUS", cost_period: "Jakso", cost_charts: "Kulutus ja hinta", cost_history: "Historia", cost_collecting: "kerätään historiaa", cost_per_day: "Kustannus päivässä", cost_per_week: "Kustannus viikossa", cost_per_month: "Kustannus kuukaudessa", price_power_t: "Teho ja sähkön hinta", power_per_phase: "Teho vaiheittain", cp_today: "Tänään", cp_24h: "24 h", cp_7d: "7 pv", cp_month: "Kuukausi", cp_year: "Vuosi", cpt_today: "TÄNÄÄN", cpt_24h: "VIIMEISET 24 H", cpt_7d: "VIIMEISET 7 PÄIVÄÄ", cpt_month: "TÄMÄ KUUKAUSI", cpt_year: "TÄMÄ VUOSI", disclaimer: "Cozify tukee tätä integraatiota mahdollisuuksien mukaan. Se on Cozifyn panos ekosysteemiin ja avoin yhteisön jatkokehitykselle.", today_flow: "Mihin sähkö meni tänään", flow_title: "Mihin sähkö meni", flow_week: "7 päivää", flow_month: "Kuukausi", flow_unknown: "Tunnistamaton", flow_known: "tunnistettu", flow_none: "Kulutusta ei ole vielä mitattu tänään", flow_total: "Tänään",
    
    q_waiting: "{0} odottaa vielä", q_today: "Tänään", q_yesterday: "Eilen", q_min: "min", 
    running_w: "Päällä", off_w: "Pois", today_w: "tänään", needs_attention: "Vaatii huomiota", all_ok: "Kaikki toimii",
    cloud_offline: "Ei yhteyttä Cozifyn pilveen", voltage_out: "{0}: jännite {1} V", near_fuse: "{0}: {1} A / sulake {2} A",
    stream_err: "Livevirta: {0}", meter_err: "Mittari ei vastaa", followed_more: "{0} muuta laitetta seurataan, ei vielä käytössä",
    phases_w: "Vaiheet", fuse_w: "sulake", kw_axis: "kW", price_axis: "c/kWh",
    
    cheap_chip: "Halpaa sähköä nyt", price_panel: "Hinta ja kustannus", p_energy: "Energia", p_spot: "Pörssi", p_margin: "Marginaali",
    p_transfer: "Siirto", p_tax: "Vero", p_total: "Yhteensä nyt", cost_today: "Kustannus tänään", cost_month: "Kustannus tässä kuussa",
    fees_incl: "josta kiinteät maksut", cheapest: "Halvin {0} h alkaa", 
    t_flat: "Yleis", t_day: "Päivä", t_night: "Yö", t_winter_day: "Talvipäivä", t_other_time: "Muu aika",
    price_setup: "Lisää siirto, vero ja marginaali kohdassa Asetukset → Laitteet ja palvelut → Cozify → Määritä → Hinta ja tariffit, niin näet todellisen hinnan ja kustannuksen.",
    strategy_desc: "Cozify HANin teho, hinta, kustannus ja vaiheet sekä tunnistetut laitteet. Valitse Edistynyt nähdäksesi tekniikan ja diagnostiikan.",
  },
};

// Everything follows the language of Home Assistant (English when it is not offered); the dashboard has no
// language setting of its own, and one stored by an earlier version is ignored.
const lang = (hass) => {
  const l = ((hass && ((hass.locale && hass.locale.language) || hass.language)) || navigator.language || "en")
    .slice(0, 2).toLowerCase();
  return STR[l] ? l : "en";
};
const T = (l, key, ...args) => {
  let s = (STR[l] && STR[l][key]) || STR.en[key] || key;
  args.forEach((a, i) => { s = s.replace(`{${i}}`, a); });
  return s;
};

// --- luxury building blocks (custom:button-card, styles inline) ----------------
// zones: [[upper limit, "r,g,b"], ...]; the last one is used above every limit
const zoneJs = (zones, valueJs) =>
  `const z=${JSON.stringify(zones)}; const v=(${valueJs}); let c=z[z.length-1][1]; ` +
  `for (const [lim, rgb] of z) { if (v < lim) { c = rgb; break; } } `;

function luxStat({ entity, name, icon, valueJs, textJs, subJs, zones, update }) {
  const z = zoneJs(zones, valueJs);
  return {
    type: "custom:button-card", entity, name, icon, show_state: false,
    triggers_update: update || [entity],
    tap_action: { action: "more-info" },
    custom_fields: {
      val: `[[[ return ${textJs}; ]]]`,
      sub: subJs ? `[[[ return ${subJs}; ]]]` : "",
    },
    styles: {
      card: [
        { padding: "12px 14px" }, { "border-radius": "20px" }, { height: "118px" },
        { background: `[[[ ${z} return 'linear-gradient(135deg, rgba(' + c + ',0.30) 0%, rgba(' + c + ',0.05) 100%)'; ]]]` },
        { border: `[[[ ${z} return '1px solid rgba(' + c + ',0.65)'; ]]]` },
        { "box-shadow": `[[[ ${z} return '0 0 18px rgba(' + c + ',0.35)'; ]]]` },
      ],
      grid: [{ "grid-template-areas": "\"i n\" \"val val\" \"sub sub\"" }, { "grid-template-columns": "26px 1fr" },
        { "grid-template-rows": "auto 1fr auto" }, { "column-gap": "6px" }],
      icon: [{ width: "22px" }, { color: `[[[ ${z} return 'rgb(' + c + ')'; ]]]` },
        { filter: `[[[ ${z} return 'drop-shadow(0 0 6px rgba(' + c + ',0.9))'; ]]]` }],
      name: [{ "justify-self": "start" }, { "font-size": "13px" }, { "font-weight": "600" },
        { "white-space": "nowrap" }, { overflow: "hidden" }, { "text-overflow": "ellipsis" }],
      custom_fields: {
        val: [{ "justify-self": "start" }, { "font-size": "24px" }, { "white-space": "nowrap" }, { "font-weight": "300" }, { "line-height": "1.1" },
          { color: `[[[ ${z} return 'rgb(' + c + ')'; ]]]` }],
        sub: [{ "justify-self": "start" }, { "font-size": "11px" }, { color: "var(--secondary-text-color)" },
          { "white-space": "nowrap" }],
      },
    },
  };
}

// A glass button; desc (a text, or a [[[ ]]] template) is a small description under the title (settings cards).
function luxButton({ name, icon, rgb, tap_action, entity, nameJs, busyJs, desc }) {
  const busy = busyJs ? `(${busyJs})` : "false";
  const card = {
    type: "custom:button-card", name: nameJs ? `[[[ return ${nameJs}; ]]]` : name,
    icon: busyJs ? `[[[ return ${busy} ? 'mdi:loading' : '${icon}'; ]]]` : icon,
    show_state: false, tap_action, hold_action: entity ? { action: "more-info" } : { action: "none" },
    styles: {
      card: [{ padding: "10px 14px" }, { "border-radius": "18px" }, { height: "100%" },
        { background: `linear-gradient(135deg, rgba(${rgb},0.28) 0%, rgba(${rgb},0.06) 100%)` },
        { border: `1px solid rgba(${rgb},0.6)` },
        { "box-shadow": `0 0 14px rgba(${rgb},0.30)` },
        { animation: busyJs ? `[[[ return ${busy} ? 'chpuls 1.6s ease-in-out infinite' : 'none'; ]]]` : "none" }],
      grid: [{ "grid-template-areas": desc ? "\"i n\" \"i d\"" : "\"i n\"" }, { "grid-template-columns": "28px 1fr" }, { "column-gap": "8px" }],
      icon: [{ width: "22px" }, { color: `rgb(${rgb})` }, { filter: `drop-shadow(0 0 5px rgba(${rgb},0.9))` },
        { animation: busyJs ? `[[[ return ${busy} ? 'rotating 1.2s linear infinite' : 'none'; ]]]` : "none" }],
      name: [{ "justify-self": "start" }, { "font-size": "14px" }, { "font-weight": "600" },
        { "white-space": "normal" }, { "text-align": "left" }, { "line-height": "1.2" }],
    },
    extra_styles: `@keyframes chpuls { 0%,100% { box-shadow: 0 0 10px rgba(${rgb},0.35); } 50% { box-shadow: 0 0 26px rgba(${rgb},0.95); } }`,
  };
  if (desc) {
    card.custom_fields = { d: desc };
    card.styles.custom_fields = { d: [{ "justify-self": "start" }, { "font-size": "11px" }, { opacity: "0.65" }, { "text-align": "left" },
      { "white-space": "normal" }, { "line-height": "1.25" }, { "margin-top": "2px" }] };
  }
  if (entity) card.entity = entity;
  return card;
}

// --- shared with the Cozify Hub dashboard: chips, compact tiles and glass panels ----------
const OFF_BG = "var(--ha-card-background, var(--card-background-color))";
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sized = (card, columns) => ({ ...card, grid_options: { columns, rows: "auto" } });

// A compact glowing tile: three per row on a phone (12-column section grid, 4 each).
function luxTile({ entity, name, rgbJs, onJs, stJs, tap, update }) {
  const on = `(entity && (${onJs}))`;
  return sized({
    type: "custom:button-card", entity, name, show_state: false, triggers_update: update || [entity],
    tap_action: tap || { action: "more-info" }, hold_action: { action: "more-info" },
    custom_fields: { st: `[[[ if (!entity) return '–'; return ${stJs}; ]]]` },
    styles: {
      card: [{ padding: "10px 10px 9px" }, { "border-radius": "18px" }, { height: "100%" }, { "min-height": "84px" },
        { transition: "all 0.35s ease" },
        { background: `[[[ if (!${on}) return '${OFF_BG}'; const c = ${rgbJs}; return 'linear-gradient(135deg, rgba(' + c + ',0.32) 0%, rgba(' + c + ',0.08) 100%)'; ]]]` },
        { border: `[[[ if (!${on}) return '1px solid rgba(255,255,255,0.06)'; return '1px solid rgba(' + (${rgbJs}) + ',0.75)'; ]]]` },
        { "box-shadow": `[[[ if (!${on}) return 'none'; return '0 0 18px rgba(' + (${rgbJs}) + ',0.40)'; ]]]` }],
      grid: [{ "grid-template-areas": "\"i\" \"n\" \"st\"" }, { "grid-template-columns": "1fr" },
        { "grid-template-rows": "auto 1fr auto" }, { "row-gap": "4px" }],
      img_cell: [{ "justify-self": "start" }, { width: "24px" }, { height: "24px" }],
      icon: [{ width: "22px" },
        { color: `[[[ return ${on} ? 'rgb(' + (${rgbJs}) + ')' : 'var(--secondary-text-color)'; ]]]` },
        { filter: `[[[ return ${on} ? 'drop-shadow(0 0 6px rgba(' + (${rgbJs}) + ',0.9))' : 'none'; ]]]` }],
      name: [{ "justify-self": "start" }, { "align-self": "start" }, { "text-align": "left" }, { "font-size": "12px" },
        { "font-weight": "600" }, { "line-height": "1.25" }, { "white-space": "normal" }, { overflow: "hidden" },
        { display: "-webkit-box" }, { "-webkit-line-clamp": "2" }, { "-webkit-box-orient": "vertical" }, { "max-width": "100%" }],
      custom_fields: {
        st: [{ "justify-self": "start" }, { "font-size": "15px" }, { "font-weight": "500" }, { "line-height": "1.2" },
          { "white-space": "nowrap" }, { overflow: "hidden" }, { "text-overflow": "ellipsis" }, { "max-width": "100%" }, { "text-align": "left" },
          { color: `[[[ return ${on} ? 'rgb(' + (${rgbJs}) + ')' : 'var(--primary-text-color)'; ]]]` }],
      },
    },
    extra_styles: "ha-card:active { transform: scale(0.97); }",
  }, 4);
}

const CHIP = (rgb) => `display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;` +
  `font-size:13px;font-weight:600;white-space:nowrap;background:linear-gradient(135deg,rgba(${rgb},0.30),rgba(${rgb},0.08));` +
  `border:1px solid rgba(${rgb},0.7);box-shadow:0 0 12px rgba(${rgb},0.35);color:var(--primary-text-color)`;
const chipHtml = (rgb, icon, textJs) => `'<span style="${CHIP(rgb)}"><ha-icon icon="${icon}" style="--mdc-icon-size:16px;color:rgb(${rgb})"></ha-icon>' + ${textJs} + '</span>'`;

// A row of chips that disappears when there is nothing to show.
function chipCard({ update, htmlJs, tap, visibility }) {
  return {
    ...(visibility ? { visibility } : {}),
    type: "custom:button-card", entity: update[0], triggers_update: update, show_name: false, show_icon: false,
    show_state: false, tap_action: tap || { action: "none" }, hold_action: { action: "none" },
    custom_fields: { chips: `[[[ ${htmlJs} ]]]` },
    styles: {
      card: [{ background: "none" }, { border: "none" }, { "box-shadow": "none" }, { padding: "0" }, { overflow: "visible" },
        { display: `[[[ const __f = () => { ${htmlJs} }; return __f() ? 'block' : 'none'; ]]]` }],
      grid: [{ "grid-template-areas": "\"chips\"" }],
      custom_fields: { chips: [{ "justify-self": "start" }] },
    },
    grid_options: { columns: "full", rows: "auto" },
  };
}

// A glass panel whose border and glow follow a colour; the body is HTML built in a template.
function luxPanel({ entity, update, htmlJs, rgbJs }) {
  return {
    type: "custom:button-card", entity, triggers_update: update, show_name: false, show_icon: false, show_state: false,
    tap_action: { action: "none" }, hold_action: { action: "none" },
    custom_fields: { body: `[[[ ${PANEL_JS} ${htmlJs} ]]]` },
    styles: {
      card: [{ padding: "14px 16px" }, { "border-radius": "20px" },
        { background: `[[[ ${PANEL_JS} const c = ${rgbJs}; return 'linear-gradient(135deg, rgba(' + c + ',0.16) 0%, rgba(' + c + ',0.03) 100%)'; ]]]` },
        { border: `[[[ ${PANEL_JS} return '1px solid rgba(' + (${rgbJs}) + ',0.55)'; ]]]` },
        { "box-shadow": `[[[ ${PANEL_JS} return '0 0 18px rgba(' + (${rgbJs}) + ',0.25)'; ]]]` }],
      grid: [{ "grid-template-areas": "\"body\"" }],
      custom_fields: { body: [{ "justify-self": "stretch" }, { "text-align": "left" }, { "font-size": "14px" }, { "line-height": "1.45" },
        { "white-space": "normal" }, { "overflow-wrap": "break-word" }, { "min-width": "0" }] },
    },
    grid_options: { columns: "full", rows: "auto" },
  };
}
// Escapes text for the HTML that button-card renders from a template: names and errors come from
// users and other integrations and must never become markup.
const ESC_JS = `((s) => String(s ?? '').replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';'))`;
// Helpers available inside the panels' templates
const PANEL_JS = `const escH = ${ESC_JS};
  const loc = (n) => ((window.__cozifyHanDevNames || {})[n] || n);
  const dot = (rgb) => '<span style="display:inline-block;width:9px;height:9px;border-radius:50%;flex:none;' +
    'background:rgb(' + rgb + ');box-shadow:0 0 6px rgba(' + rgb + ',0.9);margin-top:6px"></span>';
  const line = (rgb, label, value) => '<div style="display:flex;gap:10px;align-items:flex-start;padding:4px 0;' +
    'border-bottom:1px solid rgba(255,255,255,0.06)">' + dot(rgb) +
    '<div style="flex:1;min-width:0;overflow-wrap:anywhere;color:var(--secondary-text-color)">' + label + '</div>' +
    '<div style="text-align:right;flex:none;max-width:60%;overflow-wrap:anywhere">' + value + '</div></div>';
  const muted = (t) => '<span style="color:var(--secondary-text-color);font-size:12px">' + t + '</span>';
  const st = (id) => (id && states[id] ? states[id].state : null);
  const at = (id, a) => (id && states[id] ? states[id].attributes[a] : undefined);
  const num = (v, d) => { const n = parseFloat(v); return Number.isNaN(n) ? null : n; };
  const when = (iso) => { if (!iso) return '–'; const d = new Date(iso); const p = (n) => String(n).padStart(2, '0');
    return d.getDate() + '.' + (d.getMonth() + 1) + '. ' + p(d.getHours()) + ':' + p(d.getMinutes()); };
  const GREEN = '102,187,106', RED = '239,83,80', AMBER = '255,179,0', GREY = '144,164,174', BLUE = '100,181,246';`;

// --- views -------------------------------------------------------------------
const heading = (text, icon) => ({ type: "heading", heading: text, icon });
const grid2 = (cards) => ({ type: "grid", columns: 2, square: false, cards });
const grid3 = (cards) => ({ type: "grid", columns: 3, square: false, cards });
const full = (card) => ({ ...card, grid_options: { columns: "full", rows: "auto" } });

// The very top: a flame and the name of every appliance that is running (no watts), and one red
// chip when the meter or the live stream has stopped. Both disappear when there is nothing to say.
// The legend dot shows the series colour, not the thresholds: use the colour of the price now.
function priceColor(hass, pr, lo, hi) {
  const v = parseFloat((hass.states[pr] || {}).state);
  return Number.isNaN(v) || v < lo ? "#66bb6a" : v < hi ? "#ffa726" : "#ef5350";
}
const comma_of = (l) => (l === "en" ? "." : ",");

// One number format for gauges and cards: fixed decimals and the decimal mark of the Home Assistant language.
// Pure and self-contained (it is also pasted into the button-card templates; tests/js/run-han-templates.mjs tests it).
function fmtNum(value, digits, language) {
  const v = typeof value === "number" ? value : parseFloat(value);
  if (!Number.isFinite(v)) return "–";
  return new Intl.NumberFormat(language || "en", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v);
}
// A JavaScript expression (v, digits) => text for the templates of the language l.
const fmtJs = (l) => `((v, d) => (${fmtNum.toString()})(v, d, '${l}'))`;
const tariffNames = (l) => Object.fromEntries(["flat", "day", "night", "winter_day", "other_time"].map((k) => [k, T(l, "t_" + k)]));

// advanced: the diagnostics view's path, or false
function statusChips(m, e, l, hass, advanced) {
  const cards = [];
  const lit = e.cheap_now ? [e.cheap_now] : [];
  if (lit.length) {
    cards.push(chipCard({ update: lit,
      visibility: [{ condition: "or", conditions: lit.map((id) => ({ condition: "state", entity: id, state: "on" })) }], htmlJs: `
      const cheap = ${JSON.stringify(e.cheap_now || null)};
      const chips = [];
      if (cheap && (states[cheap] || {}).state === 'on') chips.push(${chipHtml("102,187,106", "mdi:piggy-bank-outline", `'${T(l, "cheap_chip")}'`)});
      return chips.length ? '<div style="display:flex;flex-wrap:wrap;gap:8px">' + chips.join('') + '</div>' : '';` }));
  }
  const watch = [e.pi_0, e.data_source].filter(Boolean);
  if (watch.length) {
    cards.push(chipCard({ update: watch, visibility: [{ condition: "or", conditions: [
        ...(e.pi_0 ? [{ condition: "state", entity: e.pi_0, state: ["unavailable", "unknown"] }] : []),
        ...(e.data_source ? [{ condition: "state", entity: e.data_source, state: "polling" }] : [])] }],
      tap: advanced ? { action: "navigate", navigation_path: `[[[ return '/' + window.location.pathname.split('/')[1] + '/${advanced}'; ]]]` }
        : { action: "none" }, htmlJs: `
      const p = ${JSON.stringify(e.pi_0 || null)}, d = ${JSON.stringify(e.data_source || null)};
      const ps = p && states[p] ? states[p].state : 'unavailable';
      if (ps === 'unavailable' || ps === 'unknown') return ${chipHtml("239,83,80", "mdi:lan-disconnect", `'${T(l, "meter_down")}${advanced ? " ›" : ""}'`)};
      if (d && states[d] && states[d].attributes.stream_status === 'error')
        return ${chipHtml("255,179,0", "mdi:access-point-network-off", `'${T(l, "stream_down")}${advanced ? " ›" : ""}'`)};
      return '';` }));
  }
  return cards;
}

const CURRENCY = { EUR: "€", SEK: "kr", NOK: "kr", DKK: "kr", USD: "$", GBP: "£" };

// Power now and price now as glowing tiles: on the overview and on the cost tab.
function nowStats(m, e, l) {
  const pr = e.price_total || e.price_current;
  const P = m.pricing || { low: 10, high: 20 };
  const lo = Number(P.low) || 10, hi = Number(P.high) > lo ? Number(P.high) : lo * 2;
  const N = fmtJs(l);
  const money = `((v, u) => ${N}(v, 2) + ' ' + (${JSON.stringify(CURRENCY)}[u] || u || ''))`;
  const out = [];
  if (e.pi_0) out.push(luxStat({
    entity: e.pi_0, name: T(l, "power_now"), icon: "mdi:flash",
    valueJs: "parseFloat(entity.state) || 0",
    textJs: `${N}((parseFloat(entity.state) || 0) / 1000, 1) + ' kW'`,
    update: [e.pi_0, e.cost_today].filter(Boolean),
    subJs: e.cost_today ? `(() => { const s = states['${e.cost_today}']; const v = s ? parseFloat(s.state) : NaN; ` +
      `return Number.isNaN(v) ? '' : ${money}(v, s.attributes.unit_of_measurement) + ' ${T(l, "today_w")}'; })()` : null,
    zones: [[1500, "102,187,106"], [5000, "255,179,0"], [1e12, "239,83,80"]] }));
  if (pr) out.push(luxStat({
    entity: pr, name: T(l, "price_now"), icon: "mdi:cash",
    valueJs: "parseFloat(entity.state) || 0",
    textJs: `${N}(parseFloat(entity.state) || 0, 1) + ' c'`,
    subJs: P.tariffs ? `(${JSON.stringify(tariffNames(l))}[entity.attributes.tariff] || '') + ' · ' + (entity.attributes.unit_of_measurement || '')`
      : "entity.attributes.unit_of_measurement || ''",
    zones: [[lo, "102,187,106"], [hi, "255,179,0"], [1e12, "239,83,80"]] }));
  return out;
}

// The cost tab, built from cost_view.js: heading, period picker, the total for the period, now,
// charts that follow the picker, history last. The period options are the same keys in every
// language; what is shown is translated.
function costTab(m, e, l, lux, apex, hass) {
  if (!e.cost_period || !e.cost_today) return null;
  const sel = e.cost_period;
  // the period options are the keys the period sensors end with (cost_today, kwh_24h, ...)
  const by = (prefix) => Object.fromEntries(COST_PERIODS.map((p) => [p, e[`${prefix}_${p}`]]).filter(([, id]) => id));
  const values = by("cost"), subs = by("kwh");
  const unit = ((hass.states[e.cost_today] || {}).attributes || {}).unit_of_measurement;
  const texts = {
    options: Object.fromEntries(COST_PERIODS.map((p) => [p, T(l, `cp_${p}`)])),
    titles: Object.fromEntries(COST_PERIODS.map((p) => [p, T(l, `cpt_${p}`)])),
    suffix: Object.fromEntries(COST_PERIODS.map((p) => [p, T(l, `cp_${p}`).toLowerCase()])),
    collecting: T(l, "cost_collecting"), history: T(l, "cost_history"), comma: comma_of(l),
  };
  const pr = e.price_total || e.price_current;
  const bars = (period, days, text) => e.cost_today ? [{ type: "heading", heading: text, heading_style: "subtitle" },
    { type: "statistics-graph", hide_legend: true,
    entities: [{ entity: e.cost_today, name: T(l, "cost_tab") }], stat_types: ["change"], period, days_to_show: days,
    chart_type: "bar", grid_options: { columns: "full", rows: "auto" } }] : [];
  const history = [...bars("day", 14, T(l, "cost_per_day")), ...bars("week", 84, T(l, "cost_per_week")),
    ...bars("month", 365, T(l, "cost_per_month"))];
  const title = T(l, "cost_tab");
  if (!(lux && apex)) {
    // Built-in cards in the same order: heading, picker, the total, now, a graph that follows the picker, history.
    const when = (p, card) => ({ type: "conditional", conditions: [{ condition: "state", entity: sel, state: p }], card });
    const days = { today: 1, "24h": 1, "7d": 7, month: 31, year: 365 };
    return { title, path: "cost", type: "sections", max_columns: 2, sections: [
      { type: "grid", cards: [
        { type: "heading", heading: title, heading_style: "title", icon: "mdi:cash-multiple" },
        full({ type: "tile", entity: sel, name: T(l, "cost_period"), features: [{ type: "select-options" }], features_position: "bottom" }),
        ...COST_PERIODS.filter((p) => values[p]).map((p) => when(p, full({ type: "tile", entity: values[p], name: `${title} · ${texts.options[p]}` }))),
        ...COST_PERIODS.filter((p) => subs[p]).map((p) => when(p, full({ type: "tile", entity: subs[p], name: texts.options[p] }))),
        ...(e.pi_0 ? [{ type: "tile", entity: e.pi_0, name: T(l, "power_now") }] : []),
        ...(pr ? [{ type: "tile", entity: pr, name: T(l, "price_now") }] : [])] },
      ...(e.pi_0 ? [{ type: "grid", cards: [
        { type: "heading", heading: T(l, "cost_charts"), heading_style: "title", icon: "mdi:chart-line" },
        ...COST_PERIODS.map((p) => when(p, full({ type: "statistics-graph", entities: [e.pi_0, ...(pr ? [pr] : [])], stat_types: ["mean"],
          period: days[p] > 7 ? "day" : "hour", days_to_show: days[p], hide_legend: false })))] }] : []),
      ...(history.length ? [{ type: "grid", cards: [{ type: "heading", heading: texts.history, heading_style: "title", icon: "mdi:history" }, ...history] }] : [])] };
  }
  const phases = [e.pi_1, e.pi_2, e.pi_3].filter(Boolean);
  const PH = ["#42a5f5", "#ffa726", "#66bb6a"];
  const charts = [];
  if (e.pi_0) charts.push({ kind: "live", title: pr ? T(l, "price_power_t") : T(l, "power_now"), chart: {
    apex_config: { chart: { height: 240 }, legend: { show: true } },
    series: [
      { entity: e.pi_0, name: T(l, "power_now"), type: "area", color: "#ffa726", opacity: 0.25, stroke_width: 2, yaxis_id: "w", extend_to: false, show: { legend_value: false } },
      ...(pr ? [{ entity: pr, name: T(l, "price_now"), type: "line", curve: "stepline", color: "#42a5f5", stroke_width: 2, yaxis_id: "c", extend_to: false, show: { legend_value: false } }] : [])],
    yaxis: [{ id: "w", min: 0, decimals: 0, apex_config: { tickAmount: 4, title: { text: "W" } } },
      ...(pr ? [{ id: "c", min: 0, decimals: 1, opposite: true, apex_config: { tickAmount: 4, title: { text: T(l, "price_axis") } } }] : [])] } });
  if (phases.length === 3) charts.push({ kind: "live", title: T(l, "power_per_phase"), chart: {
    stacked: true, apex_config: { chart: { height: 220 }, legend: { show: true } },
    series: phases.map((id, i) => ({ entity: id, name: `L${i + 1}`, type: "area", color: PH[i], opacity: 0.35, stroke_width: 1.5, extend_to: false, show: { legend_value: false } })),
    yaxis: [{ min: 0, decimals: 0, apex_config: { tickAmount: 4, title: { text: "W" } } }] } });
  const now = nowStats(m, e, l);
  const view = costView({ title, path: "cost", periodEntity: sel, texts, chartsHeading: T(l, "cost_charts"),
    hero: { title: T(l, "cost_total"), values, subs, unit: CURRENCY[unit] || unit || "€" },
    now: now.length ? [full({ type: "grid", columns: now.length, square: false, cards: now })] : [],
    charts, history });
  delete view.icon;                     // the other tabs of this dashboard show their names
  return view;
}

// The alarms of the meter: shown on the Overview only while one is on, and set on the Settings tab.
function alarmCards(e, l, lux) {
  const one = (id, key, icon, descJs) => id ? [{ type: "conditional", conditions: [{ condition: "state", entity: id, state: "on" }],
    card: lux ? luxButton({ entity: id, icon, rgb: "239,83,80",
      nameJs: `${JSON.stringify(T(l, key) + ": ")} + (entity.attributes.level === 'alarm' ? ${JSON.stringify(T(l, "al_alarm"))} : ${JSON.stringify(T(l, "al_warning"))})`,
      desc: `[[[ ${descJs} ]]]`, tap_action: { action: "more-info" } })
      : { type: "tile", entity: id, name: T(l, key), icon } }] : [];
  return [...one(e.alarm_fuse, "al_fuse", "mdi:fuse-alert", `const a = entity.attributes; return a.phase_a + ' A ' + ${JSON.stringify(T(l, "al_of"))} + ' ' + a.fuse_a + ' A (' + a.percent + ' %)';`),
    ...one(e.alarm_effect, "al_effect", "mdi:chart-bell-curve-cumulative", `const a = entity.attributes; return ${JSON.stringify(T(l, "al_proj") + " ")} + (a.projected_w / 1000).toFixed(1) + ' kW, ' + ${JSON.stringify(T(l, "al_limit").toLowerCase() + " ")} + (a.limit_w / 1000).toFixed(1) + ' kW';`)];
}

function overview(m, e, l, lux, apex, fuse, hass, advanced) {
  const pr = e.price_total || e.price_current;     // the total price from 1.11.0
  const P = m.pricing || { low: 10, high: 20 };
  const lo = Number(P.low) || 10, hi = Number(P.high) > lo ? Number(P.high) : lo * 2;
  const money = `((v, u) => ${fmtJs(l)}(v, 2) + ' ' + (${JSON.stringify(CURRENCY)}[u] || u || ''))`;
  const phases = [e.i_0, e.i_1, e.i_2].filter(Boolean);
  const top = lux ? [...alarmCards(e, l, true), ...statusChips(m, e, l, hass, advanced)] : alarmCards(e, l, false);  // across the whole width
  const cards = [];
  if (lux) {
    const hero = [];
    hero.push(...nowStats(m, e, l));
    if (phases.length) {
      const max = `Math.max(...${JSON.stringify(phases)}.map(id => parseFloat((states[id] || {}).state) || 0))`;
      hero.push(luxStat({
        entity: phases[0], name: T(l, "phase_max"), icon: "mdi:sine-wave", update: phases,
        valueJs: `${max} / ${fuse}`,
        textJs: `${fmtJs(l)}(${max}, 1) + ' A'`,
        subJs: `'${T(l, "max")} ${fuse} A'`,
        zones: [[0.64, "102,187,106"], [0.9, "255,179,0"], [1e12, "239,83,80"]] }));
    }
    top.push(full({ type: "grid", columns: hero.length, square: false, cards: hero }));
  } else {
    const hero = [];
    if (e.pi_0) hero.push({ type: "gauge", entity: e.pi_0, name: T(l, "power_now"), min: 0, max: 11000, needle: true,
      segments: [{ from: 0, color: "#66bb6a" }, { from: 1500, color: "#ffa726" }, { from: 5000, color: "#ef5350" }] });
    if (pr) hero.push({ type: "gauge", entity: pr, name: T(l, "price_now"), min: 0, max: hi * 2, needle: true,
      segments: [{ from: 0, color: "#66bb6a" }, { from: lo, color: "#ffa726" }, { from: hi, color: "#ef5350" }] });
    if (hero.length) top.push(full(grid2(hero)));
    const costs = [e.cost_today && { type: "tile", entity: e.cost_today, name: T(l, "cost_today") },
      e.cost_month && { type: "tile", entity: e.cost_month, name: T(l, "cost_month") }].filter(Boolean);
    if (costs.length) top.push(full(grid2(costs)));
  }
  if (phases.length) {
    cards.push(heading(T(l, "phases"), "mdi:sine-wave"));
    // luxury: glass tiles in the number format of the cards (the built-in gauge shows the sensor's own precision)
    cards.push(full(grid3(phases.map((id, i) => lux ? luxStat({
      entity: id, name: `L${i + 1}`, icon: "mdi:sine-wave",
      valueJs: `(parseFloat(entity.state) || 0) / ${fuse}`,
      textJs: `${fmtJs(l)}(parseFloat(entity.state) || 0, 1) + ' A'`,
      subJs: `'${T(l, "max")} ${fuse} A'`,
      zones: [[0.64, "102,187,106"], [0.9, "255,179,0"], [1e12, "239,83,80"]] }) : ({
      type: "gauge", entity: id, name: `L${i + 1}`, min: 0, max: fuse, needle: true,
      segments: [{ from: 0, color: "#66bb6a" }, { from: Math.round(fuse * 0.64), color: "#ffa726" },
        { from: Math.round(fuse * 0.9), color: "#ef5350" }] })))));
  }
  const charts = [];
  if (apex && pr && e.pi_0) {
    charts.push(heading(T(l, "price_power"), "mdi:chart-line"));
    charts.push(full({
      type: "custom:apexcharts-card", graph_span: "24h", span: { start: "day" },
      experimental: { color_threshold: true },
      header: { show: false },
      now: { show: true, color: "#ffd54f", label: "" },
      apex_config: { legend: { show: true }, chart: { height: 230 } },
      yaxis: [{ id: "p", min: 0, decimals: 1, apex_config: { tickAmount: 4, title: { text: T(l, "kw_axis") } } },
        { id: "c", min: 0, opposite: true, decimals: 0, apex_config: { tickAmount: 4, title: { text: T(l, "price_axis") } } }],
      series: [
        { entity: e.pi_0, name: T(l, "power_now"), unit: "kW", yaxis_id: "p", show: { legend_value: false }, type: "area", curve: "smooth", color: "#ffb300",
          opacity: 0.25, stroke_width: 1.8, extend_to: false, transform: "return x / 1000;", group_by: { func: "avg", duration: "5min" } },
        { entity: pr, name: T(l, "price_now"), unit: "c/kWh", yaxis_id: "c", show: { legend_value: false }, type: "line", curve: "stepline", color: priceColor(hass, pr, lo, hi),
          stroke_width: 2, extend_to: false,
          data_generator: "return (entity.attributes.prices || []).map(p => [p[0], Number(p[1])]);",
          color_threshold: [{ value: 0, color: "#66bb6a" }, { value: lo, color: "#ffa726" }, { value: hi, color: "#ef5350" }] },
      ] }));
  } else if (e.pi_0) {
    charts.push(heading(T(l, "power_24h"), "mdi:chart-line"));
    charts.push(full({ type: "history-graph", hours_to_show: 24,
      entities: [{ entity: e.pi_0, name: T(l, "power_now") }, ...(pr ? [{ entity: pr, name: T(l, "price_now") }] : [])] }));
  }
  const days = e.ic ? [heading(T(l, "per_day"), "mdi:chart-bar"), full({ type: "statistics-graph", hide_legend: true,
    entities: [{ entity: e.ic, name: T(l, "per_day") }],
    stat_types: ["change"], period: "day", days_to_show: 7, chart_type: "bar" })] : [];
  return { title: T(l, "overview"), path: "overview", type: "sections", max_columns: 2,
    sections: [
      ...(top.length ? [{ type: "grid", column_span: 2, cards: top }] : []),
      ...(charts.length ? [{ type: "grid", cards: charts }] : []),
      ...(cards.length || days.length ? [{ type: "grid", cards: [...cards, ...days] }] : [])] };
}

// --- Technology and Diagnostics as glass panels with status dots (as on the Cozify Hub dashboard) ---
function techButtons(m, e, l) {
  const buttons = [];
  if (m.host) buttons.push(luxButton({ name: T(l, "webui"), icon: "mdi:open-in-new", rgb: "100,181,246",
    tap_action: { action: "url", url_path: `http://${m.host}/ui` } }));
  return buttons;
}

function luxTechView(m, e, l) {
  const N = fmtJs(l);
  const left = [heading(T(l, "integration"), "mdi:puzzle")];
  const buttons = techButtons(m, e, l);
  if (buttons.length) left.push(grid2(buttons));
  if (e.price_total) {
    const ids = [e.price_total, e.cost_today, e.cost_month, e.cheapest_period_start].filter(Boolean);
    const P = m.pricing || {};
    left.push(heading(T(l, "price_panel"), "mdi:cash-multiple"));
    left.push(luxPanel({ entity: e.price_total, update: ids, rgbJs: `(() => { const v = num(st('${e.price_total}')); return v === null ? GREY : v < ${Number(P.low) || 10} ? GREEN : v < ${Number(P.high) || 20} ? AMBER : RED; })()`, htmlJs: `
      const A = (states['${e.price_total}'] || {}).attributes || {};
      const TN = ${JSON.stringify(tariffNames(l))}; const CUR = ${JSON.stringify(CURRENCY)};
      const N = ${N}; const c = (v) => v === null || v === undefined ? '–' : N(v, 1) + ' c';
      const money = (id) => { const s = id && states[id]; const v = s ? parseFloat(s.state) : NaN;
        return Number.isNaN(v) ? '–' : N(v, 2) + ' ' + (CUR[s.attributes.unit_of_measurement] || s.attributes.unit_of_measurement || ''); };
      let out = line(BLUE, '<b>${T(l, "p_total")}</b>', '<b>' + c(num(st('${e.price_total}'))) + '</b>');
      out += line(GREY, A.spot_pricing ? '${T(l, "p_spot")}' : '${T(l, "p_energy")}', c(A.energy));
      if (A.margin) out += line(GREY, '${T(l, "p_margin")}', c(A.margin));
      if (A.transfer) out += line(GREY, '${T(l, "p_transfer")}' + (A.tariff && A.tariff !== 'flat' ? ' · ' + (TN[A.tariff] || A.tariff) : ''), c(A.transfer));
      if (A.tax) out += line(GREY, '${T(l, "p_tax")}', c(A.tax));
      ${e.cost_today ? `out += line(AMBER, '${T(l, "cost_today")}', money('${e.cost_today}'));` : ""}
      ${e.cost_month ? `{ const f = at('${e.cost_month}', 'fixed_fees'); out += line(AMBER, '${T(l, "cost_month")}' + (f ? '<br>' + muted('${T(l, "fees_incl")} ' + N(f, 2)) : ''), money('${e.cost_month}')); }` : ""}
      ${e.cheapest_period_start ? `{ const s = st('${e.cheapest_period_start}'); const h = at('${e.cheapest_period_start}', 'hours');
        if (s && s !== 'unknown' && s !== 'unavailable') out += line(GREEN, '${T(l, "cheapest")}'.replace('{0}', h), when(s) + '<br>' + muted(c(at('${e.cheapest_period_start}', 'average_price')))); }` : ""}
      if (!A.configured) out += '<div style="padding-top:6px">' + muted('${T(l, "price_setup")}') + '</div>';
      return out;` }));
  }
  const d = e.data_source;
  if (m.sse && d) {
    const ST = Object.fromEntries(["connected", "unsupported", "error", "starting", "stopped"].map((k) => [k, T(l, "st_" + k)]));
    left.push(heading(T(l, "live"), "mdi:access-point-network"));
    left.push(luxPanel({ entity: d, update: [d], rgbJs: `({connected: GREEN, error: RED}[at('${d}', 'stream_status')] || AMBER)`, htmlJs: `
      const ST = ${JSON.stringify(ST)};
      const ss = at('${d}', 'stream_status');
      const src = st('${d}');
      let out = line(src === 'sse' ? GREEN : AMBER, '${T(l, "source")}', src === 'sse' ? '${T(l, "sse")}' : '${T(l, "polling")}');
      out += line(ss === 'connected' ? GREEN : ss === 'error' ? RED : AMBER, '${T(l, "stream_status")}', ST[ss] || ss || '–');
      out += line(GREY, '${T(l, "messages")}', at('${d}', 'stream_messages') ?? '–');
      out += line((at('${d}', 'reconnects') || 0) > 5 ? AMBER : GREY, '${T(l, "reconnects")}', at('${d}', 'reconnects') ?? 0);
      out += line(GREY, '${T(l, "last_message")}', when(at('${d}', 'last_stream_message')));
      const err = at('${d}', 'last_error'); if (err) out += line(RED, '${T(l, "last_error")}', escH(err));
      return out;` }));
    left.push(heading(T(l, "sse_or_polling"), "mdi:swap-horizontal"), { type: "history-graph", hours_to_show: 24, entities: [{ entity: d, name: T(l, "source") }] });
  }
  const sections = [{ type: "grid", cards: left }];
  return { title: T(l, "tech"), path: "technology", type: "sections", max_columns: 2, sections };
}

function luxDiagnosticsView(m, e, l, fuse) {
  const N = fmtJs(l);
  const ids = (keys) => keys.map((k) => e[k]).filter(Boolean);
  const E = Object.fromEntries(Object.entries(e));
  const watch = ids(["conf_online", "pi_0", "data_source", "u_0", "u_1", "u_2", "max_i_0", "max_i_1", "max_i_2"]);
  const issues = `
    const N = ${N}; const E = ${JSON.stringify(E)}; const out = [];
    const ps = st(E.pi_0); if (!ps || ps === 'unavailable' || ps === 'unknown') out.push('${T(l, "meter_err")}');
    const cloud = st(E.conf_online); if (cloud && !['online', 'on', 'true', 'connected'].includes(String(cloud).toLowerCase())) out.push('${T(l, "cloud_offline")}');
    if (E.data_source && at(E.data_source, 'stream_status') === 'error') out.push('${T(l, "stream_err")}'.replace('{0}', escH(at(E.data_source, 'last_error') || '${T(l, "st_error")}')));
    ['u_0', 'u_1', 'u_2'].forEach((k, i) => { const v = num(st(E[k])); if (v !== null && (v < 207 || v > 253)) out.push('${T(l, "voltage_out")}'.replace('{0}', 'L' + (i + 1)).replace('{1}', v.toFixed(0))); });
    ['max_i_0', 'max_i_1', 'max_i_2'].forEach((k, i) => { const v = num(st(E[k])); if (v !== null && v >= ${fuse} * 0.9) out.push('${T(l, "near_fuse")}'.replace('{0}', 'L' + (i + 1)).replace('{1}', N(v, 1)).replace('{2}', ${fuse})); });`;
  const left = [heading(T(l, "needs_attention"), "mdi:alert-circle-outline"),
    luxPanel({ entity: watch[0], update: watch, rgbJs: `(() => { ${issues} return out.length ? RED : GREEN; })()`, htmlJs: `${issues}
      if (!out.length) return line(GREEN, '${T(l, "all_ok")}', '');
      return out.map((t) => line(RED, t, '')).join('');` })];
  // Something wrong? The same button as in Settings: one tap to the integration page (Configure > Report a problem).
  if (m.report) left.push(luxButton({ name: T(l, "set_report"), desc: T(l, "set_report_d"), icon: "mdi:email-fast-outline", rgb: "129,199,132",
    tap_action: { action: "navigate", navigation_path: `/config/integrations/integration/${DOMAIN}` } }));
  const conn = ["conf_online", "conf_v", "ip_address", "conf_wifi_ssid"].filter((k) => e[k]);
  if (conn.length) {
    left.push(heading(T(l, "connection"), "mdi:lan-connect"));
    left.push(luxPanel({ entity: e[conn[0]], update: ids(conn), rgbJs: "BLUE", htmlJs: `
      const C = ${JSON.stringify(conn.map((k) => [k, e[k], T(l, "n_" + k)]))};
      return C.map(([k, id, label]) => { const v = st(id); const ok = k !== 'conf_online' || ['online', 'on', 'true', 'connected'].includes(String(v).toLowerCase());
        return line(ok ? (k === 'conf_online' ? GREEN : GREY) : RED, label, escH(v ?? '–')); }).join('');` }));
  }
  if (e.conf_online) left.push(heading(T(l, "cloud_7d"), "mdi:cloud-check-outline"), { type: "history-graph", hours_to_show: 168,
    entities: [{ entity: e.conf_online, name: T(l, "n_conf_online") }] });
  const ph = ids(["u_0", "u_1", "u_2", "i_0", "i_1", "i_2", "max_i_0", "max_i_1", "max_i_2"]);
  const right = [heading(T(l, "phases_w"), "mdi:sine-wave"),
    luxPanel({ entity: ph[0], update: ph, rgbJs: "BLUE", htmlJs: `
      const N = ${N}; const E = ${JSON.stringify(E)};
      const f = (k, d) => { const v = num(st(E[k])); return v === null ? '–' : N(v, d); };
      let out = '';
      for (const i of [0, 1, 2]) {
        const u = num(st(E['u_' + i])), mx = num(st(E['max_i_' + i]));
        const rgb = (u !== null && (u < 207 || u > 253)) || (mx !== null && mx >= ${fuse} * 0.9) ? RED : (mx !== null && mx >= ${fuse} * 0.64 ? AMBER : GREEN);
        out += line(rgb, '<b>L' + (i + 1) + '</b>', f('u_' + i, 1) + ' V · ' + f('i_' + i, 1) + ' A<br>' + muted('${T(l, "max")} ' + f('max_i_' + i, 1) + ' A'));
      }
      return out + '<div style="padding-top:6px">' + muted('${T(l, "fuse_w")} ${fuse} A') + '</div>';` })];
  const en = ["ic", "ec", "peak_pi"].filter((k) => e[k]);
  if (en.length) {
    right.push(heading(T(l, "energy"), "mdi:lightning-bolt"));
    right.push(luxPanel({ entity: e[en[0]], update: ids(en), rgbJs: "AMBER", htmlJs: `
      const N = ${JSON.stringify(en.map((k) => [e[k], T(l, { ic: "import_total", ec: "export_total", peak_pi: "peak_import" }[k])]))};
      const fmt = (s) => { if (!s) return '–'; const u = s.attributes.unit_of_measurement || ''; let v = parseFloat(s.state);
        if (Number.isNaN(v)) return s.state; let unit = u;
        if (u === 'W' && v >= 1000) { v = v / 1000; unit = 'kW'; }
        return v.toLocaleString('${l === "en" ? "en-GB" : l === "fi" ? "fi-FI" : "sv-SE"}', { maximumFractionDigits: unit === 'kWh' ? 0 : 2 }) + ' ' + unit; };
      return N.map(([id, label]) => line(GREY, label, fmt(states[id]))).join('');` }));
  }
  const devKeys = ["serial_number", "mac_address", "conf_fuse", "conf_channel", "conf_timezone", "ts"].filter((k) => e[k]);
  if (devKeys.length) {
    right.push(heading(T(l, "device_info"), "mdi:information-outline"));
    right.push(luxPanel({ entity: e[devKeys[0]], update: ids(devKeys), rgbJs: "GREY", htmlJs: `
      const D = ${JSON.stringify(devKeys.map((k) => [k, e[k], T(l, "n_" + k)]))};
      return D.map(([k, id, label]) => { const s = states[id]; let v = s ? s.state : '–';
        if (k === 'ts') v = when(v); else if (s && s.attributes.unit_of_measurement) v += ' ' + s.attributes.unit_of_measurement;
        return line(GREY, label, escH(v)); }).join('');` }));
  }
  // Last on the view, small: who stands behind the integration and what support to expect.
  right.push(full({ type: "markdown", text_only: true, content: `<font color="gray">${T(l, "disclaimer")}</font>` }));
  return { title: T(l, "diagnostics"), path: "diagnostics", type: "sections", max_columns: 2,
    sections: [{ type: "grid", cards: left }, { type: "grid", cards: right }] };
}

// The Settings view (docs/UI_STANDARD.md): always the last tab, also without the advanced tabs. The switches live
// here and nowhere else; More has the links.
function settingsView(m, e, l, lux) {
  const open = (path) => ({ action: "navigate", navigation_path: path });
  const integration = `/config/integrations/integration/${DOMAIN}`;
  const on = T(l, "set_on"), off = T(l, "set_off");
  const switches = [["setting_dashboard_advanced", "set_advanced", "mdi:tune-variant", "100,181,246"],
    ["setting_prefer_sse", "set_sse", "mdi:broadcast", "77,208,225"]].filter(([k]) => e[k]).map(([k, label, icon, rgb]) => {
    const name = T(l, label), desc = T(l, label + "_d");
    return lux ? luxButton({ entity: e[k], icon, rgb, desc, nameJs: `${JSON.stringify(name + ": ")} + (entity.state === 'on' ? '${on}' : '${off}')`, tap_action: { action: "toggle" } })
      : { type: "button", entity: e[k], name, icon, show_state: true, tap_action: { action: "toggle" } };
  });
  const link = (key, icon, rgb, path, descJs, update) => {
    if (!lux) return { type: "button", name: T(l, key), icon, tap_action: open(path) };
    const card = luxButton({ name: T(l, key), desc: descJs ? `[[[ ${descJs} ]]]` : T(l, key + "_d"), icon, rgb, tap_action: open(path) });
    return update && update.length ? { ...card, triggers_update: update } : card;
  };
  // Price: one compact card with the current margin, tax and monthly fees; every price setting is changed in
  // Change settings, so the tab has no sliders. The number entities stay for automations.
  const price = ["setting_price_margin", "setting_electricity_tax", "setting_fee_energy_month", "setting_fee_transfer_month"].map((k) => e[k] || "");
  const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
  const loc = l === "en" ? "en-GB" : l === "fi" ? "fi-FI" : "sv-SE";
  const priceJs = `const P = ${JSON.stringify(price)};
      const f = (id) => { const s = id && states[id]; const v = s ? parseFloat(s.state) : NaN;
        return Number.isNaN(v) ? '–' : v.toLocaleString('${loc}', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
      const u = (id, d) => (id && states[id] && states[id].attributes.unit_of_measurement) || d;
      return ${JSON.stringify(cap(T(l, "set_margin")) + " ")} + f(P[0]) + ' ' + u(P[0], 'c/kWh') + ' · ' + ${JSON.stringify(T(l, "set_tax") + " ")} + f(P[1]) + ' ' + u(P[1], 'c/kWh') +
        ' · ' + ${JSON.stringify(T(l, "set_fees") + " ")} + f(P[2]) + ' + ' + f(P[3]) + ' ' + u(P[2], 'EUR/month');`;
  const iv = e.setting_update_interval;
  const configureJs = iv ? `const s = states['${iv}']; const v = s ? parseFloat(s.state) : NaN;
      return ${JSON.stringify(T(l, "set_configure_d"))} + (Number.isNaN(v) ? '' : ' (' + Math.round(v) + ' s)');` : null;
  const alarms = e.setting_alarm_warn_pct && e.setting_alarm_effect_limit_w && e.alarm_fuse && e.alarm_effect ? [
    lux ? luxButton({ entity: e.alarm_fuse, icon: "mdi:fuse-alert", rgb: "239,83,80", name: T(l, "al_fuse"),
      desc: `[[[ const w = states['${e.setting_alarm_warn_pct}']; const f = entity.attributes.fuse_a; return ${JSON.stringify(T(l, "al_warns") + " ")} + (w ? Math.round(w.state) : '–') + ' % ' + ${JSON.stringify(T(l, "al_fuse_d"))} + (f ? ' (' + f + ' A)' : ''); ]]]`,
      tap_action: { action: "more-info", entity: e.setting_alarm_warn_pct } })
      : { type: "button", entity: e.alarm_fuse, name: T(l, "al_fuse"), icon: "mdi:fuse-alert", show_state: true, tap_action: { action: "more-info", entity: e.setting_alarm_warn_pct } },
    lux ? luxButton({ entity: e.alarm_effect, icon: "mdi:chart-bell-curve-cumulative", rgb: "255,138,101", name: T(l, "al_effect"),
      desc: `[[[ const own = states['${e.setting_alarm_effect_limit_w}']; const a = entity.attributes; const v = own ? parseFloat(own.state) : 0;
        return ${JSON.stringify(T(l, "al_limit") + ": ")} + (v > 0 ? v.toFixed(1) + ' kW (' + ${JSON.stringify(T(l, "al_own"))} + ')' : (a.month_peak_w / 1000).toFixed(1) + ' kW (' + ${JSON.stringify(T(l, "al_month"))} + ')') + ' · ' + (a.periods || 4) + ' × 15 min'; ]]]`,
      tap_action: { action: "more-info", entity: e.setting_alarm_effect_limit_w } })
      : { type: "button", entity: e.alarm_effect, name: T(l, "al_effect"), icon: "mdi:chart-bell-curve-cumulative", show_state: true, tap_action: { action: "more-info", entity: e.setting_alarm_effect_limit_w } }] : [];
  const features = [...switches, ...alarms];
  const cards = [
    ...(features.length ? [heading(T(l, "set_features"), "mdi:toggle-switch-outline"), ...features] : []),
    heading(T(l, "set_more"), "mdi:cog-outline"),
    ...(price.some(Boolean) ? [link("set_price", "mdi:cash-multiple", "102,187,106", integration, priceJs, price.filter(Boolean))] : []),
    link("set_configure", "mdi:cog", "255,202,40", integration, configureJs, iv ? [iv] : null),
    ...(m.report ? [link("set_report", "mdi:email-fast-outline", "129,199,132", integration)] : []),
    link("set_repairs", "mdi:wrench-outline", "239,154,154", "/config/repairs"),
    full({ type: "markdown", text_only: true, content: `<font color="gray">${T(l, "set_note")}</font>` }),
    full({ type: "markdown", text_only: true, content: `<font color="gray">${T(l, "disclaimer")}</font>` })];
  return { title: T(l, "settings"), path: "settings", type: "sections", max_columns: 2,
    sections: [{ type: "grid", cards }] };
}

function techView(m, e, l, lux) {
  if (lux) return luxTechView(m, e, l);
  const left = [heading(T(l, "integration"), "mdi:puzzle")];
  const buttons = [];
  if (m.host) {
    const url = { action: "url", url_path: `http://${m.host}/ui` };
    buttons.push(lux ? luxButton({ name: T(l, "webui"), icon: "mdi:open-in-new", rgb: "100,181,246", tap_action: url })
      : { type: "button", name: T(l, "webui"), icon: "mdi:open-in-new", tap_action: url, show_state: false });
  }
  if (buttons.length) left.push(grid2(buttons));

  if (m.sse) {
    const d = e.data_source;
    const st = ["connected", "unsupported", "error", "starting", "stopped"]
      .map((k) => `'${k}': '${T(l, "st_" + k)}'`).join(", ");
    left.push(heading(T(l, "live"), "mdi:access-point-network"));
    left.push({ type: "markdown", content: !d ? T(l, "sse_off") :
      `{% set s = '${d}' %}{% set last = state_attr(s, 'last_stream_message') %}| | |\n|---|---|\n` +
      `| ${T(l, "source")} | **{{ '${T(l, "sse")}' if is_state(s, 'sse') else '${T(l, "polling")}' }}** |\n` +
      `| ${T(l, "stream_status")} | {{ {${st}}.get(state_attr(s, 'stream_status'), state_attr(s, 'stream_status')) }} |\n` +
      `| ${T(l, "messages")} | {{ state_attr(s, 'stream_messages') }} |\n` +
      `| ${T(l, "reconnects")} | {{ state_attr(s, 'reconnects') if state_attr(s, 'reconnects') is not none else '–' }} |\n` +
      `| ${T(l, "last_message")} | {{ (last | as_datetime | as_local).strftime('%H:%M:%S') if last else '–' }} |\n` +
      `| ${T(l, "last_error")} | {{ state_attr(s, 'last_error') or '–' }} |` });
    if (d) left.push(heading(T(l, "sse_or_polling"), "mdi:swap-horizontal"), { type: "history-graph", hours_to_show: 24, entities: [{ entity: d, name: T(l, "source") }] });
  }

  const sections = [{ type: "grid", cards: left }];
  return { title: T(l, "tech"), path: "technology", type: "sections", max_columns: 2, sections };
}

function diagnosticsView(m, e, l, hass, lux, fuse) {
  if (lux) return luxDiagnosticsView(m, e, l, fuse);
  const rows = (keys) => keys.filter((k) => e[k]).map((k) => ({ entity: e[k], name: T(l, `n_${k}`) }));
  const list = (keys) => ({ type: "entities", show_header_toggle: false, state_color: true, entities: rows(keys) });
  const left = [heading(T(l, "connection"), "mdi:lan-connect"),
    list(["conf_online", "conf_v", "ip_address", "conf_wifi_ssid"])];
  if (e.conf_online) left.push(heading(T(l, "cloud_7d"), "mdi:cloud-check-outline"), { type: "history-graph", hours_to_show: 168,
    entities: [{ entity: e.conf_online, name: T(l, "n_conf_online") }] });
  const dc = l === "en" ? "." : ",";
  const v = (k) => e[k] ? `{{ (states('${e[k]}') | float(0) | round(1) | string) | replace('.', '${dc}') }}` : "–";
  const right = [heading(T(l, "phases_tbl"), "mdi:sine-wave"), { type: "markdown", content:
    `| | V | A | ${T(l, "max")} A |\n|---|---:|---:|---:|\n` +
    [0, 1, 2].map((i) => `| **L${i + 1}** | ${v(`u_${i}`)} | ${v(`i_${i}`)} | ${v(`max_i_${i}`)} |`).join("\n") },
  heading(T(l, "energy"), "mdi:lightning-bolt"),
  { type: "entities", show_header_toggle: false, entities: [
    e.ic && { entity: e.ic, name: T(l, "import_total") }, e.ec && { entity: e.ec, name: T(l, "export_total") },
    e.peak_pi && { entity: e.peak_pi, name: T(l, "peak_import") }].filter(Boolean) }];
  const sections = [{ type: "grid", cards: left }, { type: "grid", cards: right },
    { type: "grid", cards: [heading(T(l, "device_info"), "mdi:information-outline"),
      list(["serial_number", "mac_address", "conf_fuse", "conf_channel", "conf_timezone", "ts"])] }];
  return { title: T(l, "diagnostics"), path: "diagnostics", type: "sections", max_columns: 3, sections };
}

async function defined(tag, ms) {
  if (customElements.get(tag)) return true;
  return Promise.race([customElements.whenDefined(tag).then(() => true),
    new Promise((res) => setTimeout(() => res(false), ms))]);
}

// Tab labels (the Cozify rule, same as the Cozify HUB dashboard): the name of the tab as text; with six tabs or
// more they do not fit a phone, so then every tab gets an icon instead (the name stays as its label).
const TAB_ICONS = { overview: "mdi:home", cost: "mdi:cash-multiple", technology: "mdi:router-wireless",
  diagnostics: "mdi:stethoscope", settings: "mdi:tune-variant" };
function tabIcons(views) {
  if (views.length < 6) return;
  views.forEach((v) => { v.icon = TAB_ICONS[v.path] || "mdi:view-dashboard"; });
}

class CozifyHanDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    const l = lang(hass);
    let meters = [];
    try {
      meters = (await hass.callWS({ type: WS })).meters || [];
    } catch (err) {
      meters = [];
    }
    if (!meters.length) {
      return { title: "Cozify HAN", views: [{ title: T(l, "overview"), cards: [{ type: "markdown", content: T(l, "no_meter") }] }] };
    }
    // wait for the custom cards at once (they load in parallel), at most 1.5 s
    const [hasButton, hasApex, hasSankey] = config.luxury === false ? [false, false, false]
      : await Promise.all([defined("button-card", 1500), defined("apexcharts-card", 1500), defined("sankey-chart", 1500)]);
    const lux = hasButton;
    const apex = lux && hasApex;
    const build = (m, diag = "diagnostics") => {  // diag: the diagnostics view's path
      const e = m.entities || {};
      const fuse = parseFloat((hass.states[e.conf_fuse] || {}).state) || 25;
      const cost = costTab(m, e, l, lux, apex, hass);
      const advanced = !!config.advanced || !!m.advanced;     // the dashboard option, or the switch on the Settings tab
      const views = [overview(m, e, l, lux, apex, fuse, hass, advanced ? diag : false), ...(cost ? [cost] : [])];
      if (advanced) views.push(techView(m, e, l, lux), diagnosticsView(m, e, l, hass, lux, fuse));
      views.push(settingsView(m, e, l, lux));                // always last
      tabIcons(views);
      return views;
    };
    // a dashboard that names an entry of the Cozify HAN integration shows the entry it moved to
    const picked = meters.find((x) => config.entry_id && (x.entry_id === config.entry_id || x.moved_from === config.entry_id));
    // A device marked as a test device is not one of the houses (it can still be picked by its entry).
    if (meters.some((x) => !x.test)) meters = meters.filter((x) => !x.test);
    if (picked || meters.length === 1) {
      const m = picked || meters[0];
      return { title: meters.length > 1 ? m.title : "Cozify HAN", views: build(m) };
    }
    // Several HANs: one tab per HAN (its overview); its other views open from buttons on it.
    const slug = (t, i) => (String(t).toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "han") + "-" + (i + 1);
    const go = (path) => ({ action: "navigate", navigation_path: `/${window.location.pathname.split("/")[1]}/${path}` });
    const views = [];
    meters.forEach((m, i) => {
      const prefix = slug(m.title, i), own = build(m, `${prefix}-diagnostics`);
      const links = own.slice(1).map((v) => ({ title: v.title, path: `${prefix}-${v.path}`, icon: v.path === "cost" ? "mdi:cash" : v.path === "settings" ? "mdi:cog-outline" : v.path === "technology" ? "mdi:chip" : "mdi:stethoscope" }));
      own.forEach((v, k) => {
        v.path = k === 0 ? prefix : `${prefix}-${v.path}`;
        if (k === 0) { v.title = m.title; v.icon = undefined; } else { v.subview = true; v.title = `${m.title}: ${v.title}`; v.back_path = `/${window.location.pathname.split("/")[1]}/${prefix}`; }
      });
      const nav = { type: "grid", column_span: 2, cards: [{ type: "grid", columns: links.length, square: false,
        grid_options: { columns: "full", rows: "auto" },
        cards: links.map((x) => (lux ? luxButton({ name: x.title, icon: x.icon, rgb: "100,181,246", tap_action: go(x.path) })
          : { type: "button", name: x.title, icon: x.icon, tap_action: go(x.path) })) }] };
      own[0].sections = [nav, ...(own[0].sections || [])];
      views.push(...own);
    });
    return { title: "Cozify HAN", views };
  }

  static async getConfigElement() {
    return document.createElement(`${TYPE}-strategy-editor`);
  }
}

class CozifyHanStrategyEditor extends HTMLElement {
  set hass(hass) { this._hass = hass; this._render(); }

  setConfig(config) { this._config = config; this._render(); }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.addEventListener("value-changed", (ev) => {
        this._config = { ...this._config, ...ev.detail.value };
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    const l = lang(this._hass);
    this._form.hass = this._hass;
    this._form.data = { advanced: false, luxury: true, ...this._config };
    this._form.schema = [
      { name: "advanced", selector: { boolean: {} } },
      { name: "luxury", selector: { boolean: {} } },
      { name: "entry_id", selector: { config_entry: { integration: DOMAIN } } },
    ];
    this._form.computeLabel = (s) => T(l, `opt_${s.name}`);
  }
}

// Whether this integration shows the dashboard: it has a Cozify HAN, and the HAN the dashboard names (if it
// names one) is here, as itself or moved here. The last answer is kept for the editor.
let ownMeters = false;
async function showsHere(config, hass) {
  let meters = [];
  try {
    meters = (await hass.callWS({ type: WS })).meters || [];
  } catch (err) {
    meters = [];
  }
  const id = config && config.entry_id;
  ownMeters = meters.length > 0 && (!id || meters.some((m) => m.entry_id === id || m.moved_from === id));
  return ownMeters;
}

const earlier = customElements.get(`ll-strategy-dashboard-${TYPE}`);
if (earlier && earlier !== CozifyHanDashboardStrategy) {
  // The Cozify HAN integration (cozify_han), installed beside this one while its HAN moves here, defined the
  // same dashboard type first; a type is defined once. This one answers for it once it has a HAN of its own,
  // and the earlier one keeps answering for a HAN that has not moved yet.
  const theirs = { generate: earlier.generate.bind(earlier), getConfigElement: earlier.getConfigElement.bind(earlier) };
  const editorTag = customElements.get(`${TYPE}-strategy-editor`) ? `${TYPE}-strategy-editor-cozify` : `${TYPE}-strategy-editor`;
  if (!customElements.get(editorTag)) customElements.define(editorTag, CozifyHanStrategyEditor);
  earlier.generate = async (config, hass) => ((await showsHere(config, hass))
    ? CozifyHanDashboardStrategy.generate(config, hass) : theirs.generate(config, hass));
  earlier.getConfigElement = async () => (ownMeters ? document.createElement(editorTag) : theirs.getConfigElement());
} else if (!earlier) {
  customElements.define(`ll-strategy-dashboard-${TYPE}`, CozifyHanDashboardStrategy);
  customElements.define(`${TYPE}-strategy-editor`, CozifyHanStrategyEditor);
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: TYPE,
    strategyType: "dashboard",
    name: "Cozify HAN",
    description: T(lang(document.querySelector("home-assistant")?.hass), "strategy_desc"),
    documentationURL: "https://github.com/cozify/han-home-assistant",
  });
}
