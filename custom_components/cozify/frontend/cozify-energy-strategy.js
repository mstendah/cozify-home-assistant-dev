/*
 * Cozify: a ready-made dashboard for appliance learning.
 *
 * Served by the integration and loaded on every page. From Home Assistant 2026.5
 * it is offered under Community dashboards when adding a dashboard. On older
 * versions use:   strategy:
 *                   type: custom:cozify-energy
 *
 * The first tab shows the appliances recognised from the house meter (whichever
 * meter the entry follows: a Cozify HAN, a Cozify Hub or plain entities), where the
 * electricity went, and the questions about unknown events.
 *
 * Options (Edit dashboard -> the strategy editor, or YAML):
 *   advanced: false   true adds the Learning tab (statistics, metered devices, hints,
 *                     learning from history)
 *   luxury:   true    glowing cards when button-card is installed (from the Marketplace);
 *                     built-in cards otherwise
 *   entry_id:         which entry (meter), when there are several
 *
 * The entities are looked up with the websocket command cozify/energy_dashboard,
 * so renaming them does not break the dashboard.
 */
const TYPE = "cozify-energy";
const DOMAIN = "cozify";
const WS = `${DOMAIN}/energy_dashboard`;
const TITLE = "Cozify Energy";

const STR = {
  en: {
    appliances: "Appliances", power_now: "Power", price_now: "Price", running: "Recognised appliances",
    none_named: "No appliances named yet. Name an event below and it gets its own card here.", name_events: "Name events",
    pick: "Event to name", name: "Name", category: "Category", do_name: "Name it", do_ignore: "Ignore", unknown: "Unknown events",
    unknown_help: "Pick an event, write what it was and press Name it. Give the same name to the same appliance, even if the power differs.",
    no_unknown: "No unknown events right now.", learning_off: "Appliance learning is off",
    learning_off_text: "Appliance learning is not running for this meter. See **Settings → Devices & services → Cozify**.",
    integration: "Integration", learn_history: "Learn from history",
    learn_confirm: "Look through the last 7 days of history for appliances? It takes a few minutes and sends no notifications.",
    learning_running: "Learning…", days: "days", learning: "Learning", unknown_cycles: "Unknown cycles",
    auto: "Recognised automatically", labelled: "Named by you", masked: "Masked (EV etc.)", ignored: "Ignored",
    followed: "Followed devices", power_w: "power", temperature: "temperature", switches: "switches/climate",
    subtracted: "Subtracted power now", model: "Trained model", loaded: "loaded", none: "none",
    history_running: "Learning from history", day_of: "day {0} of {1}", cycles_so_far: "cycles so far", started: "started",
    history_last: "Last learning from history", cycles: "cycles", unknown_l: "unknown", known_l: "already known",
    metered: "Metered devices", device: "Device", now: "Now", status: "Status", subtracting: "subtracted", learning_n: "learning",
    mirror: "the meter itself", no_metered: "No metered devices found.", hints: "Hints", phase_short: "phase",
    no_meter: "Add appliance learning under Settings → Devices & services → Cozify first.", opt_advanced: "Advanced: the Learning tab",
    opt_luxury: "Luxury cards (needs button-card from the Marketplace)", opt_entry_id: "Meter",
    when: "When", suggestion: "Suggestion", q_title: "What was it?",
    u_title: "How it is used", u_runs: "Runs about {0} times a day", u_runs_rare: "Has run {0} times in two weeks",
    u_len: "for about {0} each time", u_every: "about every {0}", u_power: "draws about {0}", u_phase1: "on one phase",
    u_phaseN: "on {0} phases", u_instant: "starts at full power at once", u_ramps: "ramps up slowly",
    u_resistive: "pure heat (no motor)", u_motor: "has a motor or compressor", u_part_night: "mostly at night",
    u_part_morning: "mostly in the morning", u_part_day: "mostly in the daytime", u_part_evening: "mostly in the evening",
    u_last: "Latest starts", u_none: "Not enough runs yet to describe how it is used.", u_min: "min", u_h: "h",
    u_use: "Consumption", setup_hint: "Get started: three questions about your home",
    hh_title: "Your household", hh_sub: "A few answers help the learning. Leave out what does not apply.", hh_heating: "How the home is heated", hh_have: "What the home has", hh_model: "Brand and model (optional)", hh_save: "Save", hh_saved: "Saved. Reload the page to see it applied.", hh_error: "Could not save. Only an administrator can change settings.", heat_district: "District heating", heat_electric: "Direct electric heating", heat_heat_pump: "Heat pump", heat_other: "Other (wood, oil, gas)", kind_ev: "Electric car", kind_sauna: "Electric sauna", kind_air_heat_pump: "Air heat pump", kind_water_heater: "Electric water heater", kind_floor_heating: "Electric floor heating", kind_car_heater: "Car heater", kind_dishwasher: "Dishwasher", kind_washer: "Washing machine", kind_dryer: "Tumble dryer",
    d_tap: "Tap an appliance for its consumption and cost.", d_now: "Now", d_today: "Today", d_week: "7 days",
    d_month: "This month", d_measured: "Measured by the device itself", d_derived: "Seen in its own temperature",
    d_named: "Named by you", d_guess: "A guess: confirm it if it is right", flow_base: "Always on",
    period_title: "Last 7 days and this month", p_week: "7 days", p_month: "Month",
    p_none: "Collected from today on. Come back tomorrow.", per_total: "Total", fix_new: "New name", fix_make: "Make", optional: "optional", fix_model: "Model", fix_type: "Type", fix_type_custom: "Other type", fix_hint: "Make and model help Cozify recognise it. Example: Miele, WMH 121 WPS.", fix_rename: "Rename",
    fix_confirm: "It is right", fix_remove: "Remove", fix_wrong: "Wrong or unknown",
    fix_wrong_q: "Is the guess wrong, or do you not know what this is? These events are asked about again, and this guess is not made for this kind of consumption any more.",
    fix_remove_q: "Remove this appliance? Its events are asked about again.",
    misplaced: "The meter never reacts to {0} devices. Are they in the right rooms?",
    q_started: "something started that drew", q_for: "for",
    q_times: "This has happened {0} times lately. Name it once and all of them are named.", q_tap: "Tap what it was:",
    q_other: "Something else? Write its name", q_save: "Save name", q_later: "Ask me later", q_never: "Never ask about this",
    q_done: "All caught up. New events show up here when something unknown starts.", q_phase1: "one phase", q_phaseN: "{0} phases",
    set_features: "Features", set_on: "On", set_off: "Off", set_learn: "Use for learning", set_learn_d: "Learn the appliances from this meter.",
    set_show: "Show in dashboard", set_show_d: "Gives this meter its own tab in the Cozify Energy dashboard.", set_hidden: "Meters not in use", set_unnamed: "Unnamed meter",
    set_rooms: "Rooms", set_rooms_d: "Which devices are in which room", choose_rooms: "Choose rooms",
    q_else: "Something else…", hints_n: "Hints ({0})",
    settings: "Settings", set_more: "More",
    set_configure: "Change settings", set_configure_d: "House and rooms, household, learning, entity names",
    set_report: "Report a problem", set_report_d: "A finished mail to support",
    set_repairs: "Notices and repairs", set_repairs_d: "Things that need your attention",
    set_note: "The settings of appliance learning are in Change settings. Changing them reloads the integration for a moment.",
    disclaimer: "Cozify supports this integration on a best-effort basis. It is a contribution to the ecosystem by Cozify and open to the community for further development.",
    today_flow: "Where the electricity went today", flow_title: "Where it went", flow_week: "7 days", flow_month: "Month",
    flow_unknown: "Not identified", flow_known: "identified", flow_none: "No consumption measured yet today", flow_total: "Today",
    q_waiting: "{0} more waiting", q_today: "Today", q_yesterday: "Yesterday", q_min: "min", running_w: "Running", off_w: "Off",
    today_w: "today", 
    followed_more: "{0} more devices followed, not yet used",
    strategy_desc: "The appliances recognised from your electricity meter and where the electricity went. Switch on Advanced to see how the learning is doing.",
    meter_h: "House meter", no_hints: "No hints yet.",
  },
  sv: {
    appliances: "Apparater", power_now: "Effekt", price_now: "Elpris", running: "Igenkända apparater",
    none_named: "Inga apparater döpta ännu. Döp en händelse nedan så får den ett eget kort här.", name_events: "Döp händelser",
    pick: "Händelse att döpa", name: "Namn", category: "Kategori", do_name: "Döp", do_ignore: "Ignorera",
    unknown: "Okända händelser",
    unknown_help: "Välj en händelse, skriv vad det var och tryck Döp. Ge samma namn till samma apparat, även om effekten skiljer sig.",
    no_unknown: "Inga okända händelser just nu.", learning_off: "Appinlärningen är avstängd",
    learning_off_text: "Appinlärningen är inte igång för den här mätaren. Se **Inställningar → Enheter och tjänster → Cozify**.",
    integration: "Integration", learn_history: "Lär från historik",
    learn_confirm: "Gå igenom de senaste 7 dygnens historik efter apparater? Det tar några minuter och skickar inga notiser.",
    learning_running: "Lär sig…", days: "dygn", learning: "Inlärning", unknown_cycles: "Okända cykler",
    auto: "Igenkända automatiskt", labelled: "Döpta av dig", masked: "Maskade (elbil m.m.)", ignored: "Ignorerade",
    followed: "Följda enheter", power_w: "effekt", temperature: "temperatur", switches: "brytare/klimat",
    subtracted: "Avdragen effekt nu", model: "Tränad modell", loaded: "laddad", none: "ingen",
    history_running: "Historikinlärning pågår", day_of: "dygn {0} av {1}", cycles_so_far: "cykler hittills", started: "startade",
    history_last: "Senaste historikinlärning", cycles: "cykler", unknown_l: "okända", known_l: "redan kända",
    metered: "Mätande enheter", device: "Enhet", now: "Nu", status: "Status", subtracting: "dras av", learning_n: "lär sig",
    mirror: "mätaren själv", no_metered: "Inga effektmätta enheter hittade.", hints: "Ledtrådar", phase_short: "fas",
    no_meter: "Lägg först till appinlärningen under Inställningar → Enheter och tjänster → Cozify.",
    opt_advanced: "Avancerat: fliken Inlärning", opt_luxury: "Lyxkort (kräver button-card från Marketplace)",
    opt_entry_id: "Mätare", when: "När", suggestion: "Förslag",
    q_title: "Vad var det?", u_title: "Så används den", u_runs: "Går ungefär {0} gånger per dygn",
    u_runs_rare: "Har gått {0} gånger på två veckor", u_len: "i ungefär {0} åt gången", u_every: "ungefär var {0}",
    u_power: "drar ungefär {0}", u_phase1: "på en fas", u_phaseN: "på {0} faser", u_instant: "startar på full effekt direkt",
    u_ramps: "ökar långsamt", u_resistive: "ren värme (ingen motor)", u_motor: "har motor eller kompressor",
    u_part_night: "mest på natten", u_part_morning: "mest på morgonen", u_part_day: "mest på dagen",
    u_part_evening: "mest på kvällen", u_last: "Senaste starter",
    u_none: "För få körningar ännu för att beskriva hur den används.", u_min: "min", u_h: "h", u_use: "Förbrukning",
    setup_hint: "Kom igång: tre frågor om ditt hem",
    hh_title: "Ditt hushåll", hh_sub: "Några svar hjälper inlärningen. Hoppa över det som inte gäller.", hh_heating: "Hur hemmet värms upp", hh_have: "Vad hemmet har", hh_model: "Märke och modell (valfritt)", hh_save: "Spara", hh_saved: "Sparat. Ladda om sidan för att se det.", hh_error: "Det gick inte att spara. Bara en administratör kan ändra inställningar.", heat_district: "Fjärrvärme", heat_electric: "Direkt eluppvärmning", heat_heat_pump: "Värmepump", heat_other: "Annat (ved, olja, gas)", kind_ev: "Elbil", kind_sauna: "Elbastu", kind_air_heat_pump: "Luftvärmepump", kind_water_heater: "Elvattenberedare", kind_floor_heating: "Elgolvvärme", kind_car_heater: "Motorvärmare", kind_dishwasher: "Diskmaskin", kind_washer: "Tvättmaskin", kind_dryer: "Torktumlare", d_tap: "Tryck på en apparat för att se förbrukning och kostnad.", d_now: "Nu",
    d_today: "I dag", d_week: "7 dagar", d_month: "Den här månaden", d_measured: "Mäts av enheten själv",
    d_derived: "Syns i sin egen temperatur", d_named: "Namngiven av dig", d_guess: "En gissning: bekräfta om den stämmer",
    flow_base: "Alltid på", period_title: "Senaste 7 dagarna och den här månaden", p_week: "7 dagar", p_month: "Månad",
    p_none: "Samlas in från och med i dag. Titta igen i morgon.", per_total: "Totalt", fix_new: "Nytt namn", fix_make: "Märke", optional: "valfritt", fix_model: "Modell", fix_type: "Typ", fix_type_custom: "Annan typ", fix_hint: "Märke och modell hjälper Cozify att känna igen den. Exempel: Miele, WMH 121 WPS.",
    fix_rename: "Byt namn", fix_confirm: "Den stämmer", fix_remove: "Ta bort", fix_wrong: "Fel eller okänd",
    fix_wrong_q: "Är gissningen fel, eller vet du inte vad det här är? Händelserna frågas om igen, och den här gissningen görs inte längre för den här sortens förbrukning.",
    fix_remove_q: "Ta bort den här apparaten? Dess händelser frågas om igen.",
    misplaced: "Mätaren reagerar aldrig på {0} enheter. Ligger de i rätt rum?",
    q_started: "startade något som drog", q_for: "i",
    q_times: "Det här har hänt {0} gånger på sistone. Döp det en gång, så får alla namnet.", q_tap: "Tryck på vad det var:",
    q_other: "Något annat? Skriv namnet", q_save: "Spara namn", q_later: "Fråga senare", q_never: "Fråga aldrig om detta",
    q_done: "Allt är besvarat. Nya händelser visas här när något okänt startar.", q_phase1: "en fas", q_phaseN: "{0} faser",
    set_features: "Funktioner", set_on: "På", set_off: "Av", set_learn: "Använd för inlärning", set_learn_d: "Lär sig apparaterna från den här mätaren.",
    set_show: "Visa på dashboarden", set_show_d: "Ger mätaren en egen flik i dashboarden Cozify Energy.", set_hidden: "Mätare som inte används", set_unnamed: "Namnlös mätare",
    set_rooms: "Rum", set_rooms_d: "Vilka enheter som finns i vilket rum", choose_rooms: "Välj rum",
    q_else: "Något annat…", hints_n: "Ledtrådar ({0})",
    settings: "Inställningar", set_more: "Mer",
    set_configure: "Ändra inställningar", set_configure_d: "Hus och rum, hushåll, inlärning, entitetsnamn",
    set_report: "Rapportera ett fel", set_report_d: "Ett färdigt mejl till supporten",
    set_repairs: "Meddelanden och reparationer", set_repairs_d: "Sådant som behöver din uppmärksamhet",
    set_note: "Apparatinlärningens inställningar finns under Ändra inställningar. När du ändrar dem laddas integrationen om en kort stund.",
    disclaimer: "Cozify stöder den här integrationen i mån av möjlighet. Den är ett bidrag till ekosystemet från Cozify och är öppen för gemenskapen att utveckla vidare.",
    today_flow: "Vart elen gick i dag", flow_title: "Vart elen gick", flow_week: "7 dagar", flow_month: "Månad",
    flow_unknown: "Inte identifierat", flow_known: "identifierat", flow_none: "Ingen förbrukning uppmätt ännu i dag",
    flow_total: "I dag", q_waiting: "{0} till väntar", q_today: "Idag", q_yesterday: "Igår", q_min: "min", running_w: "Igång",
    off_w: "Av", today_w: "i dag", 
    followed_more: "{0} enheter till följs, används inte än",
    strategy_desc: "Apparaterna som känns igen i din elmätare och vart elen gick. Slå på Avancerat för att se hur inlärningen går.",
    meter_h: "Husets mätare", no_hints: "Inga ledtrådar ännu.",
  },
  fi: {
    appliances: "Laitteet", power_now: "Teho", price_now: "Hinta", running: "Tunnistetut laitteet",
    none_named: "Laitteita ei ole vielä nimetty. Nimeä tapahtuma alla, niin se saa oman korttinsa tähän.",
    name_events: "Nimeä tapahtumia", pick: "Nimettävä tapahtuma", name: "Nimi", category: "Luokka", do_name: "Nimeä",
    do_ignore: "Ohita", unknown: "Tuntemattomat tapahtumat",
    unknown_help: "Valitse tapahtuma, kirjoita mikä se oli ja paina Nimeä. Anna samalle laitteelle sama nimi, vaikka teho vaihtelisi.",
    no_unknown: "Ei tuntemattomia tapahtumia juuri nyt.", learning_off: "Laitteiden tunnistus on pois päältä",
    learning_off_text: "Laitteiden tunnistus ei ole käynnissä tällä mittarilla. Katso **Asetukset → Laitteet ja palvelut → Cozify**.",
    integration: "Integraatio", learn_history: "Opi historiasta",
    learn_confirm: "Käydäänkö viimeisen 7 vuorokauden historia läpi laitteiden varalta? Se kestää muutaman minuutin eikä lähetä ilmoituksia.",
    learning_running: "Oppii…", days: "vrk", learning: "Oppiminen", unknown_cycles: "Tuntemattomat jaksot",
    auto: "Tunnistettu automaattisesti", labelled: "Sinun nimeämäsi", masked: "Maskattu (sähköauto ym.)", ignored: "Ohitettu",
    followed: "Seuratut laitteet", power_w: "teho", temperature: "lämpötila", switches: "kytkimet/ilmasto",
    subtracted: "Vähennetty teho nyt", model: "Koulutettu malli", loaded: "ladattu", none: "ei",
    history_running: "Historiasta oppiminen käynnissä", day_of: "vrk {0}/{1}", cycles_so_far: "jaksoa tähän mennessä",
    started: "alkoi", history_last: "Viimeisin historiasta oppiminen", cycles: "jaksoa", unknown_l: "tuntematonta",
    known_l: "jo tunnettua", metered: "Mittaavat laitteet", device: "Laite", now: "Nyt", status: "Tila",
    subtracting: "vähennetään", learning_n: "oppii", mirror: "mittari itse", no_metered: "Tehoa mittaavia laitteita ei löytynyt.",
    hints: "Vihjeet", phase_short: "vaihe", no_meter: "Lisää ensin laitteiden tunnistus kohdassa Asetukset → Laitteet ja palvelut → Cozify.",
    opt_advanced: "Edistynyt: Oppiminen-välilehti", opt_luxury: "Ylelliset kortit (vaatii button-cardin Marketplacesta)",
    opt_entry_id: "Mittari", when: "Milloin", suggestion: "Ehdotus",
    q_title: "Mikä se oli?", u_title: "Näin sitä käytetään", u_runs: "Käy noin {0} kertaa vuorokaudessa",
    u_runs_rare: "On käynyt {0} kertaa kahdessa viikossa", u_len: "noin {0} kerrallaan", u_every: "noin {0} välein",
    u_power: "ottaa noin {0}", u_phase1: "yhdellä vaiheella", u_phaseN: "{0} vaiheella",
    u_instant: "käynnistyy heti täydellä teholla", u_ramps: "teho nousee hitaasti", u_resistive: "pelkkää lämpöä (ei moottoria)",
    u_motor: "siinä on moottori tai kompressori", u_part_night: "enimmäkseen yöllä", u_part_morning: "enimmäkseen aamulla",
    u_part_day: "enimmäkseen päivällä", u_part_evening: "enimmäkseen illalla", u_last: "Viimeisimmät käynnistykset",
    u_none: "Käyttökertoja on vielä liian vähän käytön kuvaamiseen.", u_min: "min", u_h: "h", u_use: "Kulutus",
    setup_hint: "Aloita: kolme kysymystä kodistasi",
    hh_title: "Kotitaloutesi", hh_sub: "Muutama vastaus auttaa oppimista. Jätä pois se, mikä ei koske sinua.", hh_heating: "Miten koti lämmitetään", hh_have: "Mitä kodissa on", hh_model: "Merkki ja malli (valinnainen)", hh_save: "Tallenna", hh_saved: "Tallennettu. Lataa sivu uudelleen nähdäksesi muutoksen.", hh_error: "Tallennus ei onnistunut. Vain ylläpitäjä voi muuttaa asetuksia.", heat_district: "Kaukolämpö", heat_electric: "Suora sähkölämmitys", heat_heat_pump: "Lämpöpumppu", heat_other: "Muu (puu, öljy, kaasu)", kind_ev: "Sähköauto", kind_sauna: "Sähkösauna", kind_air_heat_pump: "Ilmalämpöpumppu", kind_water_heater: "Sähkövaraaja", kind_floor_heating: "Sähkölattialämmitys", kind_car_heater: "Auton lämmitin", kind_dishwasher: "Astianpesukone", kind_washer: "Pyykinpesukone", kind_dryer: "Kuivausrumpu", d_tap: "Napauta laitetta nähdäksesi kulutuksen ja kustannuksen.",
    d_now: "Nyt", d_today: "Tänään", d_week: "7 päivää", d_month: "Tämä kuukausi", d_measured: "Laite mittaa itse",
    d_derived: "Näkyy omassa lämpötilassaan", d_named: "Sinun nimeämäsi", d_guess: "Arvaus: vahvista, jos se on oikein",
    flow_base: "Aina päällä", period_title: "Viimeiset 7 päivää ja tämä kuukausi", p_week: "7 päivää", p_month: "Kuukausi",
    p_none: "Kerätään tästä päivästä alkaen. Katso huomenna uudelleen.", per_total: "Yhteensä", fix_new: "Uusi nimi", fix_make: "Merkki", optional: "valinnainen", fix_model: "Malli", fix_type: "Tyyppi", fix_type_custom: "Muu tyyppi", fix_hint: "Merkki ja malli auttavat Cozifyta tunnistamaan sen. Esimerkki: Miele, WMH 121 WPS.",
    fix_rename: "Nimeä uudelleen", fix_confirm: "Se on oikein", fix_remove: "Poista", fix_wrong: "Väärä tai tuntematon",
    fix_wrong_q: "Onko arvaus väärä, tai etkö tiedä mikä tämä on? Tapahtumista kysytään uudelleen, eikä tätä arvausta enää tehdä tällaiselle kulutukselle.",
    fix_remove_q: "Poistetaanko tämä laite? Sen tapahtumista kysytään uudelleen.",
    misplaced: "Mittari ei koskaan reagoi {0} laitteeseen. Ovatko ne oikeissa huoneissa?",
    q_started: "käynnistyi jotain, joka otti", q_for: "",
    q_times: "Tämä on tapahtunut {0} kertaa viime aikoina. Nimeä kerran, niin kaikki saavat nimen.",
    q_tap: "Napauta, mikä se oli:", q_other: "Jokin muu? Kirjoita nimi", q_save: "Tallenna nimi", q_later: "Kysy myöhemmin",
    q_never: "Älä kysy tästä enää",
    q_done: "Kaikkeen on vastattu. Uudet tapahtumat näkyvät tässä, kun jotain tuntematonta käynnistyy.", q_phase1: "yksi vaihe",
    q_phaseN: "{0} vaihetta",
    set_features: "Toiminnot", set_on: "Päällä", set_off: "Pois", set_learn: "Käytä oppimiseen", set_learn_d: "Opettele laitteet tästä mittarista.",
    set_show: "Näytä kojelaudalla", set_show_d: "Antaa mittarille oman välilehden Cozify Energy -kojelaudalla.", set_hidden: "Käyttämättömät mittarit", set_unnamed: "Nimetön mittari",
    set_rooms: "Huoneet", set_rooms_d: "Mitkä laitteet ovat missäkin huoneessa", choose_rooms: "Valitse huoneet",
    q_else: "Jokin muu…", hints_n: "Vihjeet ({0})",
    settings: "Asetukset", set_more: "Lisää",
    set_configure: "Muuta asetuksia", set_configure_d: "Talo ja huoneet, kotitalous, oppiminen, entiteettien nimet",
    set_report: "Ilmoita viasta", set_report_d: "Valmis viesti tukeen",
    set_repairs: "Ilmoitukset ja korjaukset", set_repairs_d: "Asiat, jotka tarvitsevat huomiotasi",
    set_note: "Laitteiden oppimisen asetukset ovat kohdassa Muuta asetuksia. Kun muutat niitä, integraatio latautuu hetkeksi uudelleen.",
    disclaimer: "Cozify tukee tätä integraatiota mahdollisuuksien mukaan. Se on Cozifyn panos ekosysteemiin ja avoin yhteisön jatkokehitykselle.",
    today_flow: "Mihin sähkö meni tänään", flow_title: "Mihin sähkö meni", flow_week: "7 päivää", flow_month: "Kuukausi",
    flow_unknown: "Tunnistamaton", flow_known: "tunnistettu", flow_none: "Kulutusta ei ole vielä mitattu tänään",
    flow_total: "Tänään", q_waiting: "{0} odottaa vielä", q_today: "Tänään", q_yesterday: "Eilen", q_min: "min",
    running_w: "Päällä", off_w: "Pois", today_w: "tänään", 
    followed_more: "{0} muuta laitetta seurataan, ei vielä käytössä",
    strategy_desc: "Sähkömittarista tunnistetut laitteet ja mihin sähkö meni. Valitse Edistynyt nähdäksesi, miten oppiminen etenee.",
    meter_h: "Talon mittari", no_hints: "Ei vielä vihjeitä.",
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

// The short display name of an appliance for tiles, chart labels and tables: a long model text such as
// "Heat pump (Maker X-1 multi-split, Maker Y-2)" is cut at the first "(" or ","; a name that is still too long (or
// has no such mark) ends in an ellipsis. The full name stays in the detail card and in the tooltips.
function shortApplianceName(name, max = 24) {
  const s = String(name == null ? "" : name).trim();
  if (s.length <= max) return s;
  const at = s.search(/[(,]/);
  const cut = at > 0 ? s.slice(0, at).trim() : s;
  return cut.length > max ? cut.slice(0, max - 1).trimEnd() + "…" : cut;
}

// --- luxury building blocks (custom:button-card, styles inline) ----------------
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

function luxAppliance(entity, l) {
  const heat = "entity.attributes.category === 'heating' || entity.attributes.category === 'sauna'";
  const on = "entity && entity.state === 'on'";
  const rgb = `(${heat} ? '255,112,67' : '255,179,0')`;
  const words = JSON.stringify({ on: l === "sv" ? "Igång" : l === "fi" ? "Päällä" : "Running",
    off: l === "sv" ? "Av" : l === "fi" ? "Pois" : "Off", today: l === "sv" ? "i dag" : l === "fi" ? "tänään" : "today" });
  const comma = l === "en" ? "." : ",";
  return {
    type: "custom:button-card", entity, show_state: false, triggers_update: [entity],
    tap_action: { action: "more-info" },
    custom_fields: {
      st: `[[[ const w=${words}; if (!entity) return '–'; return entity.state === 'on' ? w.on : w.off; ]]]`,
      info: `[[[ const w=${words}; const a = entity ? entity.attributes : {}; const o = []; ` +
        `if (a.last_power_w) o.push((a.last_power_w / 1000).toFixed(1).replace('.', '${comma}') + ' kW'); ` +
        `if (a.last_end) o.push(new Date(a.last_end).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})); ` +
        `if (a.energy_today_kwh != null) o.push(Number(a.energy_today_kwh).toFixed(1).replace('.', '${comma}') + ' kWh ' + w.today); ` +
        `return o.join(' · '); ]]]`,
    },
    styles: {
      card: [{ padding: "12px 14px" }, { "border-radius": "18px" }, { height: "100%" }, { transition: "all 0.4s ease" },
        { background: `[[[ if (!(${on})) return 'var(--ha-card-background, var(--card-background-color))'; const c = ${rgb}; return 'linear-gradient(135deg, rgba(' + c + ',0.32) 0%, rgba(' + c + ',0.08) 100%)'; ]]]` },
        { border: `[[[ if (!(${on})) return '1px solid rgba(255,255,255,0.06)'; return '1px solid rgba(' + ${rgb} + ',0.75)'; ]]]` },
        { "box-shadow": `[[[ if (!(${on})) return 'none'; return '0 0 18px rgba(' + ${rgb} + ',0.40)'; ]]]` }],
      grid: [{ "grid-template-areas": "\"i n\" \"st st\" \"info info\"" }, { "grid-template-columns": "30px 1fr" },
        { "grid-template-rows": "auto 1fr auto" }, { "column-gap": "8px" }],
      icon: [{ width: "26px" },
        { color: `[[[ return (${on}) ? 'rgb(' + ${rgb} + ')' : 'var(--secondary-text-color)'; ]]]` },
        { filter: `[[[ return (${on}) ? 'drop-shadow(0 0 6px rgba(' + ${rgb} + ',0.9))' : 'none'; ]]]` }],
      name: [{ "justify-self": "start" }, { "font-size": "14px" }, { "font-weight": "600" }, { "white-space": "nowrap" },
        { overflow: "hidden" }, { "text-overflow": "ellipsis" }],
      custom_fields: {
        st: [{ "justify-self": "start" }, { "font-size": "26px" }, { "font-weight": "300" }, { "line-height": "1.2" }, { "margin-top": "4px" }],
        info: [{ "justify-self": "start" }, { "font-size": "12px" }, { "white-space": "normal" }, { "text-align": "left" },
          { color: "var(--secondary-text-color)" }],
      },
    },
  };
}

// --- shared with the Cozify Hub dashboard: compact tiles and glass panels ----------
const OFF_BG = "var(--ha-card-background, var(--card-background-color))";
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
  const loc = (n) => ((window.__cozifyEnergyDevNames || {})[n] || n);
  const short = ${shortApplianceName.toString()};
  const nm = (n) => '<span title="' + escH(loc(n)) + '">' + escH(short(loc(n))) + '</span>';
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
const full = (card) => ({ ...card, grid_options: { columns: "full", rows: "auto" } });
const comma_of = (l) => (l === "en" ? "." : ",");

const CURRENCY = { EUR: "€", SEK: "kr", NOK: "kr", DKK: "kr", USD: "$", GBP: "£" };

// Names of recognised appliances are shown in the dashboard's language, whatever Home Assistant's own is.
const LOC_KEY = "__cozifyEnergyDevNames";
const locName = (n) => ((typeof window !== "undefined" && window[LOC_KEY]) || {})[n] || n;
function setLocNames(meters, l) {
  const map = {};
  meters.forEach((m) => (m.seed_names || []).forEach((names) => {
    const mine = names[l] || names.en;
    Object.values(names).forEach((other) => { if (other !== mine) map[other] = mine; });
  }));
  window[LOC_KEY] = map;
}

function shortName(hass, id) {
  const st = hass.states[id];
  const n = String((st && st.attributes.friendly_name) || id);
  const ent = (hass.entities || {})[id];
  const dev = ent && (hass.devices || {})[ent.device_id];
  const dn = dev ? (dev.name_by_user || dev.name || "") : "";
  return shortApplianceName(locName(dn && n.startsWith(dn) ? n.slice(dn.length).trim() || n : n));
}

const FLOW_COLORS = ["#ffb300", "#4fc3f7", "#ff7043", "#66bb6a", "#ab47bc", "#26a69a", "#ec407a", "#9ccc65"];

// Today's consumption split into appliances and the rest: a sankey chart when that card is
// installed, glowing bars otherwise.
function todayFlow(m, e, l, hass, lux, sankey) {
  if (!e.nilm_today) return [];
  // The period is picked with three small buttons beside the heading (same row: the view gets no longer).
  const sel = lux ? e.nilm_period : null;
  const PER = [["today", T(l, "flow_total")], ["week", T(l, "flow_week")], ["month", T(l, "flow_month")]];
  const pill = ([key, text]) => ({
    type: "custom:button-card", name: text, show_icon: false, triggers_update: [sel],
    tap_action: { action: "perform-action", perform_action: "select.select_option", target: { entity_id: sel }, data: { option: key } },
    styles: {
      card: [{ padding: "5px 2px" }, { "border-radius": "12px" },
        { background: `[[[ return states['${sel}'] && states['${sel}'].state === '${key}' ? 'linear-gradient(135deg, rgba(255,213,79,0.38), rgba(255,213,79,0.10))' : 'rgba(255,255,255,0.04)'; ]]]` },
        { border: `[[[ return states['${sel}'] && states['${sel}'].state === '${key}' ? '1px solid rgba(255,213,79,0.8)' : '1px solid rgba(255,255,255,0.10)'; ]]]` },
        { "box-shadow": `[[[ return states['${sel}'] && states['${sel}'].state === '${key}' ? '0 0 12px rgba(255,213,79,0.45)' : 'none'; ]]]` }],
      name: [{ "font-size": "12px" }, { "font-weight": "600" }, { "white-space": "nowrap" },
        { color: `[[[ return states['${sel}'] && states['${sel}'].state === '${key}' ? '#ffd54f' : 'var(--secondary-text-color)'; ]]]` }],
    } });
  const head = sel
    ? [{ ...heading(T(l, "flow_title"), "mdi:chart-sankey"), grid_options: { columns: 6, rows: "auto" } },
      { type: "grid", columns: 3, square: false, cards: PER.map(pill), grid_options: { columns: 6, rows: "auto" } }]
    : [heading(T(l, "today_flow"), "mdi:chart-sankey")];
  const ATTR = { today: "energy_today_kwh", week: "energy_week_kwh", month: "energy_month_kwh" };
  const chart = (key, text) => full({
    type: "custom:sankey-chart", show_names: true, show_icons: false, height: 260, round: 1, wide: true,
    unit_prefix: "k", energy_date_selection: false, min_state: 0.01,
    sections: [
      { entities: [{ entity_id: e.nilm_today, name: text, color: "#ffd54f",
        ...(key === "today" ? {} : { attribute: `${key}_total_kwh`, unit_of_measurement: "kWh" }),
        children: [...m.appliances, ...(e.nilm_base ? [e.nilm_base] : []), "cozify_energy_unknown"] }] },
      { entities: [
        ...m.appliances.map((id, i) => ({ entity_id: id, attribute: ATTR[key], unit_of_measurement: "kWh",
          name: shortName(hass, id) + guessMark(hass, id), color: FLOW_COLORS[i % FLOW_COLORS.length] })),
        ...(e.nilm_base ? [{ entity_id: e.nilm_base, attribute: ATTR[key], unit_of_measurement: "kWh",
          name: T(l, "flow_base"), color: "#5c6bc0" }] : []),
        { entity_id: "cozify_energy_unknown", type: "remaining_parent_state", name: T(l, "flow_unknown"), color: "#78909c" }] },
    ] });
  if (sankey && m.appliances.length) {
    if (!sel) return [...head, chart("today", T(l, "flow_total"))];
    return [...head, ...PER.map(([key, text]) => ({ type: "conditional", grid_options: { columns: "full", rows: "auto" },
      conditions: [{ condition: "state", entity: sel, state: key }], card: chart(key, text) }))];
  }
  if (!lux) return [...head, full({ type: "entities", entities: [{ entity: e.nilm_today, name: T(l, "flow_total") }] })];
  const comma = l === "en" ? "." : ",";
  return [...head, luxPanel({ entity: e.nilm_today, update: [e.nilm_today, ...(sel ? [sel] : [])], rgbJs: "AMBER", htmlJs: `
    const per = ${sel ? `(states['${sel}'] || {}).state` : "'today'"};
    const P = per === 'week' || per === 'month' ? (entity.attributes[per] || {}) : null;
    const a = P ? { ...entity.attributes, base_kwh: P.base_kwh, base_w: null, known_kwh: (P.appliances || []).reduce((x, r) => x + r.kwh, 0),
      unknown_kwh: Math.max(0, (P.total_kwh || 0) - (P.base_kwh || 0) - (P.appliances || []).reduce((x, r) => x + r.kwh, 0)) } : entity.attributes;
    const rows = P ? (P.appliances || []) : (a.appliances || []), total = P ? (P.total_kwh || 0) : (Number(entity.state) || 0);
    if (!total) return muted('${T(l, "flow_none")}');
    const C = ${JSON.stringify(FLOW_COLORS)}, UNK = '#78909c';
    const n = (v, d) => Number(v).toFixed(d).replace('.', '${comma}');
    const cur = ${JSON.stringify(CURRENCY)}[a.currency] || a.currency || '';
    const parts = rows.map((r, i) => ({ name: nm(r.name), kwh: r.kwh, cost: r.cost, c: C[i % C.length] }));
    if (a.base_kwh >= 0.01) parts.push({ name: '${T(l, "flow_base")}' + (a.base_w ? ' (' + a.base_w + ' W)' : ''), kwh: a.base_kwh, c: '#5c6bc0' });
    if (a.unknown_kwh >= 0.01) parts.push({ name: '${T(l, "flow_unknown")}', kwh: a.unknown_kwh, c: UNK });
    const pct = (v) => Math.max(0, Math.min(100, v / total * 100));
    const bar = '<div style="display:flex;height:16px;border-radius:8px;overflow:hidden;margin:8px 0 10px;background:rgba(255,255,255,0.06)">' +
      parts.map((x) => '<div style="width:' + pct(x.kwh) + '%;background:' + x.c + ';box-shadow:0 0 8px ' + x.c + '"></div>').join('') + '</div>';
    const row = (x) => '<div style="padding:5px 0;border-bottom:1px solid rgba(255,255,255,0.06)">' +
      '<div style="display:flex;justify-content:space-between;gap:10px"><span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' +
      '<span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:' + x.c + ';box-shadow:0 0 6px ' + x.c + ';margin-right:8px"></span>' + x.name + '</span>' +
      '<b style="white-space:nowrap">' + n(x.kwh, 1) + ' kWh' + (x.cost >= 0.005 ? ' · ' + n(x.cost, 2) + ' ' + cur : '') + '</b></div>' +
      '<div style="height:4px;border-radius:2px;margin-top:4px;width:' + Math.max(2, pct(x.kwh)) + '%;background:' + x.c + ';opacity:0.85"></div></div>';
    return '<div style="display:flex;justify-content:space-between;align-items:baseline">' +
      '<span style="font-size:26px;font-weight:300">' + n(total, 1) + ' kWh</span>' +
      muted(Math.round(pct(a.known_kwh)) + ' % ${T(l, "flow_known")}') + '</div>' + bar + parts.map(row).join('');` })];
}

const guessMark = (hass, id) => (((hass.states[id] || {}).attributes || {}).source === "recognised" ? " ?" : "");

// The last 7 days and this month per appliance, as one compact table.
function periodPanel(e, l) {
  if (!e.nilm_today) return [];
  const comma = l === "en" ? "." : ",";
  return [heading(T(l, "period_title"), "mdi:calendar-range"), luxPanel({ entity: e.nilm_today, update: [e.nilm_today], rgbJs: "BLUE", htmlJs: `
    const a = entity.attributes, w = a.week, mo = a.month;
    if (!w || !mo || !(mo.total_kwh > 0)) return muted('${T(l, "p_none")}');
    const safe = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const n = (v) => (v == null ? '–' : Number(v).toFixed(1).replace('.', '${comma}'));
    const cur = ${JSON.stringify(CURRENCY)}[a.currency] || a.currency || '';
    const names = [...new Set([...mo.appliances, ...w.appliances].map((r) => r.name))];
    const get = (p, name) => (p.appliances.find((r) => r.name === name) || {});
    const row = (name, wk, m, cost, bold) => '<tr style="' + (bold ? 'font-weight:600;' : '') + '"><td style="padding:4px 6px 4px 0;overflow-wrap:anywhere">' + name +
      '</td><td style="text-align:right;white-space:nowrap;padding:4px 6px">' + wk + '</td><td style="text-align:right;white-space:nowrap;padding:4px 0 4px 6px">' + m +
      (cost ? '<br>' + muted(cost) : '') + '</td></tr>';
    const money = (c, approx) => (approx ? '~' : '') + Number(c).toFixed(2).replace('.', '${comma}') + ' ' + cur;
    // The cost column is on every row that has energy for the month, or on none: an appliance whose cost is not
    // known for every day (days read from history have no price) takes the column away; the other rows
    // (always on, not identified, total) are priced at the average of the appliances, marked with ~.
    const month = names.map((x) => get(mo, x)).filter((r) => r.kwh > 0);
    const priced = month.length > 0 && month.every((r) => r.cost >= 0.005);
    const avg = priced ? month.reduce((x, r) => x + r.cost, 0) / month.reduce((x, r) => x + r.kwh, 0) : 0;
    const est = (kwh) => (priced && kwh >= 0.05 ? money(kwh * avg, true) : '');
    const rest = (p) => (p.unknown_kwh != null ? p.unknown_kwh : Math.max(0, p.total_kwh - p.base_kwh - p.appliances.reduce((x, r) => x + r.kwh, 0)));
    return '<table style="width:100%;border-collapse:collapse;font-size:14px"><tr style="color:var(--secondary-text-color);font-size:12px"><td></td>' +
      '<td style="text-align:right;padding:0 6px">${T(l, "p_week")} kWh</td><td style="text-align:right">${T(l, "p_month")} kWh</td></tr>' +
      names.map((x) => row(nm(x), n(get(w, x).kwh), n(get(mo, x).kwh), priced && get(mo, x).kwh > 0 ? money(get(mo, x).cost) : '')).join('') +
      row('${T(l, "flow_base")}', n(w.base_kwh), n(mo.base_kwh), est(mo.base_kwh)) + row('${T(l, "flow_unknown")}', n(rest(w)), n(rest(mo)), est(rest(mo))) +
      row('${T(l, "per_total")}', n(w.total_kwh), n(mo.total_kwh), est(mo.total_kwh), true) + '</table>';` })];
}

// The appliance tapped: consumption and cost now, today, 7 days and this month, and its corrections.
function detailSection(e, l) {
  if (!e.nilm_edit) return [];
  const comma = l === "en" ? "." : ",";
  const press = (id, confirmation) => ({ action: "perform-action", perform_action: "button.press", target: { entity_id: id },
    ...(confirmation ? { confirmation: { text: confirmation } } : {}) });
  const picked = { condition: "state", entity: e.nilm_edit, state_not: "–" };
  const cards = [{ type: "conditional", conditions: [{ condition: "state", entity: e.nilm_edit, state: "–" }],
    card: { type: "markdown", content: T(l, "d_tap") } },
  { type: "conditional", conditions: [picked], card: luxPanel({ entity: e.nilm_edit, update: [e.nilm_edit], rgbJs: "BLUE", htmlJs: `
    const a = entity.attributes, cur = ${JSON.stringify(CURRENCY)}[a.currency] || a.currency || '';
    const n = (v, d) => Number(v).toFixed(d).replace('.', '${comma}');
    const safe = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const use = (k, c) => (k == null ? '–' : n(k, k < 10 ? 2 : 1) + ' kWh') + (c >= 0.005 ? ' · ' + n(c, 2) + ' ' + cur : '');
    const src = a.source === 'measured' ? '${T(l, "d_measured")}' : a.source === 'derived' ? '${T(l, "d_derived")}' : a.source === 'named' ? '${T(l, "d_named")}' : '${T(l, "d_guess")}';
    const hm = (t) => { if (!t) return ''; const d = new Date(t * 1000), p = (x) => String(x).padStart(2, '0'); return p(d.getHours()) + ':' + p(d.getMinutes()); };
    const now = a.running ? (a.power_w >= 100 ? n(a.power_w / 1000, 1) + ' kW' : '${T(l, "running_w")}') : '${T(l, "off_w")}';
    let out = '<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px"><b style="font-size:18px;overflow-wrap:anywhere">' +
      safe(loc(entity.state)) + (a.source === 'recognised' ? ' ?' : '') + '</b>' + muted(src) + '</div>';
    out += line(a.running ? AMBER : GREY, '${T(l, "d_now")}', now);
    // how it is used: what a person recognises the appliance by
    const u = a.pattern, span = (m) => (m >= 90 ? n(m / 60, 1) + ' ${T(l, "u_h")}' : Math.round(m) + ' ${T(l, "u_min")}');
    const day = (t) => { const d = new Date(t * 1000); return d.getDate() + '.' + (d.getMonth() + 1) + '. ' + hm(t); };
    out += '<div style="padding:8px 0 2px;font-weight:600">${T(l, "u_title")}</div>';
    if (!u) out += muted('${T(l, "u_none")}');
    else {
      const bits = [];
      let first = (u.per_day >= 1 ? '${T(l, "u_runs")}'.replace('{0}', n(u.per_day, u.per_day < 10 ? 1 : 0)) : '${T(l, "u_runs_rare")}'.replace('{0}', u.runs));
      if (u.every_min) first += ', ' + '${T(l, "u_every")}'.replace('{0}', span(u.every_min));
      if (u.minutes) first += ', ' + '${T(l, "u_len")}'.replace('{0}', span(u.minutes));
      bits.push(first + '.');
      const shape = [];
      if (u.power_w) shape.push('${T(l, "u_power")}'.replace('{0}', u.power_w >= 1000 ? n(u.power_w / 1000, 1) + ' kW' : u.power_w + ' W'));
      if (u.phases) shape.push(u.phases === 1 ? '${T(l, "u_phase1")}' : '${T(l, "u_phaseN")}'.replace('{0}', u.phases));
      if (u.instant != null) shape.push(u.instant ? '${T(l, "u_instant")}' : '${T(l, "u_ramps")}');
      if (u.resistive != null) shape.push(u.resistive ? '${T(l, "u_resistive")}' : '${T(l, "u_motor")}');
      if (shape.length) bits.push(shape.join(', ').replace(/^./, (c) => c.toUpperCase()) + '.');
      if (u.part) bits.push('${T(l, "u_part_night")}|${T(l, "u_part_morning")}|${T(l, "u_part_day")}|${T(l, "u_part_evening")}'.split('|')[['night', 'morning', 'day', 'evening'].indexOf(u.part)].replace(/^./, (c) => c.toUpperCase()) + '.');
      out += '<div style="line-height:1.5">' + bits.join(' ') + '</div>';
      if ((u.last || []).length) out += '<div style="padding-top:4px">' + muted('${T(l, "u_last")}: ' + u.last.map(day).join(' · ')) + '</div>';
    }
    out += '<div style="padding-top:8px">' + muted('${T(l, "u_use")}: ${T(l, "d_today")} ' + use(a.today_kwh, a.today_cost) +
      ' · ${T(l, "d_week")} ' + use(a.week_kwh, a.week_cost) + ' · ${T(l, "d_month")} ' + use(a.month_kwh, a.month_cost)) + '</div>';
    return out;` }) }];
  if (e.nilm_rename) {
    const src = `(states['${e.nilm_edit}'] ? states['${e.nilm_edit}'].attributes.source : null)`;
    const only = (card, when) => { card.triggers_update = [e.nilm_edit];
      card.styles.card.push({ display: `[[[ return ${when} ? 'block' : 'none'; ]]]` }); return card; };
    const mine = `(${src} === 'named' || ${src} === 'recognised')`;       // not measured by a device
    cards.push({ type: "conditional", conditions: [picked], card: { type: "vertical-stack", cards: [
      only(luxButton({ name: T(l, "fix_confirm"), icon: "mdi:check-decagram", rgb: "102,187,106", tap_action: press(e.nilm_confirm) }), `${src} === 'recognised'`),
      ...(e.nilm_edit_name ? [{ type: "conditional", conditions: [{ condition: "state", entity: e.nilm_edit_name, state_not: "unavailable" }],
        card: { type: "entities", show_header_toggle: false, entities: [{ entity: e.nilm_edit_name, name: T(l, "fix_new") }] } }] : []),
      // make and model can be added to every appliance, also one that cannot be renamed (seen in its own temperature)
      ...(e.nilm_edit_make ? [{ type: "conditional", conditions: [{ condition: "state", entity: e.nilm_edit_make, state_not: "unavailable" }],
        card: { type: "entities", show_header_toggle: false, entities: [{ entity: e.nilm_edit_make, name: T(l, "fix_make") },
          ...(e.nilm_edit_model ? [{ entity: e.nilm_edit_model, name: T(l, "fix_model") }] : [])] } }] : []),
      ...(e.nilm_edit_type ? [{ type: "conditional", conditions: [{ condition: "state", entity: e.nilm_edit_type, state_not: "unavailable" }],
        card: { type: "entities", show_header_toggle: false, entities: [{ entity: e.nilm_edit_type, name: T(l, "fix_type") }] } }] : []),
      ...(e.nilm_edit_type && e.nilm_edit_type_custom ? [{ type: "conditional", conditions: [{ condition: "state", entity: e.nilm_edit_type, state: "other" }],
        card: { type: "entities", show_header_toggle: false, entities: [{ entity: e.nilm_edit_type_custom, name: T(l, "fix_type_custom") }] } }] : []),
      ...(e.nilm_edit_make ? [full({ type: "markdown", text_only: true, content: `<font color="gray">${T(l, "fix_hint")}</font>` })] : []),
      { type: "grid", columns: 2, square: false, cards: [
        only(luxButton({ name: T(l, "fix_rename"), icon: "mdi:rename", rgb: "77,182,172", tap_action: press(e.nilm_rename) }), `(${mine} || ${src} === 'measured' || ${src} === 'derived')`),
        only(luxButton({ name: T(l, "fix_remove"), icon: "mdi:delete-outline", rgb: "239,83,80", tap_action: press(e.nilm_forget, T(l, "fix_remove_q")) }), `${src} === 'named'`),
        only(luxButton({ name: T(l, "fix_wrong"), icon: "mdi:close-octagon-outline", rgb: "239,83,80", tap_action: press(e.nilm_forget, T(l, "fix_wrong_q")) }), `${src} === 'recognised'`)] }] } });
  }
  return cards;
}

function luxAppliancesView(m, e, l, hass, sankey) {
  const sections = [];
  const comma = l === "en" ? "." : ",";
  const named = m.appliances.length
    ? m.appliances.map((id) => {
      const own = ((hass.states[id] || {}).attributes || {}).appliance;
      const tile = luxTile({
        entity: id, name: shortName(hass, id),
        rgbJs: "(['heating', 'sauna'].includes(entity.attributes.category) ? '255,112,67' : '255,179,0')",
        onJs: "entity.state === 'on'",
        tap: own && e.nilm_edit ? { action: "perform-action", perform_action: "select.select_option",
          target: { entity_id: e.nilm_edit }, data: { option: own } } : undefined,
        update: [id, ...(e.nilm_edit ? [e.nilm_edit] : [])],
        // first line: what it does now or used today; second line, smaller: the cost
        stJs: `(() => { const a = entity.attributes; const kwh = Number(a.energy_today_kwh) || 0; const c = Number(a.cost_today);
          const small = (t) => '<br><span style="font-size:12px;font-weight:400;color:var(--secondary-text-color)">' + t + '</span>';
          const cost = c >= 0.005 ? c.toFixed(2).replace('.', '${comma}') + ' ' + (${JSON.stringify(CURRENCY)}[a.currency] || a.currency || '') : '';
          const used = kwh > 0.05 ? kwh.toFixed(1).replace('.', '${comma}') + ' kWh' : '';
          if (entity.state === 'on') return (a.power_w >= 100 ? (a.power_w / 1000).toFixed(1).replace('.', '${comma}') + ' kW' : '${T(l, "running_w")}') +
            small([used, cost].filter(Boolean).join(' · ') || '${T(l, "today_w")}');
          return used ? used + small(cost || '${T(l, "today_w")}') : '${T(l, "off_w")}'; })()` });
      tile.name = `[[[ return ${ESC_JS}(${JSON.stringify(shortName(hass, id))}) + (entity && entity.attributes.source === 'recognised' ? ' ?' : ''); ]]]`;
      if (e.nilm_edit && own) tile.styles.card.push({ outline: `[[[ return states['${e.nilm_edit}'] && states['${e.nilm_edit}'].state === ${JSON.stringify(own)} ? '2px solid rgba(100,181,246,0.9)' : 'none'; ]]]` });
      return tile;
    })
    : [{ type: "markdown", content: T(l, "none_named") }];
  sections.push({ type: "grid", cards: [heading(T(l, "running"), "mdi:home-lightning-bolt"), ...named, ...detailSection(e, l)] });
  const flow = todayFlow(m, e, l, hass, true, sankey);
  if (flow.length) sections.push({ type: "grid", cards: flow });

  const naming = [];
  if (e.nilm_pick && e.nilm_unknown) {
    const s = e.nilm_status, pick = e.nilm_pick;
    naming.push(heading(T(l, "q_title"), "mdi:help-circle-outline"));
    naming.push(luxPanel({ entity: pick, update: [e.nilm_unknown, pick, s].filter(Boolean),
      rgbJs: `(entity.attributes.cycle_id != null ? AMBER : GREEN)`, htmlJs: `
      const x = entity.attributes;
      const small = ${s ? `at('${s}', 'unknown_small') || 0` : "0"};
      if (x.cycle_id == null) return '<b>✓ ${T(l, "q_done")}</b>';
      const d = new Date(x.start * 1000), now = new Date(), p = (n) => String(n).padStart(2, '0');
      const midnight = (t) => new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime();
      const age = Math.round((midnight(now) - midnight(d)) / 86400000);
      const day = age === 0 ? '${T(l, "q_today")}' : age === 1 ? '${T(l, "q_yesterday")}' : d.getDate() + '.' + (d.getMonth() + 1) + '.';
      const kw = (x.power_w / 1000).toFixed(1).replace('.', '${comma}');
      const mins = Math.max(1, Math.round(((x.end || x.start) - x.start) / 60));
      const ph = x.phases === 1 ? '${T(l, "q_phase1")}' : '${T(l, "q_phaseN")}'.replace('{0}', x.phases);
      return '<div style="font-size:16px;line-height:1.45">' + day + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) +
        ' ${T(l, "q_started")} <b style="font-size:20px">' + kw + ' kW</b> ${T(l, "q_for")} <b>' + mins + ' ${T(l, "q_min")}</b> ' + muted('(' + ph + ')') + '</div>' +
        (x.similar > 1 ? '<div style="padding-top:6px">' + muted('${T(l, "q_times")}'.replace('{0}', x.similar)) + '</div>' : '') +
        ((x.choices || []).length ? '<div style="padding-top:10px;font-weight:600">${T(l, "q_tap")}</div>' : '') +
        (x.waiting ? '<div style="padding-top:4px">' + muted('${T(l, "q_waiting")}'.replace('{0}', x.waiting)) + '</div>' : '');` }));
    const press = (id) => ({ action: "perform-action", perform_action: "button.press", target: { entity_id: id } });
    const ask = { condition: "state", entity: pick, state_not: "–" };
    const choice = (i) => {
      const id = e["nilm_choice_" + (i + 1)];
      const has = `(states['${pick}'] && (states['${pick}'].attributes.choices || [])[${i}])`;
      const card = luxButton({ nameJs: `${ESC_JS}(((n) => (window.__cozifyEnergyDevNames || {})[n] || n)(${has} || ''))`, icon: "mdi:tag-check", rgb: "77,182,172", tap_action: press(id) });
      card.triggers_update = [pick];
      card.styles.card.push({ display: `[[[ return ${has} ? 'block' : 'none'; ]]]` });
      card.styles.name.push({ "white-space": "normal" }, { "text-align": "left" });
      return card;
    };
    const choices = [0, 1, 2].filter((i) => e["nilm_choice_" + (i + 1)]).map(choice);
    if (choices.length) naming.push({ type: "conditional", conditions: [ask],
      card: { type: "grid", columns: 1, square: false, cards: choices } });
    // Something else: one button; it opens the name field of the question (more-info of the text), the other
    // fields (make, model, type) are on the appliance's card once it is named. Save appears when a name is typed.
    const other = luxButton({ entity: e.nilm_name, icon: "mdi:pencil-plus-outline", rgb: "77,182,172", tap_action: { action: "more-info" },
      nameJs: `(entity && entity.state && entity.state !== 'unknown' && entity.state !== 'unavailable') ? entity.state : '${T(l, "q_else")}'` });
    other.name = `[[[ return ${ESC_JS}((entity && entity.state && entity.state !== 'unknown' && entity.state !== 'unavailable') ? entity.state : '${T(l, "q_else")}'); ]]]`;
    naming.push({ type: "conditional", conditions: [ask], card: other });
    naming.push({ type: "conditional", conditions: [ask, { condition: "state", entity: e.nilm_name, state_not: "" }],
      card: luxButton({ name: T(l, "q_save"), icon: "mdi:content-save", rgb: "77,182,172", tap_action: press(e.nilm_label) }) });
    naming.push({ type: "conditional", conditions: [ask], card: { type: "grid", columns: 2, square: false, cards: [
      ...(e.nilm_skip ? [luxButton({ name: T(l, "q_later"), icon: "mdi:clock-outline", rgb: "255,179,0", tap_action: press(e.nilm_skip) })] : []),
      luxButton({ name: T(l, "q_never"), icon: "mdi:eye-off", rgb: "144,164,174", tap_action: press(e.nilm_ignore) })] } });
  }
  if (naming.length) sections.push({ type: "grid", cards: naming });
  const period = periodPanel(e, l);
  if (period.length) sections.push({ type: "grid", cards: period });
  return { title: T(l, "appliances"), path: "appliances", type: "sections", max_columns: 2, sections };
}

function appliancesView(m, e, l, lux, hass, sankey) {
  if (lux && m.learning) return luxAppliancesView(m, e, l, hass, sankey);
  const sections = [];
  if (!m.learning) {
    sections.push({ type: "grid", cards: [heading(T(l, "learning_off"), "mdi:brain"),
      { type: "markdown", content: T(l, "learning_off_text") }] });
  } else {
    const named = m.appliances.length
      ? grid2(m.appliances.map((id) => lux ? { ...luxAppliance(id, l), name: shortName(hass, id) } : {
        type: "tile", entity: id, name: shortName(hass, id), vertical: true, state_content: ["state", "energy_today_kwh"] }))
      : { type: "markdown", content: T(l, "none_named") };
    sections.push({ type: "grid", cards: [heading(T(l, "running"), "mdi:home-lightning-bolt"), named] });

    const dc = l === "en" ? "." : ",";
    const list = e.nilm_unknown ? {
      type: "markdown",
      content: `{% set ev = state_attr('${e.nilm_unknown}', 'events') or [] %}{% if not ev %}${T(l, "no_unknown")}{% else %}` +
        `| # | ${T(l, "when")} | kW | ${T(l, "phase_short")} | ${T(l, "suggestion")} |\n|---:|---|---:|:---:|---|\n` +
        `{% for x in ev %}| {{ x.id }} | {{ (x.start | as_datetime | as_local).strftime('%-d.%-m %H:%M') }} | ` +
        `{{ ('%.1f' | format(x.power_w / 1000)) | replace('.', '${dc}') }} | {{ x.phases }} | {{ x.suggestion or '' }} |\n{% endfor %}{% endif %}`,
    } : null;
    const naming = [];
    if (e.nilm_pick) {
      naming.push(heading(T(l, "name_events"), "mdi:tag-text"));
      naming.push({ type: "markdown", content: T(l, "unknown_help") });
      naming.push({ type: "entities", show_header_toggle: false, entities: [
        { entity: e.nilm_pick, name: T(l, "pick") },
        { entity: e.nilm_name, name: T(l, "name") },
        { entity: e.nilm_category, name: T(l, "category") },
        ...(e.nilm_type ? [{ entity: e.nilm_type, name: T(l, "fix_type") + " (" + T(l, "optional") + ")" }] : []),
        ...(e.nilm_type_custom ? [{ entity: e.nilm_type_custom, name: T(l, "fix_type_custom") }] : []),
        ...(e.nilm_make ? [{ entity: e.nilm_make, name: T(l, "fix_make") + " (" + T(l, "optional") + ")" }] : []),
        ...(e.nilm_model ? [{ entity: e.nilm_model, name: T(l, "fix_model") + " (" + T(l, "optional") + ")" }] : [])] });
      const press = (id) => ({ action: "perform-action", perform_action: "button.press", target: { entity_id: id } });
      naming.push(grid2(lux ? [
        luxButton({ name: T(l, "do_name"), icon: "mdi:tag-check", rgb: "77,182,172", tap_action: press(e.nilm_label) }),
        luxButton({ name: T(l, "do_ignore"), icon: "mdi:eye-off", rgb: "144,164,174", tap_action: press(e.nilm_ignore) }),
      ] : [
        { type: "tile", entity: e.nilm_label, name: T(l, "do_name"), icon: "mdi:tag-check", color: "teal", tap_action: press(e.nilm_label), hide_state: true },
        { type: "tile", entity: e.nilm_ignore, name: T(l, "do_ignore"), icon: "mdi:eye-off", color: "grey", tap_action: press(e.nilm_ignore), hide_state: true },
      ]));
    }
    if (list) naming.push(heading(T(l, "unknown"), "mdi:help-circle-outline"), list);
    sections.push({ type: "grid", cards: naming });
  }
  return { title: T(l, "appliances"), path: "appliances", type: "sections", max_columns: 2, sections };
}

async function defined(tag, ms) {
  if (customElements.get(tag)) return true;
  return Promise.race([customElements.whenDefined(tag).then(() => true),
    new Promise((res) => setTimeout(() => res(false), ms))]);
}

// --- Learning: how the appliance learning is doing (advanced) ------------------
// The house meter's own power sensors: the total, or the phases when the meter shows no total.
function meterPower(m) {
  const meter = m.meter || {};
  return meter.total ? [meter.total] : (meter.power || []).filter(Boolean);
}

// Power now (and the price) of the house meter, with the last 24 hours, in built-in cards.
function meterCards(m, l) {
  const power = meterPower(m);
  const price = (m.meter || {}).price;
  if (!power.length && !price) return [];
  const phases = !(m.meter || {}).total && power.length === 3;
  const rows = [...power.map((id, i) => ({ entity: id, ...(phases ? { name: `L${i + 1}` } : { name: T(l, "power_now") }) })),
    ...(price ? [{ entity: price, name: T(l, "price_now") }] : [])];
  return [heading(T(l, "meter_h"), "mdi:meter-electric-outline"),
    { type: "entities", show_header_toggle: false, entities: rows },
    ...(power.length ? [{ type: "history-graph", hours_to_show: 24, entities: rows.slice(0, power.length) }] : [])];
}

function learnAction(m, l) {
  return { action: "perform-action", perform_action: `${DOMAIN}.learn_from_history`, data: { days: 7, entry_id: m.entry_id },
    confirmation: { text: T(l, "learn_confirm") } };
}
const integrationPage = { action: "navigate", navigation_path: `/config/integrations/integration/${DOMAIN}` };

// A link button of the Settings view (and of the Learning view): the same label and look wherever it is.
function linkButton(l, lux, key, icon, rgb, path) {
  const tap_action = { action: "navigate", navigation_path: path };
  return lux ? luxButton({ name: T(l, key), desc: T(l, key + "_d"), icon, rgb, tap_action })
    : { type: "button", name: T(l, key), icon, tap_action };
}
const reportButton = (l, lux) => linkButton(l, lux, "set_report", "mdi:email-fast-outline", "129,199,132", integrationPage.navigation_path);

function learningButtons(m, e, l, lux) {
  const s = e.nilm_status;
  const buttons = [];
  if (m.learning) buttons.push(lux ? luxButton({
    name: T(l, "learn_history"), icon: "mdi:history", rgb: "255,179,0", entity: s, tap_action: learnAction(m, l),
    nameJs: s ? `(entity && entity.attributes.history_running) ? '${T(l, "learning_running")} ' + entity.attributes.history_running.days_done + '/' + entity.attributes.history_running.days + ' ${T(l, "days")}' : '${T(l, "learn_history")}'` : null,
    busyJs: s ? "entity && entity.attributes.history_running" : null })
    : { type: "button", name: T(l, "learn_history"), icon: "mdi:history", tap_action: learnAction(m, l), show_state: false });
  buttons.push(lux ? luxButton({ name: T(l, "integration"), icon: "mdi:puzzle", rgb: "100,181,246", tap_action: integrationPage })
    : { type: "button", name: T(l, "integration"), icon: "mdi:puzzle", tap_action: integrationPage, show_state: false });
  return buttons;
}

// The left column of both variants: buttons, the learning-off note, the report button and the meter.
function learningLeft(m, e, l, lux) {
  const left = [heading(T(l, "integration"), "mdi:puzzle"), grid2(learningButtons(m, e, l, lux))];
  if (!m.learning) left.push(heading(T(l, "learning_off"), "mdi:brain"),
    { type: "markdown", content: T(l, "learning_off_text") });
  // Something wrong? The same button as in Settings.
  if (m.report) left.push(reportButton(l, lux));
  left.push(...meterCards(m, l));
  return left;
}

const DISCLAIMER = (l) => full({ type: "markdown", text_only: true, content: `<font color="gray">${T(l, "disclaimer")}</font>` });

function luxLearningView(m, e, l) {
  const left = learningLeft(m, e, l, true);
  const right = [];
  const s = e.nilm_status;
  if (m.learning && s) {
    right.push(heading(T(l, "learning"), "mdi:brain"));
    right.push(luxPanel({ entity: s, update: [s], rgbJs: `(at('${s}', 'history_running') ? AMBER : (at('${s}', 'unreliable') || []).length ? AMBER : BLUE)`, htmlJs: `
      const c = at('${s}', 'cycles') || {}, f = at('${s}', 'followed') || {}, h = at('${s}', 'last_history'), r = at('${s}', 'history_running');
      let out = line(c.new ? AMBER : GREEN, '${T(l, "unknown_cycles")}', c.new || 0);
      out += line(GREEN, '${T(l, "auto")}', c.auto || 0);
      out += line(GREEN, '${T(l, "labelled")}', c.labelled || 0);
      if (c.masked) out += line(GREY, '${T(l, "masked")}', c.masked);
      if (c.ignored) out += line(GREY, '${T(l, "ignored")}', c.ignored);
      out += line(GREY, '${T(l, "followed")}', escH(st('${s}')) + '<br>' + muted((f.power || 0) + ' ${T(l, "power_w")} · ' + (f.temperature || 0) + ' ${T(l, "temperature")} · ' + ((f.switch || 0) + (f.climate || 0)) + ' ${T(l, "switches")}'));
      const sub = at('${s}', 'subtracted_w') || 0; if (sub) out += line(BLUE, '${T(l, "subtracted")}', sub + ' W');
      out += line(GREY, '${T(l, "model")}', at('${s}', 'model_loaded') ? '${T(l, "loaded")}' : '${T(l, "none")}');
      const lost = (at('${s}', 'unreliable') || []).length;
      if (lost) out += line(AMBER, '${T(l, "misplaced")}'.replace('{0}', lost), '');   // the Choose rooms button is under the panel
      if (r) out += line(AMBER, '<b>${T(l, "history_running")}</b>', '${T(l, "day_of")}'.replace('{0}', r.days_done).replace('{1}', r.days) + '<br>' + muted(r.cycles_found + ' ${T(l, "cycles_so_far")}'));
      else if (h) out += line(GREY, '${T(l, "history_last")}', when(h.ran_at) + '<br>' + muted(h.cycles_found + ' ${T(l, "cycles")} · ' + h.unknown + ' ${T(l, "unknown_l")} · ' + (h.already_known || 0) + ' ${T(l, "known_l")}'));
      return out;` }));
    if (e.nilm_status) {
      const rooms = luxButton({ name: T(l, "choose_rooms"), icon: "mdi:floor-plan", rgb: "255,179,0", tap_action: integrationPage });
      rooms.triggers_update = [s];
      rooms.entity = s;
      rooms.styles.card.push({ display: `[[[ return ((entity && entity.attributes.unreliable) || []).length ? 'block' : 'none'; ]]]` });
      right.push(rooms);
    }
    right.push(heading(T(l, "metered"), "mdi:power-plug-outline"));
    right.push(luxPanel({ entity: s, update: [s], rgbJs: "BLUE", htmlJs: `
      const M = at('${s}', 'metered') || [];
      const all = M.filter((d) => !d.mirror && (d.subtracted || d.observations > 0));
      const used = [];
      for (const d of all) { const o = used.find((x) => x.name === d.name);
        if (!o) used.push({ ...d }); else { o.watts = Math.max(o.watts, d.watts); o.observations = Math.max(o.observations, d.observations);
          if (d.subtracted && !o.subtracted) { o.subtracted = true; o.shares = d.shares; } } }
      let out = '';
      for (const d of used) {
        const sh = d.shares ? muted(' · L1/L2/L3 ' + d.shares.join('/') + ' %') : '';
        out += line(d.subtracted ? GREEN : AMBER, nm(d.name) + '<br>' + (d.subtracted ? muted('${T(l, "subtracting")}') + sh : muted('${T(l, "learning_n")} ' + Math.min(d.observations, 6) + '/6')), d.watts + ' W');
      }
      if (!used.length) out += muted('${T(l, "no_metered")}');
      const rest = M.length - all.length;
      if (rest > 0) out += '<div style="padding-top:6px">' + muted('${T(l, "followed_more")}'.replace('{0}', rest)) + '</div>';
      return out;` }));
    // Hints are closed until tapped; the Python side has already merged rows of the same name, watts and phases.
    right.push(luxPanel({ entity: s, update: [s], rgbJs: "GREY", htmlJs: `
      const H = at('${s}', 'hints') || [];
      if (!H.length) return muted('${T(l, "no_hints")}');
      return '<details><summary style="cursor:pointer;font-weight:600">' + '${T(l, "hints_n")}'.replace('{0}', H.length) + '</summary>' +
        H.map((x) => line(GREY, nm(x.name), (x.power_w ? '~' + x.power_w + ' W' : '–') +
          (x.phases ? ' · ' + x.phases + ' ${T(l, "phase_short")}' : '') + '<br>' + muted(x.count + ' ×'))).join('') + '</details>';` }));
  }
  right.push(DISCLAIMER(l));
  return { title: T(l, "learning"), path: "learning", type: "sections", max_columns: 2,
    sections: [{ type: "grid", cards: left }, { type: "grid", cards: right }] };
}

function learningView(m, e, l, lux) {
  if (lux) return luxLearningView(m, e, l);
  const left = learningLeft(m, e, l, false);
  const right = [];
  const s = e.nilm_status;
  if (m.learning && s) {
    right.push(heading(T(l, "learning"), "mdi:brain"));
    right.push({ type: "markdown", content:
      `{% set s = '${s}' %}{% set c = state_attr(s, 'cycles') or {} %}{% set f = state_attr(s, 'followed') or {} %}` +
      `{% set h = state_attr(s, 'last_history') %}{% set r = state_attr(s, 'history_running') %}{% set u = state_attr(s, 'unreliable') or [] %}| | |\n|---|---|\n` +
      `| ${T(l, "unknown_cycles")} | {{ c.get('new', 0) }} |\n| ${T(l, "auto")} | {{ c.get('auto', 0) }} |\n` +
      `| ${T(l, "labelled")} | {{ c.get('labelled', 0) }} |\n| ${T(l, "masked")} | {{ c.get('masked', 0) }} |\n` +
      `| ${T(l, "ignored")} | {{ c.get('ignored', 0) }} |\n` +
      `| ${T(l, "followed")} | {{ states(s) }}: {{ f.get('power', 0) }} ${T(l, "power_w")}, {{ f.get('temperature', 0) }} ${T(l, "temperature")}, {{ f.get('switch', 0) + f.get('climate', 0) }} ${T(l, "switches")} |\n` +
      `| ${T(l, "subtracted")} | {{ state_attr(s, 'subtracted_w') }} W |\n` +
      `| ${T(l, "model")} | {{ '${T(l, "loaded")}' if state_attr(s, 'model_loaded') else '${T(l, "none")}' }} |\n` +
      `{% if u %}| ${T(l, "misplaced", "{{ u | length }}")} [${T(l, "choose_rooms")}](/config/integrations/integration/${DOMAIN}) | |\n{% endif %}` +
      `{% if r %}| **${T(l, "history_running")}** | **${T(l, "day_of", "{{ r.days_done }}", "{{ r.days }}")}** · {{ r.cycles_found }} ${T(l, "cycles_so_far")} · ${T(l, "started")} {{ (r.started | as_datetime | as_local).strftime('%H:%M') }} |` +
      `{% else %}| ${T(l, "history_last")} | {% if h %}{{ (h.ran_at | as_datetime | as_local).strftime('%-d.%-m %H:%M') }}: {{ h.cycles_found }} ${T(l, "cycles")}, {{ h.unknown }} ${T(l, "unknown_l")}, {{ h.already_known }} ${T(l, "known_l")}{% else %}–{% endif %} |{% endif %}` });
    right.push(heading(T(l, "metered"), "mdi:power-plug-outline"));
    right.push({ type: "markdown", content:
      `{% set m = state_attr('${s}', 'metered') or [] %}{% if not m %}${T(l, "no_metered")}{% else %}` +
      `| ${T(l, "device")} | ${T(l, "now")} | L1 / L2 / L3 | ${T(l, "status")} |\n|---|---:|:---:|---|\n` +
      `{% for d in m[:15] %}| {{ d.name }} | {{ d.watts }} W | {{ (d.shares | join(' / ')) ~ ' %' if d.shares else '–' }} | ` +
      `{{ '${T(l, "mirror")}' if d.mirror else ('${T(l, "subtracting")}' if d.subtracted else '${T(l, "learning_n")} ' ~ ([d.observations, 6] | min) ~ '/6') }} |\n{% endfor %}` +
      `{% if m | length > 15 %}\n… +{{ m | length - 15 }}{% endif %}{% endif %}` });
    right.push(heading(T(l, "hints"), "mdi:lightbulb-on-outline"));
    right.push({ type: "markdown", content:
      `{% set hs = state_attr('${s}', 'hints') or [] %}{% if not hs %}${T(l, "no_hints")}{% else %}` +
      `| ${T(l, "device")} | W | ${T(l, "phase_short")} | × |\n|---|---:|:---:|---:|\n` +
      `{% for x in hs %}| {{ x.name }} | {{ x.power_w or '–' }} | {{ x.phases or '–' }} | {{ x.count }} |\n{% endfor %}{% endif %}` });
  }
  right.push(DISCLAIMER(l));
  return { title: T(l, "learning"), path: "learning", type: "sections", max_columns: 2,
    sections: [{ type: "grid", cards: left }, { type: "grid", cards: right }] };
}

// The Settings view (docs/UI_STANDARD.md): always the last tab, also without the Learning tab. Features is for the
// switches of the meter (learning, show in dashboard); More has the links.
// The switches of the meters that are not shown, so a hidden meter always has a way back (HIDDEN is set from the
// websocket answer before the views are built).
let HIDDEN = [];
function hiddenCards(l, lux) {
  const on = T(l, "set_on"), off = T(l, "set_off");
  const cards = [];
  HIDDEN.forEach((h) => {
    [["nilm_show_in_dashboard", "set_show", "mdi:view-dashboard-outline", "100,181,246"],
      ["nilm_learning", "set_learn", "mdi:brain", "186,104,200"]].forEach(([k, label, icon, rgb]) => {
      const ent = (h.entities || {})[k];
      if (!ent) return;
      const title = String(h.title || "").replace(/[?\s]/g, "") ? h.title : T(l, "set_unnamed");
      const name = `${title}: ${T(l, label)}`;
      cards.push(lux ? luxButton({ entity: ent, icon, rgb, nameJs: `${JSON.stringify(name + ": ")} + (entity.state === 'on' ? '${on}' : '${off}')`, tap_action: { action: "toggle" } })
        : { type: "button", entity: ent, name, icon, show_state: true, tap_action: { action: "toggle" } });
    });
  });
  return cards.length ? [heading(T(l, "set_hidden"), "mdi:eye-off-outline"), ...cards] : [];
}

function settingsView(m, e, l, lux) {
  const integration = `/config/integrations/integration/${DOMAIN}`;
  const link = (key, icon, rgb, path) => linkButton(l, lux, key, icon, rgb, path);
  const on = T(l, "set_on"), off = T(l, "set_off");
  // The meter's switches: "Name: On/Off", as in the Cozify HAN's Settings.
  const features = [["nilm_learning", "set_learn", "mdi:brain", "186,104,200"],
    ["nilm_show_in_dashboard", "set_show", "mdi:view-dashboard-outline", "100,181,246"]].filter(([k]) => e[k]).map(([k, label, icon, rgb]) => {
    const name = T(l, label), desc = T(l, label + "_d");
    return lux ? luxButton({ entity: e[k], icon, rgb, desc, nameJs: `${JSON.stringify(name + ": ")} + (entity.state === 'on' ? '${on}' : '${off}')`, tap_action: { action: "toggle" } })
      : { type: "button", entity: e[k], name, icon, show_state: true, tap_action: { action: "toggle" } };
  });
  const cards = [
    ...(features.length ? [heading(T(l, "set_features"), "mdi:toggle-switch-outline"), ...features] : []),
    ...hiddenCards(l, lux),
    heading(T(l, "set_more"), "mdi:cog-outline"),
    link("set_configure", "mdi:cog", "255,202,40", integration),
    link("set_rooms", "mdi:floor-plan", "77,182,172", integration),
    ...(m.report ? [reportButton(l, lux)] : []),
    link("set_repairs", "mdi:wrench-outline", "239,154,154", "/config/repairs"),
    full({ type: "markdown", text_only: true, content: `<font color="gray">${T(l, "set_note")}</font>` }),
    DISCLAIMER(l)];
  return { title: T(l, "settings"), path: "settings", type: "sections", max_columns: 2,
    sections: [{ type: "grid", cards }] };
}

// Tab labels (the Cozify rule, same as the other Cozify dashboards): the name of the tab as text; with six tabs
// or more they do not fit a phone, so then every tab gets an icon instead (the name stays as its label).
const TAB_ICONS = { appliances: "mdi:home-lightning-bolt", learning: "mdi:brain", settings: "mdi:tune-variant" };
function tabIcons(views) {
  if (views.length < 6) return;
  views.forEach((v) => { v.icon = TAB_ICONS[v.path] || "mdi:view-dashboard"; });
}

class CozifyEnergyDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    const l = lang(hass);
    let meters = [];
    try {
      const res = await hass.callWS({ type: WS });
      meters = res.meters || [];
      HIDDEN = res.hidden || [];
    } catch (err) {
      meters = [];
      HIDDEN = [];
    }
    if (!meters.length) {
      const lux0 = config.luxury === false ? false : await defined("button-card", 1500);
      return { title: TITLE, views: [{ title: T(l, "appliances"), type: "sections", max_columns: 1,
        sections: [{ type: "grid", cards: [{ type: "markdown", content: T(l, "no_meter") }, ...hiddenCards(l, lux0)] }] }] };
    }
    // wait for the custom cards at once (they load in parallel), at most 1.5 s
    const [hasButton, hasSankey] = config.luxury === false ? [false, false]
      : await Promise.all([defined("button-card", 1500), defined("sankey-chart", 1500)]);
    const lux = hasButton;
    const build = (m) => {
      const e = m.entities || {};
      const views = [appliancesView(m, e, l, lux, hass, lux && hasSankey)];
      if (config.advanced) views.push(learningView(m, e, l, lux));
      views.push(settingsView(m, e, l, lux));                // always last
      tabIcons(views);
      const hh = (collapsed) => ({ type: "custom:cozify-household-card", entry_id: m.entry_id, household: m.household || {},
        choices: m.choices || {}, collapsed, grid_options: { columns: "full", rows: "auto" } });
      if (!m.setup && views[0].sections) {
        // The setup questions have not been answered: the household card is open at the very top, gone once they are.
        views[0].sections.unshift({ type: "grid", column_span: 2, cards: [hh(false)] });
      }
      const last = views[views.length - 1];
      if (last.sections && last.sections[0] && m.choices) {
        // After the features, before "More".
        const cs = last.sections[0].cards, at = cs.findIndex((c) => c.heading === T(l, "set_more"));
        cs.splice(at < 0 ? 0 : at, 0, hh(true));
      }
      return views;
    };
    setLocNames(meters, l);
    const picked = meters.find((x) => x.entry_id === config.entry_id);
    // A device marked as a test device is not shown (it can still be picked by its entry).
    if (meters.some((x) => !x.test)) meters = meters.filter((x) => !x.test);
    // Two meters can share a title (the same Cozify HAN twice): number them so that their tabs can be told apart.
    const seen = {};
    meters.forEach((x) => { seen[x.title] = (seen[x.title] || 0) + 1; });
    const nth = {};
    meters.forEach((x) => { if (seen[x.title] > 1) { nth[x.title] = (nth[x.title] || 0) + 1; if (nth[x.title] > 1) x.title = `${x.title} (${nth[x.title]})`; } });
    if (picked || meters.length === 1) {
      const m = picked || meters[0];
      return { title: meters.length > 1 ? m.title : TITLE, views: build(m) };
    }
    // Several meters: one tab per meter (its appliances); the meter's other views open from buttons on it.
    const slug = (t, i) => (String(t).toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "house") + "-" + (i + 1);
    const go = (path) => ({ action: "navigate", navigation_path: `/${window.location.pathname.split("/")[1]}/${path}` });
    const views = [];
    meters.forEach((m, i) => {
      const prefix = slug(m.title, i), own = build(m);
      const links = own.slice(1).map((v) => ({ title: v.title, path: `${prefix}-${v.path}`, icon: v.path === "learning" ? "mdi:brain" : v.path === "settings" ? "mdi:cog-outline" : "mdi:home-lightning-bolt" }));
      own.forEach((v, k) => {
        v.path = k === 0 ? prefix : `${prefix}-${v.path}`;
        if (k === 0) { v.title = m.title; v.icon = undefined; } else { v.subview = true; v.title = `${m.title}: ${v.title}`; v.back_path = `/${window.location.pathname.split("/")[1]}/${prefix}`; }
      });
      if (links.length) {
        const nav = { type: "grid", column_span: 2, cards: [{ type: "grid", columns: links.length, square: false,
          grid_options: { columns: "full", rows: "auto" },
          cards: links.map((x) => (lux ? luxButton({ name: x.title, icon: x.icon, rgb: "100,181,246", tap_action: go(x.path) })
            : { type: "button", name: x.title, icon: x.icon, tap_action: go(x.path) })) }] };
        own[0].sections = [nav, ...(own[0].sections || [])];
      }
      views.push(...own);
    });
    return { title: TITLE, views };
  }

  static async getConfigElement() {
    return document.createElement(`${TYPE}-strategy-editor`);
  }
}

class CozifyEnergyStrategyEditor extends HTMLElement {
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
      { name: "entry_id", selector: { text: {} } },
    ];
    this._form.computeLabel = (s) => T(l, `opt_${s.name}`);
  }
}

// --- the household settings card: the three questions answered inside the dashboard --------------------------
// Saved over the admin-only websocket command cozify/energy_settings_save (the same checks as Configure).
const HH_SAVE = `${DOMAIN}/energy_settings_save`;
const hhEsc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
class CozifyHouseholdCard extends HTMLElement {
  setConfig(config) {
    this._config = config;
    const h = config.household || {};
    this._s = { heating: h.heating || null, have: new Set(h.have || []), models: { ...(h.models || {}) }, open: !config.collapsed, msg: "" };
    this._render();
  }
  set hass(hass) { this._hass = hass; }
  getCardSize() { return this._s && this._s.open ? 8 : 1; }
  _l() { return lang(this._hass); }
  _render() {
    if (!this._config) return;
    const l = this._l(), c = this._config, s = this._s, ch = c.choices || {};
    const rgb = "255,202,40";
    const chip = (on, attr, label) => `<div role="button" tabindex="0" ${attr} style="cursor:pointer;padding:9px 14px;border-radius:18px;font-size:14px;` +
      `border:1px solid rgba(${rgb},${on ? 0.9 : 0.25});background:${on ? `linear-gradient(135deg,rgba(${rgb},0.30),rgba(${rgb},0.08))` : "rgba(255,255,255,0.03)"};` +
      `box-shadow:${on ? `0 0 12px rgba(${rgb},0.35)` : "none"};color:var(--primary-text-color)">${hhEsc(label)}</div>`;
    const heat = (ch.heating || []).map((k) => chip(s.heating === k, `data-heat="${hhEsc(k)}"`, T(l, "heat_" + k))).join("");
    const kinds = (ch.kinds || []).map((k) => chip(s.have.has(k), `data-kind="${hhEsc(k)}"`, T(l, "kind_" + k))).join("");
    const models = (ch.kinds || []).filter((k) => s.have.has(k)).map((k) =>
      `<label style="display:block;margin-top:10px;font-size:13px;opacity:.8">${hhEsc(T(l, "kind_" + k))}: ${hhEsc(T(l, "hh_model"))}` +
      `<input data-model="${hhEsc(k)}" maxlength="80" value="${hhEsc(s.models[k] || "")}" style="display:block;box-sizing:border-box;width:100%;margin-top:4px;` +
      `padding:10px 12px;border-radius:12px;border:1px solid rgba(${rgb},0.3);background:rgba(255,255,255,0.04);color:var(--primary-text-color);font-size:15px"></label>`).join("");
    const head = `<div data-toggle role="button" tabindex="0" style="display:flex;align-items:center;gap:12px;cursor:${c.collapsed ? "pointer" : "default"}">` +
      `<ha-icon icon="mdi:home-heart" style="color:rgb(${rgb});filter:drop-shadow(0 0 6px rgba(${rgb},0.6))"></ha-icon>` +
      `<div style="flex:1"><div style="font-size:17px;font-weight:500">${hhEsc(T(l, "hh_title"))}</div>` +
      `<div style="font-size:13px;opacity:.7">${hhEsc(T(l, "hh_sub"))}</div></div>` +
      (c.collapsed ? `<ha-icon icon="mdi:chevron-${s.open ? "up" : "down"}"></ha-icon>` : "") + `</div>`;
    const body = s.open ? `<div style="margin-top:16px"><div style="font-size:14px;font-weight:500;margin-bottom:8px">${hhEsc(T(l, "hh_heating"))}</div>` +
      `<div style="display:flex;flex-wrap:wrap;gap:8px">${heat}</div>` +
      `<div style="font-size:14px;font-weight:500;margin:16px 0 8px">${hhEsc(T(l, "hh_have"))}</div>` +
      `<div style="display:flex;flex-wrap:wrap;gap:8px">${kinds}</div>${models}` +
      `<div style="display:flex;align-items:center;gap:12px;margin-top:18px"><div data-save role="button" tabindex="0" style="cursor:pointer;padding:11px 26px;border-radius:20px;font-weight:500;` +
      `background:linear-gradient(135deg,rgba(${rgb},0.55),rgba(${rgb},0.2));border:1px solid rgba(${rgb},0.9);box-shadow:0 0 14px rgba(${rgb},0.4);color:var(--primary-text-color)">${hhEsc(T(l, "hh_save"))}</div>` +
      `<div style="font-size:13px;opacity:.85">${hhEsc(s.msg)}</div></div></div>` : "";
    this.innerHTML = `<ha-card style="padding:16px;border-radius:18px;border:1px solid rgba(${rgb},0.25);` +
      `background:linear-gradient(135deg,rgba(${rgb},0.10),rgba(255,255,255,0.02));box-shadow:0 0 18px rgba(${rgb},0.12)">${head}${body}</ha-card>`;
    this._wire();
  }
  _wire() {
    const s = this._s, q = (sel) => this.querySelectorAll(sel);
    const act = (el, fn) => { el.addEventListener("click", fn); el.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); fn(); } }); };
    q("[data-toggle]").forEach((el) => act(el, () => { if (this._config.collapsed) { s.open = !s.open; this._render(); } }));
    q("[data-heat]").forEach((el) => act(el, () => { const k = el.getAttribute("data-heat"); s.heating = s.heating === k ? null : k; this._render(); }));
    q("[data-kind]").forEach((el) => act(el, () => { const k = el.getAttribute("data-kind"); if (s.have.has(k)) s.have.delete(k); else s.have.add(k); this._render(); }));
    q("[data-model]").forEach((el) => el.addEventListener("input", () => { s.models[el.getAttribute("data-model")] = el.value; }));
    q("[data-save]").forEach((el) => act(el, () => this._save()));
  }
  async _save() {
    const s = this._s, l = this._l();
    const models = {};
    for (const k of s.have) if ((s.models[k] || "").trim()) models[k] = s.models[k].trim();
    s.msg = "…"; this._render();
    try {
      await this._hass.callWS({ type: HH_SAVE, entry_id: this._config.entry_id, section: "household",
        values: { heating: s.heating, have: [...s.have], models } });
      s.msg = T(l, "hh_saved");
    } catch (err) { s.msg = T(l, "hh_error"); }
    this._render();
  }
}
if (!customElements.get("cozify-household-card")) customElements.define("cozify-household-card", CozifyHouseholdCard);

if (!customElements.get(`ll-strategy-dashboard-${TYPE}`)) {
  customElements.define(`ll-strategy-dashboard-${TYPE}`, CozifyEnergyDashboardStrategy);
  customElements.define(`${TYPE}-strategy-editor`, CozifyEnergyStrategyEditor);
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: TYPE,
    strategyType: "dashboard",
    name: TITLE,
    description: T(lang(document.querySelector("home-assistant")?.hass), "strategy_desc"),
    documentationURL: "https://github.com/cozify/energy-home-assistant",
  });
}
