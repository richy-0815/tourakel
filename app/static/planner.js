/* Routenplaner: Punkte auf der Karte oder per Ortssuche setzen, eigener Valhalla-Dienst
   plant, die GPX laeuft danach durch die normale Analyse (uploadFile) und laesst sich herunterladen.
   Nutzt die Globals der jeweiligen Seite: map, $, esc, uploadFile – in Tourakel zusaetzlich veh. */
(function () {
  const TOURAKEL = typeof veh !== "undefined";
  // Fahrzeug fuer den Server: Profil + Werte dieser Reise (#114 Stufe 3), Format unveraendert
  const vehOut = () => (TOURAKEL && tourReise ? { ...veh, ...tourReise } : TOURAKEL ? veh : null);
  // Reisebudget (Ticket #96): Art und Gebuehr des Platzes am Nacht-Punkt merken – reisen mit der Tour und dem Teilen-Link
  const SITES = ["caravan_site", "camp_site", "free"];
  function campBudget(f, kind) {
    const o = {}, k = kind || (f && f.kind);
    if (!TOURAKEL || !f) return o;
    if (k === "caravan_site" || k === "camp_site") o.kind = k;
    if (typeof f.charge === "string" && f.charge.trim()) o.charge = f.charge.trim().slice(0, 60);
    if (typeof f.fee === "boolean") o.fee = f.fee;
    return o;
  }
  const pts = [];                 // {lat, lon, name, stop}
  const layer = L.layerGroup().addTo(map);
  let line = null, picking = false, lastGpx = null, lastName = "geplante-route";
  let lastLegs = null, lastStayPts = null;   // Abschnitte + Punkt-Stand der letzten Planung (Fahrplan)
  let varLayer = null, varSeq = 0, varNote = "";   // Alternativrouten, s. loadVariants
  let varCtl = null, varLater = null;   // laufende Suche (AbortController) / erst nach der Pruefung suchen (0.91.1)
  // Ride: Planen startet die Analyse nicht selbst – dafuer der grosse Knopf „Analyse starten“.
  // Tourakel (0.91.0, Ticket #141): ein Hauptknopf „Planen & prüfen“ macht beides, „Nur planen“ steht klein daneben (syncGo).
  // Programm-Aufrufe von doPlan() (Variante, Umfahren, Tour oeffnen …) planen nur.
  // analyzedGpx = die GPX, die zuletzt in die Analyse ging (anderer Stand -> „Analyse aktualisieren“).
  let analyzedGpx = null;
  let planning = null, planned = false;   // Tourakel: laufende Planung (AbortController) / zu diesen Punkten schon einmal geplant
  let checking = null, goAt = 0;          // Tourakel: GPX, die gerade geprueft wird / letzter Start per Hauptknopf (Doppelklick)
  // gerade nicht planbar: laeuft schon oder zu wenige Punkte
  const planBlocked = () => (TOURAKEL ? !!planning || pts.length < 2 : $("pl-go").disabled);
  let todoBox = null, maxKm = 1000;   // Kasten „Noch zu tun“ auf der Karte (Tourakel, s. planTodo); Etappen-Grenze der Analyse
  // Analyse zur Tour speichern – plannerAnalysis = letzte fertige Analyse einer Planer-Route
  let plannerAnalysis = null, storedPending = null;
  let routeKey = "", routePlan = null;   // letzte Planung (Antwort von /api/plan) und wofuer sie gilt – geht mit der Tour (0.93.0)
  let syncHook = () => {};
  let impHook = () => {};          // Knopf „Import einfuegen/uebernehmen“ je nach Planer-Stand (unten)
  let drag = null;                  // Umsortieren in der Liste: {i} = aktuelle Position des gezogenen Punkts          // gesetzt vom grossen Umschalter (weiter unten)
  // Umweltzonen (nur Tourakel): gemiedene Zonen-IDs, Schalter „Umweltzonen meiden“, Hinweis vom Server
  const avoided = new Set();
  // „Durchfahren“: Nacht-Vorschlag ausblenden – je Etappe/Nacht, bis sich die Punkte aendern
  const skipNights = new Set();
  let lezOn = false, lezNote = null, autoNext = false, autoCount = 0;
  let avoidToll = false, avoidFerry = false;   // Maut/Faehren meiden (nur Tourakel)
  let replanAfter = false;   // waehrend einer Planung umgeschaltet -> danach als „neu planen“ markieren
  // Laender meiden (0.84.0, #95): [{cc, name}]; ccToll = Maut der Route davor ({sig, eur, chf}) fuer den Vergleich
  let avoidCC = [], ccToll = null, ccBase = null;
  const avoidBody = () => (TOURAKEL && (avoidToll || avoidFerry || avoidCC.length)
    ? { avoid: { toll: avoidToll, ferry: avoidFerry, ...(avoidCC.length ? { countries: avoidCC.map((c) => c.cc) } : {}) } } : {});
  // dieselbe Tour? (automatisch gesetzte Punkte zaehlen nicht)
  const tourSig = () => JSON.stringify([pts.filter((p) => !PlanText.isAuto(p)).map((p) => [p.lat, p.lon, p.mode || ""]), $("pl-mode").value, vehOut()]);
  // Abschnitts-Modi: pts[i].mode gilt fuer den Abschnitt BIS Punkt i (Start hat keinen)
  // Autobahn-Piktogramm statt 🛣 (static/autobahn.js) – Tourakel: ein Chip „mit/ohne“ je Abschnitt, Ride: drei Knoepfe
  const AB = window.Autobahn;
  const LEG_MODES = ["fast", "noway", "curvy"];
  const LEG_TITLE = { fast: "Mit Autobahn (schnell)", noway: "Ohne Autobahn", curvy: "Kleine Straßen & Kurven" };
  const legMode = (i) => pts[i].mode || $("pl-mode").value;
  // Autobahn ist Standard: nie eine alte Auswahl vom Browser wiederherstellen lassen
  $("pl-mode").value = "fast";
  // Tourakel: „Route bevorzugen“ (0.70.0, #85 Stufe 3) – gilt fuer alle Abschnitte ohne eigene Einstellung
  const preferSel = TOURAKEL ? $("pl-prefer") : null;

  // Start/Ziel als ovale Schilder, Zwischenpunkte als Nummern-Kreise
  const icon = (n, last, stop) => (n === 0 || last)
    ? L.divIcon({ className: "", iconSize: [58, 26], iconAnchor: [29, 13],
        html: `<div class="wp-pill ${n === 0 ? "start" : "ziel"}">${n === 0 ? "Start" : "Ziel"}</div>` })
    : L.divIcon({ className: "", iconSize: [24, 24], iconAnchor: [12, 12],
        html: `<div class="wp ${stop ? "stop" : ""}">${n}</div>` });
  const short = (p) => (TOURAKEL ? PlanText.kurz(p) : PlanText.label(p));   // voller Name: PlanText.label
  // Aufenthalte zusammen (min) – nur Zwischenpunkte ohne Nacht, wie der Server sie zaehlt
  const stayTotal = () => pts.slice(1, -1).filter((p) => !p.stop).reduce((a, p) => a + (p.stay || 0), 0);
  function stayPick(p, i) {
    const opts = [...new Set([...Aufenthalt.OPTIONS, p.stay || 0])].sort((a, b) => a - b);
    return `<select class="stay" data-stay="${i}" aria-label="Aufenthalt an diesem Punkt" title="Aufenthalt hier – verschiebt Ankunft und Wetter im Fahrplan">${
      opts.map((m) => `<option value="${m}"${(p.stay || 0) === m ? " selected" : ""}>⏱ ${m ? Aufenthalt.fmt(m) : "–"}</option>`).join("")}</select>`;
  }
  // eigenes Tageslimit fuer die Etappe ab Start/Nacht-Punkt („Standard“ = Auswahl oben, 0 = keine Vorschlaege)
  const NIGHT_H = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];   // 2–12 h wie der Server (Ticket #92)
  function nightPick(p, i) {
    const v = p.night_hours ?? "";
    return `<select class="stay nh" data-nh="${i}" aria-label="Übernachtung vorschlagen für die Etappe ab hier" title="Übernachtung vorschlagen für die Etappe ab hier – „Standard“ nimmt die Auswahl oben">${
      [["", "🌙 Standard"], ...NIGHT_H.map((h) => [h, `🌙 ${h} h`]), [0, "🌙 aus"]]
        .map(([k, t]) => `<option value="${k}"${String(v) === String(k) ? " selected" : ""}>${t}</option>`).join("")}</select>`;
  }
  // Naechte am Nacht-Punkt (Ticket #45) – derselbe Wert wie „Nächte“ im Fahrplan
  function nightsPick(p, i) {
    const v = Number.isInteger(p.nights) ? p.nights : 1;
    const opts = [...new Set([1, 2, 3, 4, 5, 6, 7, v])].sort((a, b) => a - b);
    return `<select class="stay nn" data-nn="${i}" aria-label="Nächte an diesem Ort" title="Nächte hier – steht auch im Fahrplan unter „Nächte“">${
      opts.map((n) => `<option value="${n}"${n === v ? " selected" : ""}>🛏 ${n}</option>`).join("")}</select>`;
  }
  // je Etappe das eigene Limit (Stunden, 0 = aus) oder null – Etappen beginnen am Start und an jedem Nacht-Punkt
  const stageLimits = () => pts.flatMap((p, i) => (i === 0 || (p.stop && i < pts.length - 1) ? [p.night_hours ?? null] : []));
  const hm = (min) => { const m = Math.round(min); return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} h`; };

  /* Tourakel-Punktliste (#115): Etappen als Gruppen, je Punkt eine ruhige Zeile, Einstellungen zum Aufklappen.
     Die Bedienelemente behalten ihre data-Attribute (data-nn, data-nh, data-stay, data-leg …), nur die Lage aendert sich. */
  let openRow = null;                // aufgeklappter Punkt (immer nur einer)
  const folded = new WeakSet();      // zugeklappte Etappen, Schluessel = Punkt am Etappenbeginn
  const KINDS = [["pass", "Durchfahren"], ["pause", "Pause"], ["night", "Nacht"]];
  function ptBody(p, i, k) {
    const n = pts.length, rows = [];
    rows.push(`<label class="pt-f"><span>Name</span><input type="text" class="nm-in" data-nmin="${i}" maxlength="${PlanText.NAME_MAX}" value="${esc(p.name || "")}" `
      + `placeholder="${esc(PlanText.coords(p))}" aria-label="Name des Punkts (leer = Koordinate)" autocomplete="off"></label>`);
    if (k !== "start" && k !== "ziel") {
      rows.push(`<div class="pt-f"><span>Hier</span><span class="pt-seg" role="group" aria-label="Was passiert an diesem Punkt?">${
        KINDS.map(([v, t]) => `<button type="button" data-kind="${i}" data-k="${v}" aria-pressed="${k === v}">${t}</button>`).join("")}</span></div>`);
    }
    if (k === "pause") rows.push(`<label class="pt-f"><span>Aufenthalt</span>${stayPick(p, i)}</label>`);
    if (k === "night") rows.push(`<label class="pt-f"><span>Nächte</span>${nightsPick(p, i)}</label>`);
    if (k === "night") {   // 📌 fester Termin (1.5.0): Ankunft + Naechte = Weiterfahrt, die Knoepfe setzt fixPickers()
      rows.push(`<div class="pt-f"><span>📌 Fester Termin</span><span class="pt-fix"><span data-fix="${i}"></span>${p.fix
        ? ` <span>bis</span> <span data-fixto="${i}"></span> <button type="button" class="ghost small" data-fixdel="${i}" aria-label="Festen Termin entfernen" title="Festen Termin entfernen">✕</button>` : ""}</span></div>`);
    }
    if (n > 1 && (k === "start" || k === "night")) rows.push(`<label class="pt-f"><span>Tageslimit ab hier</span>${nightPick(p, i)}</label>`);
    if (i > 0) rows.push(`<div class="pt-f"><span>Autobahn bis hier</span>${AB.legChip(i, legMode(i), `Abschnitt bis ${esc(short(p))}`)}</div>`);
    rows.push(`<div class="pt-act"><button type="button" class="ghost small" data-show="${i}">Auf der Karte zeigen</button>`
      + `<button type="button" class="ghost small" data-ptinfo="${i}" aria-expanded="${openPt === i}">${p.camp ? "Details zum Platz" : "Details und Karte"}</button>`
      + (k === "night" || k === "ziel" ? `<a class="ghost small" target="_blank" rel="noopener" href="${esc(window.AusflugLink.href(p, tourId))}">🥾 Ausflug von hier</a>` : "")
      + `<button type="button" class="ghost small danger" data-del="${i}">Entfernen</button></div>`);
    return rows.join("");
  }
  // Datumsknoepfe des aufgeklappten Nacht-Punkts; aendert nur den Fahrplan, nicht die Route
  function fixPickers() {
    const p = pts[openRow];
    if (!p) return;
    const done = (id) => { draw(); document.dispatchEvent(new CustomEvent("planner-nights")); $(id)?.focus(); };
    const a = $("pl-list").querySelector(`[data-fix="${openRow}"]`), b = $("pl-list").querySelector(`[data-fixto="${openRow}"]`);
    const n = Number.isInteger(p.nights) ? p.nights : 1;
    if (a) a.id = "pt-fix-an";   // geht an den Knopf ueber (datepick.js)
    if (b) b.id = "pt-fix-ab";
    if (a) DatePick.attach(a, { value: p.fix || "", min: tourStart || "", near: tourStart || "", label: "Fester Termin, Ankunft", placeholder: "Ankunft wählen",
      onChange: (v) => { if (v) p.fix = v; else delete p.fix; done("pt-fix-an"); } });
    if (b) DatePick.attach(b, { value: DatePick.addDays(p.fix, n), min: DatePick.addDays(p.fix, 1), label: "Fester Termin, Weiterfahrt",
      onChange: (v) => {
        if (v) p.nights = Math.min(Math.max(Math.round((Date.parse(v) - Date.parse(p.fix)) / 864e5), 1), Aufenthalt.NIGHTS_MAX);
        done("pt-fix-ab");
      } });
    const del = $("pl-list").querySelector(`[data-fixdel="${openRow}"]`);
    if (del) del.addEventListener("click", (e) => { e.stopPropagation(); delete p.fix; done("pt-fix-an"); });
  }
  function tourakelList() {
    const PL = window.PunktListe, n = pts.length, top = $("pl-mode").value;
    const st = PL.stages(pts);
    // km/Zeit je Etappe nur, solange die Planung zu den Punkten passt
    const fresh = !!(line && lastLegs && lastStayPts && lastStayPts.length === n && lastStayPts.every((q, k) => q.stop === !!pts[k].stop));
    if (openRow !== null && !pts[openRow]) openRow = null;
    const tage = fresh && tourStart ? reiseTage() : null;
    if (openRow !== null) { const so = PL.stageOf(st, openRow); if (so) folded.delete(pts[so.from]); }
    let html = "";
    pts.forEach((p, i) => {
      const s = PL.stageOf(st, i), hid = !!(s && folded.has(pts[s.from])), k = PL.kind(p, i, n);
      if (s && i === s.first) {
        const ss = fresh ? PL.stageStats(s, lastLegs) : null, tag = tage && tage[s.n - 1] ? `${TripSum.tagText(TripSum.isoPlus(tourStart, tage[s.n - 1].day))} · ` : "";
        html += `<li class="stage-h${hid ? " folded" : ""}"><button type="button" class="st-tog" data-fold="${s.from}" aria-expanded="${!hid}">`
          + `<b>Etappe ${s.n}</b><span class="st-route">${esc(short(pts[s.from]))} → ${esc(short(pts[s.to]))}</span></button>`
          + `<span class="st-stat">${ss ? `${tag}${Math.round(ss.km).toLocaleString("de-DE")} km · ${hm(ss.min)}` : `${s.to - s.first + 1} Punkte`}</span></li>`;
      }
      const legOff = i > 0 && p.mode && p.mode !== top ? legMode(i) === "noway" : null;
      if (legOff !== null) html += `<li class="leg dev${legOff ? " off" : ""}"${hid ? " hidden" : ""}>${AB.pic(legOff)}<span>${legOff ? "ohne" : "mit"} Autobahn bis ${esc(short(p))}</span></li>`;
      const open = openRow === i;
      const badge = k === "start" || k === "ziel" ? `<span class="wp-pill sm ${k}">${k === "start" ? "Start" : "Ziel"}</span>` : `<span class="wp ${p.stop ? "stop" : ""}">${i}</span>`;
      const sum = PL.summary(p, i, n, { fmt: Aufenthalt.fmt });
      html += `<li data-pt="${i}" class="pt k-${k}${p.stop ? " stop" : ""}${open ? " open" : ""}${drag && drag.i === i ? " dragging" : ""}"${hid ? " hidden" : ""}>`
        + `<div class="pt-row">${n > 1 ? `<button type="button" class="grip" data-grip="${i}" title="Ziehen zum Umsortieren (oder Pfeiltasten)" aria-label="${esc(short(p))} verschieben">⠿</button>` : ""}`
        + `${badge}<span class="nm" data-show="${i}" role="button" tabindex="0" title="${esc(PlanText.label(p))} – antippen zeigt den Punkt auf der Karte">${esc(short(p))}</span>`
        + `<span class="pt-sum" data-tog="${i}">${sum.map(esc).join(" · ")}</span>`
        + `<button type="button" class="pt-tog" data-tog="${i}" aria-expanded="${open}" aria-controls="pt-body-${i}" aria-label="Einstellungen zu ${esc(short(p))}" title="Einstellungen"></button></div>`
        + `<div class="pt-body" id="pt-body-${i}"${open ? "" : " hidden"}>${ptBody(p, i, k)}</div></li>`
        + `<li class="pl-detail" data-ptdetail="${i}" hidden></li>`;
    });
    return html;
  }

  // Marker je Punkt – die Liste links hebt „ihren“ Punkt auf der Karte hervor (showPt/hlPt)
  let ptMarkers = [], hlIdx = -1;
  function draw() {
    layer.clearLayers();
    ptMarkers = []; hlIdx = -1;
    pts.forEach((p, i) => {
      ptMarkers[i] = L.marker([p.lat, p.lon], { icon: icon(i, i === pts.length - 1 && i > 0, p.stop), draggable: true, zIndexOffset: 900 })
        .on("dragend", (e) => {   // eigener Name bleibt, Vorschlag/Suchtreffer neu ermitteln
          const ll = e.target.getLatLng(); Object.assign(p, { lat: ll.lat, lon: ll.lng }); delete p.heading;
          PlanText.afterMove(p); resetLez(); draw(); suggestName(p);
        })
        .bindTooltip(esc(PlanText.label(p))).addTo(layer);
    });
    // duenne Verbindung nur, solange es keine geplante Route gibt (Ticket #49: sonst nur Unruhe auf der Karte)
    if (pts.length > 1 && !line) L.polyline(pts.map((p) => [p.lat, p.lon]), { color: "#888", weight: 2, dashArray: "4 6", interactive: false }).addTo(layer);
    if (line) { line.addTo(layer); syncEven(); showZeit(); }
    else { clearNights(); showShort(null); showEven(null); showZeit(); clearVariants(); }   // Route ungueltig -> ihre Alternativen auch
    $("pl-list").innerHTML = TOURAKEL ? tourakelList() : pts.map((p, i) => (i === 0 ? "" : TOURAKEL
      ? `<li class="leg">${AB.legChip(i, legMode(i), `Abschnitt bis ${esc(short(p))}`)}</li>`
      : `<li class="leg"><span class="mini" role="group" aria-label="Abschnitt bis ${esc(short(p))}">${
      LEG_MODES.map((m) => `<button type="button" data-leg="${i}" data-mode="${m}" class="${legMode(i) === m ? "on" : ""}" title="${LEG_TITLE[m]}" aria-label="${LEG_TITLE[m]}" aria-pressed="${legMode(i) === m}">${AB.legLabel(m)}</button>`).join("")}</span></li>`)
      + `<li data-pt="${i}" class="${drag && drag.i === i ? "dragging" : ""}">${pts.length > 1
        ? `<button type="button" class="grip" data-grip="${i}" title="Ziehen zum Umsortieren (oder Pfeiltasten)" aria-label="${esc(short(p))} verschieben">⠿</button>` : ""}${i === 0 || (i === pts.length - 1 && i)
        ? `<span class="wp-pill sm ${i === 0 ? "start" : "ziel"}">${i === 0 ? "Start" : "Ziel"}</span>`
        : `<span class="wp ${p.stop ? "stop" : ""}">${i}</span>`}
      <span class="nm" data-show="${i}" role="button" tabindex="0" title="${esc(PlanText.label(p))} – antippen zeigt den Punkt auf der Karte, ✎ benennt um">${esc(short(p))}</span>
      <button type="button" class="x ren" data-rename="${i}" aria-label="Punkt umbenennen" title="Umbenennen">✎</button>
      ${TOURAKEL && i > 0 && i < pts.length - 1 ? `<label class="ov" title="Übernachtung: hier endet eine Etappe"><input type="checkbox" data-stop="${i}" ${p.stop ? "checked" : ""}> Nacht</label>` : ""}
      ${TOURAKEL && p.stop && i > 0 && i < pts.length - 1 ? nightsPick(p, i) : ""}
      ${TOURAKEL && pts.length > 1 && (i === 0 || (p.stop && i < pts.length - 1)) ? nightPick(p, i) : ""}
      ${TOURAKEL && i > 0 && i < pts.length - 1 && !p.stop ? stayPick(p, i) : ""}
      ${TOURAKEL ? `<button type="button" class="x info" data-ptinfo="${i}" aria-label="Details und Karte zu diesem Punkt" title="Details und Karte">ℹ</button>` : ""}
      <button type="button" class="x" data-del="${i}" aria-label="Punkt entfernen">✕</button></li>`
      + (TOURAKEL ? `<li class="pl-detail" data-ptdetail="${i}" hidden></li>` : "")).join("");
    if (TOURAKEL) fixPickers();
    $("pl-list").classList.toggle("sorting", !!drag);
    if (TOURAKEL) window.AusflugLink.zeigen(tourId);
    if (openPt !== null && pts[openPt]) showPtInfo(openPt); else openPt = null;
    if (TOURAKEL) syncGo(); else $("pl-go").disabled = pts.length < 2;
    $("pl-empty").hidden = pts.length > 0;
    syncHook();
    impHook();
    tourDirty();
    planTodo();
  }

  // andere Punkte = andere Route: gemiedene Umweltzonen gelten nur fuers Neu-Planen derselben Punkte
  function resetLez() { avoided.clear(); lezNote = null; skipNights.clear(); }

  // Punkt von -> nach verschieben (Liste ziehen oder Pfeiltasten). Die betroffenen Abschnitte (zum Punkt, danach,
  // und die alte Luecke) fallen auf die Standard-Streckenart zurueck; Start/Ziel sind nie „Nacht“.
  function move(from, to) {
    if (to < 0 || to >= pts.length || to === from) return false;
    const after = pts[from + 1];
    const [p] = pts.splice(from, 1);
    pts.splice(to, 0, p);
    [p, after, pts[to + 1]].forEach((q) => { if (q) delete q.mode; });
    pts[0].stop = false; pts[pts.length - 1].stop = false;
    openRow = null; openPt = null;
    resetLez(); line = null; $("pl-result").hidden = true; $("pl-err").hidden = true;
    return true;
  }

  function add(lat, lon, name) {
    if (pts.length >= 25) return;
    const p = { lat, lon, name: name || "", stop: false };
    pts.push(p);
    resetLez(); line = null; $("pl-result").hidden = true; draw();
    if (!name) suggestName(p);
  }

  // Namensvorschlag fuer per Klick gesetzte/verschobene Punkte: „Wetzlar“ / „bei Gießen“ aus den
  // lokalen Kartendaten. Schlaegt das fehl, bleibt die Koordinate; eigene Namen werden nie ueberschrieben.
  let renaming = null;
  function suggestName(p) {
    if (p.custom || p.name) return;
    fetch(`/api/place?lat=${p.lat.toFixed(6)}&lon=${p.lon.toFixed(6)}`).then((r) => (r.ok ? r.json() : null)).then((j) => {
      if (j && pts.includes(p) && PlanText.applySuggestion(p, j.name)) { syncNaviName(p); if (renaming === null) draw(); }
    }).catch(() => {});
  }
  // Umbenennen nach dem Planen: „Ans Navi schicken“ nimmt die Namen vom Planungsstand – den passenden Eintrag nachziehen
  function syncNaviName(p) {
    const i = pts.indexOf(p);
    if (naviPts && naviPts.length === pts.length && i >= 0) naviPts[i].name = PlanText.stopName(p);
  }
  function startRename(i) {
    const p = pts[i], nm = $("pl-list").querySelector(`li[data-pt="${i}"] .nm`);
    if (!p || !nm) return;
    const input = document.createElement("input");
    Object.assign(input, { className: "nm-edit", maxLength: PlanText.NAME_MAX, value: p.name || "", placeholder: PlanText.coords(p) });
    input.setAttribute("aria-label", "Name des Punkts (leer = Koordinate)");
    nm.replaceWith(input);
    renaming = i;
    input.focus(); input.select();
    let done = false;
    const finish = (save) => {
      if (done) return;
      done = true; renaming = null;
      if (save && input.value !== (p.name || "")) { PlanText.rename(p, input.value); syncNaviName(p); }
      draw();
    };
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); finish(true); }
      else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); finish(false); }
    });
    input.addEventListener("blur", () => finish(true));
  }

  // Tourakel: Name im aufgeklappten Punkt bearbeiten (statt ✎)
  function editName(i) {
    openRow = i; draw();
    const inp = $("pl-list").querySelector(`[data-nmin="${i}"]`);
    if (inp) { inp.focus(); inp.select(); }
  }
  if (TOURAKEL) {
    // waehrend des Tippens keine Namensvorschlaege einzeichnen (draw() wuerde das Feld ersetzen)
    $("pl-list").addEventListener("focusin", (e) => { const t = e.target.closest("[data-nmin]"); if (t) renaming = +t.dataset.nmin; });
    $("pl-list").addEventListener("focusout", (e) => { if (e.target.closest("[data-nmin]")) renaming = null; });
    $("pl-list").addEventListener("keydown", (e) => {
      const t = e.target.closest("[data-nmin]");
      if (!t) return;
      if (e.key === "Enter") { e.preventDefault(); t.blur(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); t.value = pts[+t.dataset.nmin].name || ""; t.blur(); }
    });
  }

  function setPick(on) {
    picking = on;
    $("pl-pick").classList.toggle("on", on);
    $("pl-pick").textContent = on ? "✓ Klicks setzen Punkte" : "Punkte auf der Karte setzen";
    map.getContainer().classList.toggle("picking", on);
  }

  map.on("click", (e) => { if (picking) add(e.latlng.lat, e.latlng.lng); });

  // Platz aus „Uebernachten & Versorgen“ als Nacht-Punkt: dort einfuegen, wo der Umweg am kleinsten ist,
  // nie hinter das Ziel, dann sofort neu planen. false = keine geplante Route (z. B. hochgeladene GPX).
  window.planner = {
    // Fahrpausen der Tour: Fahrplan (tourakel.js) setzt/liest sie, gespeichert wird sie mit der Reise
    pause() { return tourPause; },
    setPause(v) { tourPause = v; tourDirty(); },
    // Startdatum (1.0.0): Fahrplan (tourakel.js) setzt/liest es, gespeichert und geteilt mit der Tour
    start() { return tourStart; },
    setStart(v) { if ((v || null) !== tourStart) { tourStart = v || null; tourDirty(); zeitNeu(); } },
    end() { return tourEnd; },   // Ende der Reise, optional: Planer und Fahrplan rechnen damit
    setEnd(v) { if ((v || null) !== tourEnd) { tourEnd = v || null; tourDirty(); zeitNeu(); } },
    // Abfahrt: Vorgabe fuer alle Etappen (null = 08:30) und eigene Zeit je Etappe – ebenso Teil der Tour
    time() { return tourTime; },
    setTime(v) { const t = v && v !== "08:30" ? v : null; if (t !== tourTime) { tourTime = t; tourDirty(); } },
    // Reisebudget (Ticket #96): Personen, eigene Posten, Standardpreise – gespeichert und geteilt mit der Tour
    budget() { return tourBudget; },
    setBudget(b) { tourBudget = b && Object.keys(b).length ? b : null; tourDirty(); },
    // „Diese Reise“ (#114 Stufe 3): Füllstände beim Start und Schätzpreis – gespeichert und geteilt mit der Tour
    reise() { return tourReise; },
    setReise(r) { tourReise = r && Object.keys(r).length ? r : null; tourDirty(); },
    addNight(p) {
      // nur wenn das Ergebnis gerade aus dem Planer kommt – sonst wuerde eine alte Planer-Route die GPX ersetzen
      if (!TOURAKEL || !(window.plannerResult || line) || pts.length < 2 || pts.length >= 25) return false;
      const at = CampFilter.placeNight(pts, p);
      const np = { lat: p.lat, lon: p.lon, name: p.name || "", stop: true, ...campBudget(p, p.kind) };
      if (at.replace) pts[at.index] = { ...pts[at.index], ...np };   // Abschnitts-Modus bleibt
      else pts.splice(at.index, 0, np);
      // nicht sofort neu planen (Ticket #49): mehrere Naechte sammeln, dann einmal „Route neu planen“
      avoided.clear(); lezNote = null;
      draw(); needReplan();
      const d = $("pl-q").closest("details");
      if (d) d.open = true;
      return true;
    },
  };
  if (TOURAKEL) Object.assign(window.planner, {
    // fuer die Ueberschrift im Ergebnis (static-tourakel/reisetitel.js): Punkte der geplanten Route + eigener Name der gespeicherten Tour
    titel: () => ({ own: tourId && tourName !== autoName() ? tourName : "", pts: (naviPts || []).map((p) => ({ ...p })) }),
    // Naechte je Etappe vom Nacht-Punkt (null = nicht gesetzt); setNights schreibt sie aus dem Fahrplan zurueck
    nights: () => Aufenthalt.nightsByStage(pts),
    setNights(i, v) {
      const k = Aufenthalt.nightStops(pts)[i];
      if (k === undefined || !Number.isInteger(v) || v < 0 || v > Aufenthalt.NIGHTS_MAX) return false;
      pts[k].nights = v;
      draw();
      return true;
    },
    fixes: () => Aufenthalt.fixByStage(pts),   // 📌 fester Ankunftstag je Etappe oder null
    deps: () => Aufenthalt.depByStage(pts),
    names: () => Aufenthalt.stageNames(pts, (p) => (p.name ? PlanText.kurz(p) : "")),
    setDep(i, v) {   // v = null: wieder die Vorgabe
      const k = Aufenthalt.depStops(pts)[i];
      if (k === undefined || (v !== null && !Aufenthalt.zeitOk(v))) return false;
      if (v) pts[k].dep = v; else delete pts[k].dep;
      tourDirty();
      return true;
    },
    // Platz je Etappenziel fuers Reisebudget: Art/Gebuehr laut Karte (kind/charge/fee), eure Wahl (site) und eigener Preis (price)
    sites: () => Aufenthalt.nightStops(pts).map((k) => {
      const p = pts[k], c = (p.camp && p.camp.flags) || {};
      return { name: p.name || "", kind: p.kind || c.kind || (p.camp && p.camp.kind) || null, charge: p.charge ?? c.charge ?? "",
        fee: typeof p.fee === "boolean" ? p.fee : typeof c.fee === "boolean" ? c.fee : null, site: p.site || null, price: Number.isFinite(p.price) ? p.price : null };
    }),
    setSite(i, v) {
      const k = Aufenthalt.nightStops(pts)[i];
      if (k === undefined) return false;
      const p = pts[k];
      if ("site" in v) { if (SITES.includes(v.site)) p.site = v.site; else delete p.site; }
      if ("price" in v) { if (Number.isFinite(v.price) && v.price >= 0 && v.price <= 500) p.price = v.price; else delete p.price; }
      draw();
      return true;
    },
    points: () => pts.map((p) => ({ lat: p.lat, lon: p.lon, name: p.name || "", stop: !!p.stop, ...(p.poi ? { poi: p.poi } : {}),
      ...(PlanText.isAuto(p) ? { auto: p.auto } : {}) })),   // fuer e2e
    // Ort aus Einkaufen/Plaetze/Tankstellen/Rastplaetze als normaler Zwischenpunkt (kein Nacht-Stopp); danach „Route neu planen“ wie bei Platz-Aenderungen. false = kein Planer/voll
    addWaypoint(w) {
      if (!(window.plannerResult || line) || pts.length < 2 || pts.length >= 25) return false;
      pts.splice(CampFilter.insertIndex(pts, w), 0, { lat: w.lat, lon: w.lon, name: w.name || "", stop: false, poi: w.poi });
      draw(); needReplan();
      return true;
    },
    hasPoint: (p) => pts.some((q) => (p.osm && q.poi && q.poi.osm === p.osm) || (q.lat === p.lat && q.lon === p.lon)),
    // Aufenthalte je Etappe der zuletzt geplanten Route – Stand der Planung, nicht der ungeplanten Liste
    stays: () => (line && lastLegs && lastStayPts ? Aufenthalt.byStage(lastStayPts, lastLegs) : []),
    avoidedZones: () => [...avoided],
    lezNote: () => lezNote,
    // Laender-Karte: „ohne <Land> neu planen“; toll = {eur, chf} der jetzigen Route fuer den Vergleich
    avoidedCountries: () => avoidCC.map((c) => c.cc),
    avoidCountry(cc, name, toll) {
      if (!(window.plannerResult || line) || pts.length < 2 || planBlocked() || avoidCC.some((c) => c.cc === cc)) return false;
      const sig = tourSig();
      if (!avoidCC.length || !ccToll || ccToll.sig !== sig) ccToll = !avoidCC.length && toll ? { sig, eur: toll.eur, chf: toll.chf } : null;
      avoidCC.push({ cc, name });
      drawCC(); syncHook();
      if (tourBar) tourDirty();
      doPlan();
      return true;
    },
    toggleCountry: (cc, name) => toggleCC(cc, name),
    // Vergleich zur Route mit den Laendern: {names, km, min, toll} oder null (toll nur, solange die Tour dieselbe ist)
    countryCompare: () => (ccBase && analyzedGpx === lastGpx ? { ...ccBase, toll: ccToll && ccToll.sig === tourSig() ? ccToll : null } : null),
    // Knopf „umfahren“ im Ergebnis: Zonen dazunehmen und neu planen (nur Planer-Route)
    avoidZones(ids) {
      if (!(window.plannerResult || line) || pts.length < 2 || planBlocked()) return false;
      (ids || []).forEach((id) => avoided.add(id));
      doPlan();
      return true;
    },
    // Umfahren (0.81.0): rote Stelle der Analyse -> Umweg fuer ihren Abschnitt (/api/plan/detour), Linie gestrichelt
    async detour(spot) {
      if (!line || !varBody || !lastLegs) return { ok: false, reason: "Nur bei einer geplanten Route." };
      if (!staleHint.hidden || planBlocked()) return { ok: false, reason: "Erst die Route neu planen." };
      const legTo = PlanText.legAt(line.getLatLngs().map((p) => [p.lat, p.lng]), lastLegs, spot.lat, spot.lon);
      const gpx = lastGpx, { points, vehicle, mode, avoid_zones, avoid } = varBody;
      let r, j;
      try {
        r = await fetch("/api/plan/detour", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ points, vehicle, mode, avoid_zones, avoid, leg_to: legTo, spot: { lat: spot.lat, lon: spot.lon } }) });
        j = await r.json();
      } catch { return { ok: false, reason: "Umweg gerade nicht verfügbar." }; }
      if (!r.ok) return { ok: false, reason: j.detail || "Umweg gerade nicht verfügbar." };
      if (gpx !== lastGpx) return { ok: false, reason: "Erst die Route neu planen." };
      detourLayer.clearLayers();
      if (j.ok) L.polyline(j.coords, { color: "#f08c00", weight: 6, opacity: 0.8, dashArray: "8 8", interactive: false }).addTo(detourLayer);
      return { ...j, gpx };
    },
    applyDetour(res, title) {
      if (!res || !res.ok || !res.apply || res.gpx !== lastGpx || !staleHint.hidden || planBlocked()) return false;
      const before = pts.length, next = PlanText.applyVariant(pts, res.apply, `Umfahren: ${String(title || "Engstelle").slice(0, 40)}`);
      if (next.length > 25) return false;
      pts.splice(0, pts.length, ...next);
      const n = pts.length - before;
      varNote = `✓ Umfahren übernommen – dafür ${n === 1 ? "steht ein Zwischenpunkt" : `stehen ${n} Zwischenpunkte`} in der Liste. `
        + "So bleibt die Strecke beim Speichern und in Tourakel Navi erhalten.";
      detourLayer.clearLayers();
      line = null; draw();
      doPlan();
      return true;
    },
    clearDetour() { detourLayer.clearLayers(); },
    // nach jeder Analyse einer Planer-Route: Schalter an -> neue „no“-Zonen meiden (hoechstens 2x automatisch)
    lezAnalyzed(ids) {
      const fresh = (ids || []).filter((id) => !avoided.has(id));
      if (!lezOn || !fresh.length || autoCount >= 2 || planBlocked()) return;
      fresh.forEach((id) => avoided.add(id));
      needReplan();
    },
  });

  /* Liste ↔ Karte: Drueberfahren hebt den Punkt hervor (liegt er ausserhalb, schiebt sich die Karte hin),
     Antippen des Namens zoomt hin – wie „Klick auf einen Listeneintrag zoomt auf“ in „⚙ Karte“. */
  function hlPt(i) {
    if (i === hlIdx) return;
    const om = ptMarkers[hlIdx], old = om && om.getElement();
    if (old) old.classList.remove("pl-hl");
    if (om) om.setZIndexOffset(900);
    hlIdx = i;
    const m = ptMarkers[i];
    if (!m) return;
    const el = m.getElement();
    if (el) { el.classList.remove("pl-hl"); void el.offsetWidth; el.classList.add("pl-hl"); }   // Puls neu starten
    m.setZIndexOffset(1000);
    if (!map.getBounds().contains(m.getLatLng())) map.panTo(m.getLatLng());
  }
  function showPt(i) {
    const m = ptMarkers[i];
    if (!m) return;
    const z = window.Prefs && Prefs.zoom ? Prefs.zoom().jump : 14;
    hlIdx = -1;
    map.flyTo(m.getLatLng(), Math.max(map.getZoom(), z), { duration: 0.6 });
    map.once("moveend", () => hlPt(i));
    if (window.matchMedia("(max-width: 900px)").matches) $("map").scrollIntoView({ behavior: "smooth" });
  }
  $("pl-list").addEventListener("mouseover", (e) => {
    const li = e.target.closest("li[data-pt]");
    if (li) hlPt(+li.dataset.pt);
  });
  $("pl-list").addEventListener("mouseleave", () => hlPt(-1));
  $("pl-list").addEventListener("focusin", (e) => {
    const li = e.target.closest("li[data-pt]");
    if (li) hlPt(+li.dataset.pt);
  });

  $("pl-list").addEventListener("click", (e) => {
    const sh = e.target.closest("[data-show]");
    if (sh) { showPt(+sh.dataset.show); return; }
    const rn = e.target.closest("[data-rename]");
    if (rn) { startRename(+rn.dataset.rename); return; }
    const lg = e.target.closest("[data-leg]");
    if (lg) {
      pts[+lg.dataset.leg].mode = lg.dataset.mode;
      draw();
      needReplan();
      return;
    }
    const d = e.target.closest("[data-del]");
    if (d) { pts.splice(+d.dataset.del, 1); openRow = null; openPt = null; resetLez(); line = null; draw(); return; }
    // Tourakel: Punkt auf-/zuklappen, Etappe auf-/zuklappen, Durchfahren | Pause | Nacht
    const tg = e.target.closest("[data-tog]");
    if (tg) {
      const i = +tg.dataset.tog;
      openRow = openRow === i ? null : i;
      if (openPt !== null && openPt !== openRow) openPt = null;
      draw();
      return;
    }
    const fd = e.target.closest("[data-fold]");
    if (fd) {
      const p = pts[+fd.dataset.fold];
      if (folded.has(p)) folded.delete(p); else folded.add(p);
      if (openRow !== null && folded.has(p)) { openRow = null; openPt = null; }
      draw();
      return;
    }
    const kd = e.target.closest("[data-kind]");
    if (kd) {
      const p = pts[+kd.dataset.kind], v = kd.dataset.k;
      if (v === "night") { p.stop = true; delete p.stay; }
      else {
        if (p.stop) { delete p.night_hours; delete p.nights; delete p.fix; delete p.dep; delete p.short_ok; }
        p.stop = false;
        if (v === "pause") p.stay = p.stay || 30; else delete p.stay;
      }
      draw(); needReplan();
    }
  });
  $("pl-list").addEventListener("pointerdown", (e) => {
    const g = e.target.closest("[data-grip]");
    if (!g || e.button > 0) return;
    e.preventDefault();
    drag = { i: +g.dataset.grip };
    openRow = null; openPt = null;
    draw();
  });
  document.addEventListener("pointermove", (e) => {
    if (!drag) return;
    e.preventDefault();
    // Ziel = Punktzeile, deren Mitte dem Zeiger am naechsten liegt
    let to = drag.i, best = Infinity;
    $("pl-list").querySelectorAll("li[data-pt]:not([hidden])").forEach((r) => {
      const b = r.getBoundingClientRect(), d = Math.abs(e.clientY - (b.top + b.height / 2));
      if (d < best) { best = d; to = +r.dataset.pt; }
    });
    if (move(drag.i, to)) { drag.i = to; draw(); }
  }, { passive: false });
  const endDrag = () => {
    if (!drag) return;
    const i = drag.i;
    drag = null; draw();
    const g = $("pl-list").querySelector(`[data-grip="${i}"]`);
    if (g) g.focus({ preventScroll: true });
  };
  document.addEventListener("pointerup", endDrag);
  document.addEventListener("pointercancel", endDrag);
  $("pl-list").addEventListener("keydown", (e) => {
    const sh = e.target.closest("span[data-show]");
    if (sh && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); showPt(+sh.dataset.show); return; }
    if (sh && e.key === "F2") { e.preventDefault(); if (TOURAKEL) editName(+sh.dataset.show); else startRename(+sh.dataset.show); return; }
    const g = e.target.closest("[data-grip]");
    if (!g || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    const from = +g.dataset.grip, to = from + (e.key === "ArrowUp" ? -1 : 1);
    if (!move(from, to)) return;
    draw();
    $("pl-list").querySelector(`[data-grip="${to}"]`)?.focus();
  });
  $("pl-list").addEventListener("change", (e) => {
    const nmi = e.target.closest("[data-nmin]");   // Tourakel: Name im aufgeklappten Punkt
    if (nmi) {
      const p = pts[+nmi.dataset.nmin];
      if (p && nmi.value !== (p.name || "")) { PlanText.rename(p, nmi.value); syncNaviName(p); }
      renaming = null; draw();
      return;
    }
    const s = e.target.closest("[data-stop]");
    if (s) { const p = pts[+s.dataset.stop]; p.stop = s.checked; if (!s.checked) { delete p.night_hours; delete p.nights; delete p.fix; delete p.dep; delete p.short_ok; } draw(); needReplan(); }   // andere Etappen
    const nn = e.target.closest("[data-nn]");   // Naechte: aendert nur den Fahrplan, nicht die Route
    if (nn) {
      pts[+nn.dataset.nn].nights = +nn.value;
      draw();
      document.dispatchEvent(new CustomEvent("planner-nights"));
    }
    const nh = e.target.closest("[data-nh]");   // eigenes Tageslimit der Etappe -> neue Vorschlaege erst beim Neu-Planen
    if (nh) {
      const p = pts[+nh.dataset.nh];
      if (nh.value === "") delete p.night_hours; else p.night_hours = +nh.value;
      draw(); needReplan();
    }
    const sy = e.target.closest("[data-stay]");   // Aufenthalt: Punkt wird Halt (break) -> Route + Fahrplan neu
    if (sy) {
      const p = pts[+sy.dataset.stay], v = +sy.value;
      if (v > 0) p.stay = v; else delete p.stay;
      draw(); needReplan();
    }
  });
  $("pl-pick").addEventListener("click", () => setPick(!picking));
  $("pl-clear").addEventListener("click", () => {
    pts.length = 0; line = null; planned = false; resetLez(); $("pl-result").hidden = true; draw();
    // Tourakel: lag eine importierte Tour darunter, wird sie wieder die aktive Route (mit voller Bewertung)
    const IR = window.importRoute;
    if (TOURAKEL && IR && IR.snap() && !IR.showing()) IR.restore();
  });
  $("pl-rev").addEventListener("click", () => { pts.reverse(); pts.forEach((p) => { delete p.mode; if (p.heading != null) p.heading = (p.heading + 180) % 360; }); resetLez(); line = null; draw(); });

  // Ortssuche: Treffer schon beim Tippen, Pfeiltasten + Enter, Esc schliesst, ✕ leert.
  // Treffer antippen = als nächsten Punkt (Ziel) anhängen, „als Start“ = vorne einfügen.
  const qIn = $("pl-q"), hitBox = $("pl-hits"), sBox = $("pl-sbox");
  let hits = [], sel = -1, seq = 0, tq = 0;
  const parts = (name) => {
    const a = String(name || "").split(",").map((x) => x.trim()).filter(Boolean);
    return [a[0] || "", a.slice(1).filter((x) => !/^\d{4,5}$/.test(x)).slice(0, 3).join(", ")];
  };
  function openHits(on) {
    hitBox.hidden = !on;
    qIn.setAttribute("aria-expanded", String(on));
    sBox.classList.toggle("open", on);
  }
  function msg(text) { hits = []; sel = -1; hitBox.innerHTML = `<li class="pl-hmsg">${text}</li>`; openHits(true); }
  function renderHits() {
    if (!hits.length) { msg("Nichts gefunden – anders schreiben oder Punkt auf der Karte setzen."); return; }
    hitBox.innerHTML = hits.map((h, i) => {
      const [main, rest] = parts(h.name);
      return `<li role="option" id="pl-hit-${i}" class="pl-hit${i === sel ? " sel" : ""}${h.in_area === false ? " far" : ""}" aria-selected="${i === sel}" data-hit="${i}">
        <span class="pin" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5a2.5 2.5 0 0 1 0-5 2.5 2.5 0 0 1 0 5z"/></svg></span>
        <span class="txt"><b>${esc(main)}</b>${rest ? `<small>${esc(rest)}</small>` : ""}${h.in_area === false
          ? '<small class="far-note">außerhalb des Planungsgebiets – nur als Punkt</small>' : ""}</span>
        ${pts.length ? `<button type="button" class="as-start" data-start="${i}" title="Als Start vorne einfügen">als Start</button>` : ""}
      </li>`;
    }).join("") + `<li class="pl-hfoot">Antippen = ${pts.length ? "als nächstes Ziel anhängen" : "als Start setzen"} · ↑↓ und Enter</li>`;
    if (sel >= 0) qIn.setAttribute("aria-activedescendant", `pl-hit-${sel}`); else qIn.removeAttribute("aria-activedescendant");
    openHits(true);
  }
  function take(i, atStart) {
    const h = hits[i];
    if (!h) return;
    const name = parts(h.name)[0];
    if (atStart && pts.length) {
      if (pts.length >= 25) return;
      pts.unshift({ lat: h.lat, lon: h.lon, name, stop: false });
      pts.forEach((p) => delete p.mode);
      resetLez(); line = null; $("pl-result").hidden = true; draw();
    } else add(h.lat, h.lon, name);
    map.setView([h.lat, h.lon], Math.max(map.getZoom(), 9));
    // noch laufende Suche verwerfen: ihre Antwort oeffnete die Liste sonst wieder (ueber den Knoepfen darunter)
    seq++; clearTimeout(tq); sBox.classList.remove("busy");
    qIn.value = ""; $("pl-qclear").hidden = true; hits = []; sel = -1; openHits(false);
    qIn.focus();
  }
  async function search(now) {
    const q = qIn.value.trim();
    clearTimeout(tq);
    if (q.length < 2) { openHits(false); return; }
    if (!now) { tq = setTimeout(() => search(true), 450); return; }
    const my = ++seq;
    sBox.classList.add("busy");
    try {
      const r = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`);
      const j = await r.json();
      if (my !== seq) return;            // inzwischen weiter getippt
      if (!r.ok) throw new Error(j.detail || "Suche fehlgeschlagen");
      hits = j; sel = j.length ? 0 : -1;
      renderHits();
    } catch (err) {
      if (my === seq) msg(esc(err.message));
    } finally {
      if (my === seq) sBox.classList.remove("busy");
    }
  }
  qIn.addEventListener("input", () => { $("pl-qclear").hidden = !qIn.value; search(false); });
  qIn.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!hits.length) return;
      e.preventDefault();
      sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % hits.length;
      renderHits();
      hitBox.querySelector(".pl-hit.sel")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (!hitBox.hidden && sel >= 0 && hits.length) take(sel, false);
      else search(true);
    } else if (e.key === "Escape") {
      if (!hitBox.hidden) { e.preventDefault(); openHits(false); }
    }
  });
  qIn.addEventListener("focus", () => { if (hits.length) renderHits(); });
  $("pl-search").addEventListener("click", () => search(true));
  $("pl-qclear").addEventListener("click", () => { qIn.value = ""; $("pl-qclear").hidden = true; hits = []; openHits(false); qIn.focus(); });
  hitBox.addEventListener("mousedown", (e) => e.preventDefault());   // Fokus bleibt im Feld
  hitBox.addEventListener("click", (e) => {
    const st = e.target.closest("[data-start]");
    if (st) { take(+st.dataset.start, true); return; }
    const li = e.target.closest("[data-hit]");
    if (li) take(+li.dataset.hit, false);
  });
  hitBox.addEventListener("mousemove", (e) => {
    const li = e.target.closest("[data-hit]");
    if (li && +li.dataset.hit !== sel) { sel = +li.dataset.hit; hitBox.querySelectorAll(".pl-hit").forEach((x) => x.classList.toggle("sel", +x.dataset.hit === sel)); }
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".pl-searchwrap")) openHits(false); });

  /* Einstellung geaendert, Route schon geplant: nicht mehr von selbst neu planen – der Knopf zeigt
     „🔄 Route neu planen“ (Tourakel: „🔄 Neu planen & prüfen“) und ein Hinweis sagt es; geplant wird erst auf Knopfdruck. Ausdrueckliche Aktionen
     (Als Nacht, umfahren, Variante uebernehmen, Tour oeffnen) planen weiter sofort. */
  const staleHint = document.createElement("p");
  staleHint.className = "hint pl-stale";
  staleHint.id = "pl-stale";
  staleHint.hidden = true;
  staleHint.textContent = `Einstellung geändert – mit „${TOURAKEL ? "Neu planen & prüfen" : "Route neu planen"}“ übernehmen.`;
  ($("pl-go-sum") || $("pl-go")).after(staleHint);
  function needReplan() {
    if (planBlocked()) { replanAfter = true; return; }   // laeuft gerade (auch die erste Planung) -> danach markieren
    if (!line) return;   // noch nicht geplant: gilt ohnehin fuer die naechste Planung
    $("pl-go").classList.add("stale");
    staleHint.hidden = false;
    if (TOURAKEL) syncGo(); else $("pl-go").textContent = "🔄 Route neu planen";
    planTodo();
  }
  window.plannerNeedsReplan = () => !staleHint.hidden;

  // Hauptknopf in Tourakel an den Stand angleichen (Beschriftung und naechster Schritt: PlanForm.goButton)
  let goAct = "plan";
  function syncGo() {
    const A = window.Analysis, btn = $("pl-go");
    const b = window.PlanForm.goButton({ planning: !!planning, analysing: running(), cancelled: !!(A && A.cancelled), planned, line: !!line,
      stale: !staleHint.hidden, tooLong, checked: analyzedGpx === null ? "none" : analyzedGpx === lastGpx ? "same" : "other" });
    goAct = b.act;
    btn.textContent = b.text;
    btn.disabled = !!b.wait || (b.act === "plan" && pts.length < 2);
    btn.classList.toggle("running", !!b.stop);
    btn.classList.toggle("done", !!b.done);
    $("pl-only").disabled = planBlocked();
  }
  $("pl-go").addEventListener("click", () => {
    if (!TOURAKEL) { doPlan(); return; }
    if (goAct.startsWith("stop") && performance.now() - goAt < 600) return;   // Doppelklick bricht nicht gleich wieder ab
    if (goAct === "stop-plan") { planning.cancelled = true; planning.abort(); return; }
    if (goAct === "stop-check") { window.Analysis.cancel(); return; }
    goAt = performance.now();
    if (goAct === "check") startCheck(); else doPlan(true);
  });
  if (TOURAKEL) $("pl-only").addEventListener("click", () => { if (!planBlocked()) doPlan(); });

  // Anfrage an /api/plan zum jetzigen Stand – zugleich der Schluessel, ob eine gespeicherte Route noch passt
  function planBody() {
    const nm = (p) => (p.name ? p.name.split(",")[0] : "");
    const a = nm(pts[0]), b = nm(pts[pts.length - 1]);
    return { points: pts.map(({ camp, poi, kind, charge, fee, site, price, dep, short_ok, ...q }) => q), mode: $("pl-mode").value, vehicle: vehOut(),
      name: a && b ? `${a} – ${b}` : a ? `Ab ${a}` : b ? `Nach ${b}` : "Geplante Route",
      ...(preferSel ? { prefer: preferSel.value } : {}),
      ...(TOURAKEL && avoided.size ? { avoid_zones: [...avoided] } : {}), ...avoidBody(),
      ...nightsBody() };
  }
  // check (nur Tourakel): nach gelungener Planung gleich pruefen. saved: mit der Tour gespeicherte Route ({plan, saved, newer_maps}) –
  // wird gezeigt, ohne den Server rechnen zu lassen (0.93.0)
  async function doPlan(check = false, saved = null) {
    const btn = $("pl-go"), err = $("pl-err");
    if (!TOURAKEL && btn.disabled) return;   // wie ein Klick auf den gesperrten Knopf
    if (TOURAKEL && pts.length < 2) return;
    const ctl = new AbortController(), sig = TOURAKEL ? tourSig() : "";
    if (TOURAKEL) { if (planning) planning.abort(); planning = ctl; }   // z. B. Tour geoeffnet: die neue Planung gilt
    if (TOURAKEL && (varCtl || varLater)) clearVariants();   // Alternativen zur alten Planung nicht weitersuchen
    let ok = false;
    btn.classList.remove("stale"); staleHint.hidden = true; replanAfter = false;
    err.hidden = true;
    if (TOURAKEL) { syncGo(); planTodo(); }
    else btn.disabled = true;
    // mit „Route bevorzugen“ rechnet der Server je Abschnitt Varianten – das dauert (0.70.0)
    if (!TOURAKEL) btn.textContent = preferSel && (preferSel.value !== "std" || pts.some((p) => p.prefer && p.prefer !== "std"))
      ? "plane – suche die bevorzugte Strecke …" : "plane …";
    autoCount = autoNext ? autoCount + 1 : 0; autoNext = false;
    try {
      const reqBody = planBody(), name = reqBody.name;
      const { ok: good, j } = saved ? { ok: true, j: saved.plan } : await PlanText.postJson("/api/plan", reqBody, { signal: ctl.signal });
      if (TOURAKEL && planning !== ctl) return;   // abgeloest
      if (!good) throw new Error(j.detail || "Planung fehlgeschlagen");
      if (TOURAKEL && tourSig() !== sig) {   // Punkte waehrenddessen geaendert: die Antwort passt nicht mehr
        if (pts.length < 2) return;
        throw new Error("Die Punkte haben sich während des Planens geändert – bitte neu planen.");
      }
      if (j.points) {   // „Route bevorzugen“ (0.70.0): der Server hat Zwischenpunkte gesetzt oder entfernt
        pts.splice(0, pts.length, ...PlanText.mergeAuto(pts, j.points));
        reqBody.points = pts.map(({ camp, poi, kind, charge, fee, site, price, dep, short_ok, ...q }) => q);
      }
      routeKey = JSON.stringify(reqBody); routePlan = j;
      savedNote(saved);
      if (j.prefer_notes && j.prefer_notes.length) varNote = j.prefer_notes.join(" · ");
      lastGpx = j.gpx; lastName = name.replace(/[^\wäöüÄÖÜß -]+/g, "").trim().replace(/\s+/g, "-") || "geplante-route";
      const ll = [];
      new DOMParser().parseFromString(j.gpx, "application/xml").querySelectorAll("trkpt")
        .forEach((p) => ll.push([+p.getAttribute("lat"), +p.getAttribute("lon")]));
      line = L.polyline(ll, { color: "#7048e8", weight: 4, opacity: 0.55, interactive: false });
      planned = true;
      lineStyle();
      draw();
      if (ll.length) map.fitBounds(line.getBounds().pad(0.08));
      ccBase = TOURAKEL && j.country_base ? { names: j.countries_avoided.map((cc) => (avoidCC.find((c) => c.cc === cc) || { name: cc }).name),
        km: j.km - j.country_base.km, min: j.minutes - j.country_base.minutes } : null;
      $("pl-sum").textContent = `${j.km.toLocaleString("de-DE")} km · ${hm(j.minutes)} reine Fahrzeit`
        + (j.stages.length > 1 ? ` · ${j.stages.length} Etappen` : "")
        // Aufenthalte an Zwischenpunkten – auch bei einer Etappe sichtbar (der Fahrplan kommt erst bei Reisen)
        + (TOURAKEL && stayTotal() ? ` · dazu ⏱ ${Aufenthalt.fmt(stayTotal())} Aufenthalt` : "")
        + (TOURAKEL ? ` · geplant als ${j.costing === "truck" ? (veh.trailer ? "Gespann" : "Lkw (über 3,5 t)") : "Pkw"} mit ${String(veh.height).replace(".", ",")} m Höhe` : "")
        + (j.note ? ` · ${j.note}` : "")
        + (TOURAKEL && avoided.size && !/nicht möglich/.test(j.lez_note || "") ? ` · ${avoided.size} Umweltzone${avoided.size > 1 ? "n" : ""} gemieden` : "")
        + (TOURAKEL && j.lez_note ? ` · ${j.lez_note}` : "")
        + (TOURAKEL && j.avoid_note ? ` · ${j.avoid_note}` : "")
        + (TOURAKEL && j.country_note ? ` · ${j.country_note}` : "")
        + (ccBase ? ` · ${PlanText.countryDiff(ccBase)}` : "")
        + (TOURAKEL && j.has_ferry && !avoidFerry ? " · mit Fähre" : "");
      lezNote = TOURAKEL ? j.lez_note || null : null;
      naviPts = tourStops();
      lastLegs = j.legs || null;
      lastStayPts = pts.map((p) => ({ stop: !!p.stop, stay: p.stay || 0, name: PlanText.stopName(p) }));
      naviName = name;
      naviMode = $("pl-mode").value;
      naviPrefer = preferSel ? preferSel.value : "std";
      if ($("pl-navi-st")) { $("pl-navi-st").textContent = ""; $("pl-navi-st").removeAttribute("data-state"); }
      $("pl-result").hidden = false;
      setPick(false);
      showShort(j.stages);
      showEven(j.stages);
      showNights(j.night_hints);
      showZeit();
      if (j.too_long) {   // Analyse nimmt je Strecke/Etappe hoechstens max_km – GPX gibt es trotzdem
        err.textContent = TOURAKEL ? `Eine Etappe ist länger als ${j.max_km} km – setzt „Nacht“ an Zwischenpunkten${
          j.night_hints && j.night_hints.items.length ? " (Vorschläge unten)" : ""}, dann wird sie geprüft. Die GPX lässt sich trotzdem schon herunterladen.`
          : `Die Route ist länger als ${j.max_km} km – zum Bewerten bitte in Teilen planen. Die GPX lässt sich trotzdem herunterladen.`;
        err.hidden = false;
      }
      tooLong = !!j.too_long;
      maxKm = j.max_km || maxKm;
      analyzeState();
      anaNote("");
      if (storedPending) { const sp = storedPending; storedPending = null; useStored(sp); }
      // erst pruefen, dann Alternativen suchen: beides zugleich bremst den Server (0.91.1)
      if (saved) offerVariants(reqBody);
      else if (TOURAKEL && check && !tooLong) holdVariants(reqBody); else if (TOURAKEL) loadVariants(reqBody);
      if (tourId && !tourDirtyFlag && !saved) storeRoute();
      ok = true;
    } catch (e) {
      if (TOURAKEL && planning !== ctl) return;   // abgeloest
      err.textContent = ctl.cancelled ? "Planen abgebrochen." : e.message; err.hidden = false;
    } finally {
      if (!TOURAKEL) {
        btn.disabled = pts.length < 2; btn.textContent = "Route planen";
        if (replanAfter) { replanAfter = false; needReplan(); }
      } else if (planning === ctl) {
        planning = null;
        // nicht geklappt: eine aeltere Linie passt nicht mehr sicher zu Punkten und Einstellungen
        if (replanAfter || !ok) { replanAfter = false; needReplan(); }
        else if (check) startCheck();
        analyzeState();
        lateVariants();   // Pruefung nicht gestartet
      }
    }
  }

  /* Alternativrouten (nur Tourakel): nach dem Planen bis zu 3 Varianten (Valhalla-Alternativen bei
     Start -> Ziel, dazu „ohne/mit Autobahn“) als Liste und graue Linien. Antippen uebernimmt die Variante in die Planung –
     eine Valhalla-Alternative als Zwischenpunkt an der Stelle groesster Abweichung, damit Speichern und Tourakel Navi genau
     sie fahren – und plant neu. */
  varLayer = L.layerGroup().addTo(map);
  const detourLayer = L.layerGroup().addTo(map);   // Umfahren (0.81.0): vorgeschlagener Umweg einer roten Stelle
  // Faerbung „Etappen“: die grauen Baender liegen breit auf Hin- und Rueckweg – dort ausblenden (Ticket #49), Liste bleibt
  function syncVarLayer() {
    const off = TOURAKEL && $("layer") && $("layer").value === "stage";
    if (off) map.removeLayer(varLayer); else if (!map.hasLayer(varLayer)) varLayer.addTo(map);
  }
  if (TOURAKEL && $("layer")) $("layer").addEventListener("change", syncVarLayer);
  syncVarLayer();
  function clearVariants() {
    varSeq++;
    if (varCtl) { varCtl.abort(); varCtl = null; }
    varLater = null;
    if (varLayer) varLayer.clearLayers();
    const box = $("pl-variants");
    if (box) { box.hidden = true; box.innerHTML = ""; }
  }
  const signed = (n, unit) => `${n > 0 ? "+" : n < 0 ? "−" : "±"}${Math.abs(n).toLocaleString("de-DE")} ${unit}`;
  /* Varianten (seit 0.67.0 je Abschnitt, Ticket #85): Reise mit mehreren Abschnitten (Nacht, Aufenthalt) -> erst ein
     Ueberblick (aktuell, ohne/mit Autobahn fuer alles) und je Abschnitt ein Knopf; die Strecken eines Abschnitts holt
     erst der Tipp darauf (jede kostet den Routenplaner einige Sekunden). Start -> Ziel: gleich die Strecken. */
  let varBody = null;
  function holdVariants(body) {
    varLater = body;
    const box = $("pl-variants");
    if (!box) return;
    varLayer.clearLayers();
    box.hidden = false;
    box.innerHTML = `${varNote ? `<p class="hint pl-var-note">${esc(varNote)}</p>` : ""}<span class="hint">Alternativen folgen nach der Prüfung.</span>`;
  }
  // gespeicherte Route geoeffnet: Alternativen rechnet der Server erst auf Wunsch
  function offerVariants(body) {
    const box = $("pl-variants");
    if (!box) return;
    varLayer.clearLayers();
    box.hidden = false;
    box.innerHTML = `${varNote ? `<p class="hint pl-var-note">${esc(varNote)}</p>` : ""}<button type="button" class="ghost small" data-var-load>Alternativen suchen</button>`;
    box.querySelector("[data-var-load]").addEventListener("click", () => { if (!planBlocked()) loadVariants(body); });
  }
  function lateVariants() {
    if (!varLater || planning || running()) return;
    const body = varLater;
    varLater = null;
    loadVariants(body);
  }
  let secsOpen = false;   // Liste der Abschnitte beim naechsten Anzeigen offen?
  async function loadVariants(body, section = null, more = false) {
    const box = $("pl-variants");
    if (!box) return;
    if (varCtl) varCtl.abort();
    varLater = null;
    const ctl = new AbortController();
    varCtl = ctl;
    const my = ++varSeq, note = section === null && !more ? varNote : "";
    if (section === null && !more) { varNote = ""; varBody = body; }
    varLayer.clearLayers();
    box.hidden = false;
    const head0 = note ? `<p class="hint pl-var-note">${esc(note)}</p>` : "";
    box.innerHTML = `${head0}<span class="hint">${more ? "Suche Strecken für alle Abschnitte – bei langen Reisen dauert das bis zu einer Minute …"
      : section === null ? "Suche Alternativen …" : "Suche andere Strecken für diesen Abschnitt – das dauert einige Sekunden …"}</span>`;
    try {
      const { ok, j } = await PlanText.postJson("/api/plan/variants",
        section !== null ? { ...body, section } : more ? { ...body, more: true } : body, { signal: ctl.signal });
      if (my !== varSeq) return;
      if (!ok) throw Object.assign(new Error(j.detail || ""), { user: true });
      const vs = j.variants || [], base = vs[0], secs = j.sections || [];
      const many = secs.length > 1, sec = j.section;
      const hasTank = !window.Kraftstoff || !!window.Kraftstoff.kind(vehOut());   // Gas/Elektro: Liter und Euro waeren Unsinn
      // Sprit geschaetzt (0.68.0, Ticket #85 Stufe 2): aus Profilverbrauch, Tempo und Hoehenmetern
      const fuel = (v) => (v.liters != null && hasTank ? ` · ≈ ${v.liters.toLocaleString("de-DE")} l${v.eur != null ? ` (${v.eur.toLocaleString("de-DE")} €)` : ""}` : "");
      const info = (v) => `${v.km.toLocaleString("de-DE")} km · ${hm(v.minutes)}${fuel(v)}`;
      // Zeit ab 60 min als Stunden wie die Fahrzeit daneben: „+10:54 h“ statt „+654 min“
      const diff = (v) => ` <span class="hint">(${signed(Math.round(v.km - base.km), "km")}, ${PlanText.signedTime(v.minutes - base.minutes)})</span>`;
      const tipOf = { Spritsparend: "deutlich weniger Sprit als jede andere Strecke hier (geschätzt)",
        Ausgewogen: "Sprit und Fahrzeit zusammen am günstigsten – eine Stunde zählt 15 €",
        "Anderer Rückweg": "die schnellste Strecke, die kaum fährt, was die Reise vorher schon gefahren ist" };
      // ganze Reise aus mehreren Abschnitten (0.69.0): sagen, welche Abschnitte sich aendern
      const changes = (v) => (v.changes && v.changes.length ? ` <span class="hint">– ändert ${v.changes.map(esc).join(", ")}</span>` : "");
      const tags = (v) => (v.tags || []).map((x) => `<span class="pl-var-tag"${tipOf[x] ? ` title="${esc(tipOf[x])}"` : ""}>${esc(x)}</span>`).join("");
      const secName = (s) => `${esc(s.from)} → ${esc(s.to)}`;
      const cur = many && sec !== null ? secs[sec] : null;   // nur bei mehreren Abschnitten „für A → B“
      let html = head0;
      if (many && sec === null) {
        // zugeklappt (1.5.0): bei langen Reisen ist die Liste laenger als alles andere; offen bleibt sie nach „‹ alle Abschnitte“
        html += `<details class="pl-secs"${secsOpen ? " open" : ""}><summary><b>Andere Strecke für einen Abschnitt</b> <span class="hint">– ${secs.length} Abschnitte</span></summary>`
          + `<p class="hint">Abschnitt antippen: Tourakel sucht dafür andere Strecken. Eure Planung ändert sich erst, wenn ihr eine davon auswählt.</p><div class="pl-var-list">`
          + secs.map((s, i) => `<button type="button" class="pl-var pl-sec" data-sec="${i}"><b>${secName(s)}</b> ${info(s)}</button>`).join("") + "</div></details>";
        secsOpen = false;
      } else if (many) {
        html += `<button type="button" class="linkbtn" data-sec-back>‹ alle Abschnitte</button> <b>${secName(secs[sec])}</b>`;
        // eigene Vorliebe fuer diesen Abschnitt (0.70.0) – sitzt am Endpunkt wie die Autobahn-Einstellung
        const end = pts[secs[sec].b], own = end && end.prefer ? end.prefer : "";
        html += ` <label class="pl-sec-pref">bevorzugen <select data-sec-prefer>`
          + [["", "wie die Reise"], ...PlanText.PREFERS.map((k) => [k, PlanText.PREFER_LABEL[k]])]
            .map(([k, t]) => `<option value="${k}"${k === own ? " selected" : ""}>${esc(t)}</option>`).join("") + "</select></label>";
      }
      if (vs.length < 2) {
        html += `<p class="hint">${sec === null ? "Keine Alternative für die ganze Reise." : "Für diesen Abschnitt gibt es keine sinnvolle andere Strecke."}</p>`;
      } else {
        html += `<div class="pl-var-head"><b>${many && sec === null ? "Ganze Reise" : "Varianten"}</b> <span class="hint">– antippen zum Übernehmen</span></div><div class="pl-var-list">`
          + vs.map((v, i) => `<button type="button" class="pl-var${i ? "" : " on"}" data-var="${i}" aria-pressed="${!i}"${i ? "" : " disabled"}>`
            + `<b>${esc(v.label)}</b> ${info(v)}${i ? diff(v) : ""}${tags(v)}${changes(v)}</button>`).join("") + "</div>";
        if (hasTank && vs.some((v) => v.liters != null))
          html += `<p class="hint">Sprit geschätzt aus eurem Verbrauch im Fahrzeugprofil, dem Tempo und den Höhenmetern der Strecke – ±10 %, zum Vergleichen.</p>`;
        if (vs.some((v) => v.apply && (v.apply.order || v.apply.parts)))
          html += `<p class="hint">Andere Strecken führen eher über kleinere Straßen: Engstellen prüft erst die Analyse.</p>`;
      }
      if (many && sec === null && !j.more)   // Ticket #85: kuerzeste/ausgewogene Strecke auch fuer die ganze Reise (0.69.0)
        html += `<p><button type="button" class="linkbtn" data-more>🔍 Mehr Strecken für die ganze Reise suchen</button></p>`
          + `<p class="hint">Sucht die kürzeste, sparsamste und ausgewogene Strecke über alle Abschnitte und einen Rückweg abseits vom Hinweg – bei langen Reisen dauert das bis zu einer Minute. Andere Strecken für einen einzelnen Abschnitt findet ihr oben.</p>`;
      box.innerHTML = html;
      vs.slice(1).forEach((v) => L.polyline(v.coords, { color: "#868e96", weight: 6, opacity: 0.55, dashArray: "8 8" })
        .bindTooltip(`${esc(v.label)}${sec !== null && many ? ` (${secName(secs[sec])})` : ""}: ${info(v)} – antippen zum Übernehmen`, { sticky: true })
        .on("click", () => chooseVariant(v, cur)).addTo(varLayer));
      box.querySelectorAll("[data-var]").forEach((b) => b.addEventListener("click", () => chooseVariant(vs[+b.dataset.var], cur)));
      box.querySelectorAll("[data-var]").forEach((b) => {   // Linie beim Zeigen hervorheben
        const k = +b.dataset.var - 1;
        // Faerbung „Etappen“ blendet die Linien aus (Ticket #49) – beim Zeigen dann nur diese eine einblenden (0.70.2)
        const show = () => {
          const l = varLayer.getLayers()[k];
          if (!l) return;
          l.setStyle({ color: "#e8590c", opacity: 0.9 });
          if (!map.hasLayer(varLayer)) l.addTo(map);
        };
        const hide = () => {
          const l = varLayer.getLayers()[k];
          if (!l) return;
          l.setStyle({ color: "#868e96", opacity: 0.55 });
          if (!map.hasLayer(varLayer)) map.removeLayer(l);
        };
        b.addEventListener("mouseenter", show);
        b.addEventListener("mouseleave", hide);
        b.addEventListener("focus", show);   // auch per Tastatur
        b.addEventListener("blur", hide);
      });
      box.querySelectorAll("[data-sec]").forEach((b) => b.addEventListener("click", () => loadVariants(varBody, +b.dataset.sec)));
      const back = box.querySelector("[data-sec-back]");
      if (back) back.addEventListener("click", () => { secsOpen = section !== null; loadVariants(varBody); });
      const secPref = box.querySelector("[data-sec-prefer]");
      if (secPref) secPref.addEventListener("change", () => {
        const end = pts[secs[sec].b];
        if (!end || planBlocked()) return;
        if (secPref.value) end.prefer = secPref.value; else delete end.prefer;
        varNote = `${secName(secs[sec])}: ${secPref.value ? `bevorzugt ${PlanText.PREFER_LABEL[secPref.value]}` : "wie die Reise"} – neu geplant.`;
        draw();
        doPlan();
      });
      const moreBtn = box.querySelector("[data-more]");
      if (moreBtn) moreBtn.addEventListener("click", () => loadVariants(varBody, null, true));
    } catch (e) {
      if (my === varSeq) box.innerHTML = `${head0}<span class="hint">${esc((e && e.user && e.message) || "Alternativen gerade nicht verfügbar.")}</span>`
        + (section !== null || more ? ` <button type="button" class="linkbtn" data-sec-back>‹ alle Abschnitte</button>` : "");
      const back = box.querySelector("[data-sec-back]");
      if (back) back.addEventListener("click", () => { secsOpen = section !== null; loadVariants(varBody); });
    } finally {
      if (varCtl === ctl) varCtl = null;
    }
  }
  function chooseVariant(v, sec) {
    if (!v || !v.apply || planBlocked()) return;
    const where = sec ? ` für ${sec.from} → ${sec.to}` : "";
    if (v.apply.parts) {
      const before = pts.length, next = PlanText.applyVariant(pts, v.apply, v.label);
      pts.splice(0, pts.length, ...next);
      const n = pts.length - before;
      varNote = `✓ ${v.label} übernommen${v.changes && v.changes.length ? ` (${v.changes.join(", ")})` : ""}`
        + (n > 0 ? ` – dafür ${n === 1 ? "steht ein Zwischenpunkt" : `stehen ${n} Zwischenpunkte`} in der Liste.` : ".");
    } else if (v.apply.section && v.apply.order) {
      const before = pts.length, next = PlanText.applyVariant(pts, v.apply, v.label);
      pts.splice(0, pts.length, ...next);
      const n = pts.length - before;
      varNote = `✓ ${v.label}${where} übernommen – dafür ${n === 1 ? "steht ein Zwischenpunkt" : `stehen ${n} Zwischenpunkte`} in der Liste. `
        + "So bleibt die Strecke beim Speichern und in Tourakel Navi erhalten. Die anderen Abschnitte bleiben, wie sie waren.";
    } else if (v.apply.section && v.apply.mode) {
      pts.splice(0, pts.length, ...PlanText.applyVariant(pts, v.apply, v.label));
      varNote = `✓ ${v.label}${where} übernommen.`;
    } else if (v.apply.mode) {
      $("pl-mode").value = v.apply.mode;
      pts.forEach((p) => delete p.mode);   // gilt fuer alle Abschnitte
      varNote = `✓ ${v.label} übernommen (alle Abschnitte).`;
    } else return;
    line = null; draw();   // gemiedene Umweltzonen bleiben (kein resetLez)
    doPlan();
  }

  // Grosser Knopf: Analyse erst auf Wunsch. Erst „starten“, nach jeder Aenderung der Route „aktualisieren“.
  let tooLong = false;
  const anaBtn = $("pl-analyze");
  let prevAnalyzed = null;
  function analyzeState() {
    if (TOURAKEL) { syncGo(); lineStyle(); planTodo(); return; }
    if (!anaBtn) return;
    anaBtn.hidden = !lastGpx || tooLong;
    const A = window.Analysis;
    anaBtn.classList.toggle("running", !!(A && A.running));
    if (A && A.running) {   // waehrend eine Analyse laeuft: nicht nochmal starten, nur abbrechen
      anaBtn.classList.remove("done");
      anaBtn.disabled = A.cancelled;
      anaBtn.textContent = A.cancelled ? "wird abgebrochen …" : "✕ Laufende Analyse abbrechen";
      anaBtn.title = "Erst abbrechen, dann mit dem aktuellen Stand neu starten.";
      return;
    }
    anaBtn.disabled = false;
    const fresh = analyzedGpx !== null && analyzedGpx === lastGpx;
    anaBtn.classList.toggle("done", fresh);
    anaBtn.textContent = analyzedGpx === null ? "▶ Analyse starten"
      : fresh ? "✓ Analyse ist aktuell – nochmal prüfen" : "🔄 Analyse aktualisieren";
    anaBtn.title = analyzedGpx !== null && !fresh ? "Die Route hat sich seit der letzten Analyse geändert." : "";
    lineStyle();
    planTodo();
  }

  /* Planung und Analyse auf einer Karte (Tourakel): Die dicke farbige Linie ist die zuletzt GEPRUEFTE Strecke, die
     lila Linie die aktuelle Planung. Passen sie zusammen, verschwindet Lila (sonst Mischfarben). Weichen sie ab,
     wird Lila gestrichelt und deckend, und ein Kasten auf der Karte sagt, was noch zu tun ist – mit Knopf. */
  // Karte zeigt gerade eine andere Analyse als die Planung? Auch waehrend die neue noch laeuft (Ticket #49):
  // bis sie fertig ist, steht die vorige (prevAnalyzed) auf der Karte
  const running = () => !!(window.Analysis && window.Analysis.running);
  const oldOnMap = () => running() && prevAnalyzed !== null && prevAnalyzed !== lastGpx;
  function planStale() { return !!line && ((analyzedGpx !== null && analyzedGpx !== lastGpx) || oldOnMap()); }
  function lineStyle() {
    if (!TOURAKEL || !line) return;
    const fresh = analyzedGpx !== null && analyzedGpx === lastGpx && !(window.Analysis && window.Analysis.running);
    line.setStyle(fresh ? { opacity: 0 } : planStale() ? { opacity: 0.95, weight: 4, dashArray: "10 7" } : { opacity: 0.55, weight: 4, dashArray: null });
  }
  const todo = TOURAKEL ? L.control({ position: "topright" }) : null;
  if (todo) {
    todo.onAdd = () => {
      todoBox = L.DomUtil.create("div", "plan-todo");
      todoBox.hidden = true;
      L.DomEvent.disableClickPropagation(todoBox);
      L.DomEvent.disableScrollPropagation(todoBox);
      todoBox.addEventListener("click", (e) => {
        const b = e.target.closest("[data-todo]");
        if (!b) return;
        if (b.dataset.todo === "plan") { if (!planBlocked()) doPlan(true); }
        else if (b.dataset.todo === "split") $("pl-list").scrollIntoView({ behavior: "smooth", block: "center" });
        else startCheck();
      });
      return todoBox;
    };
    todo.addTo(map);
  }
  // Schritte, die zwischen Planung und angezeigter Analyse noch fehlen (null = nichts zu tun)
  function todoState() {
    if (pts.length < 2) return null;
    const shown = analyzedGpx !== null;
    if (planning) return null;   // laeuft gerade – der Hauptknopf zeigt es
    if (running()) {
      return oldOnMap() ? { step: "wait", text: "⏳ Prüfung läuft. Bis sie fertig ist, zeigt die Karte die vorige Route – lila gestrichelt ist eure aktuelle Planung." } : null;
    }
    if (!line || !staleHint.hidden) {
      if (!line && !shown) return null;   // noch nie geplant: der Planer selbst fuehrt
      return { step: "plan", text: shown ? "Planung geändert – die Karte zeigt noch die alte Route."
        : "Planung geändert." };
    }
    if (tooLong) {   // so nicht pruefbar – gerade dann muss die Karte erklaeren, was Lila ist
      return { step: "split", text: `Eine Etappe ist länger als ${maxKm.toLocaleString("de-DE")} km und lässt sich so nicht prüfen.`
        + (shown ? " Die farbige Linie ist die alte Analyse, lila gestrichelt eure aktuelle Planung." : " Lila ist eure Planung, noch ungeprüft."),
        next: "„Nacht“ an einem Zwischenpunkt setzen oder einen 🌙-Vorschlag übernehmen, dann neu planen." };
    }
    if (analyzedGpx === lastGpx) return null;
    return shown
      ? { step: "ana", text: "Die farbige Linie ist die alte Analyse, lila gestrichelt eure aktuelle Planung." }
      : { step: "ana", text: "Route geplant, aber noch nicht geprüft (Engstellen, Steigungen, Tanken)." };
  }
  function planTodo() {
    if (!todoBox) return;
    const t = todoState();
    todoBox.hidden = !t;
    if (!t) { todoBox.innerHTML = ""; return; }
    const btn = t.step === "plan" ? "🔄 Neu planen & prüfen" : t.step === "split" ? "Zu den Punkten" : analyzedGpx === null ? "▶ Jetzt prüfen" : "🔄 Neu prüfen";
    todoBox.innerHTML = `<b>${t.step === "wait" ? "Einen Moment" : "Noch zu tun"}</b><span>${esc(t.text)}</span>`
      + (t.step === "wait" ? "" : `<button type="button" class="primary small" data-todo="${t.step}">${btn}</button>`)
      + (t.next ? `<span class="muted small">${esc(t.next)}</span>` : "");
  }
  document.addEventListener("analysis-state", () => {
    const A = window.Analysis;
    if (TOURAKEL) {
      if (A && !A.running && checking !== null) {   // ohne Ergebnis zu Ende (Abbruch, Fehler): gilt als nicht geprueft
        checking = null;
        analyzedGpx = prevAnalyzed;
        anaNote(A.lastCancelled ? "Prüfung abgebrochen." : `⚠ Prüfung nicht fertig: ${$("error").textContent || "bitte nochmal versuchen."}`);
      }
    } else if (A && !A.running && A.lastCancelled) analyzedGpx = prevAnalyzed;   // abgebrochen: gilt als nicht geprueft
    analyzeState();
    if (TOURAKEL) lateVariants();
  });
  if (anaBtn) anaBtn.addEventListener("click", () => {
    if (window.Analysis && window.Analysis.running) { window.Analysis.cancel(); return; }
    if (!lastGpx || tooLong) return;
    prevAnalyzed = analyzedGpx;
    analyzedGpx = lastGpx;
    analyzeState();
    uploadFile(new File([lastGpx], `${lastName}.gpx`, { type: "application/gpx+xml" }));
    window.plannerResult = true;   // „Als Uebernachtung uebernehmen“ darf diese Route aendern
  });
  // Tourakel: die geplante Route pruefen (Hauptknopf, Kasten „Noch zu tun“)
  function startCheck() {
    if (running() || planning || !line || !lastGpx || tooLong) return;
    prevAnalyzed = analyzedGpx;
    analyzedGpx = checking = lastGpx;
    anaNote("");
    uploadFile(new File([lastGpx], `${lastName}.gpx`, { type: "application/gpx+xml" }));
    window.plannerResult = true;   // „Als Uebernachtung uebernehmen“ darf diese Route aendern
    analyzeState();
  }
  // Tourakel Navi: geplante Reise ans Handy schicken – der Server baut daraus das Offline-Paket
  // naviId: einmal geschickte Reise wird beim erneuten Schicken AKTUALISIERT (kein zweites 4-GB-Paket)
  let naviPts = null, naviName = "", naviMode = "fast", naviPrefer = "std", naviId = null, naviTimer = null;
  const naviBtn = $("pl-navi");
  if (naviBtn) naviBtn.addEventListener("click", async () => {
    if (!naviPts) return;
    const st = $("pl-navi-st");
    naviBtn.disabled = true; st.textContent = "wird geschickt …";
    try {
      const r = await fetch("/api/trips", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: naviId, name: naviName, vehicle: vehOut(), mode: naviMode, prefer: naviPrefer, stops: naviPts, ...avoidBody(),
          pause: tourPause || undefined }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || "Schicken fehlgeschlagen");
      naviId = j.trip.id;
      const id = naviId;
      if (TOURAKEL && !tourId) { tourId = id; $("pl-tname").value = j.trip.name; }
      naviBtn.textContent = "📱 Reise im Navi aktualisieren";
      // Balken + Schritte (static-tourakel/navistatus.js) statt Textzeile; ohne das Skript wie bisher Text
      const NS = window.NaviStatus;
      const show = (p) => {
        if (NS) NS.render(st, p, { onRetry: () => naviBtn.click() });
        else if (p.state === "ready") st.textContent = `✓ Paket fertig (${(p.size / 1e9).toLocaleString("de-DE", { maximumFractionDigits: 1 })} GB) – in Tourakel Navi unter „Meine Reisen“ laden.`;
        else if (p.state === "error") st.textContent = `Paket fehlgeschlagen: ${p.msg}`;
        else st.textContent = `Paket wird gebaut: ${p.msg || "wartet"} (${p.progress || 0} %)`;
      };
      if (NS && j.package) show(j.package);
      else st.textContent = "An Tourakel Navi geschickt – Paket wird gebaut (2–5 Min.). In der App unter „Meine Reisen“.";
      if (j.hint) st.append(Object.assign(document.createElement("div"), { className: "ns-sub", textContent: j.hint }));
      if (j.package && j.package.state === "none") { clearInterval(naviTimer); return; }   // kein Bau (z. B. nicht freigeschaltet): Hinweis stehen lassen
      clearInterval(naviTimer);
      naviTimer = setInterval(async () => {
        const s = await fetch(`/api/trips/${id}`).then((x) => x.json()).catch(() => null);
        if (!s) return;
        const p = s.package;
        show(p);
        if (p.state === "ready" || p.state === "error" || p.state === "none") clearInterval(naviTimer);
      }, 5000);
    } catch (e) {
      st.textContent = e.message;
    } finally {
      naviBtn.disabled = false;
    }
  });
  // Ride, nach dem Planen: Umschalter fuer die Streckenart direkt im Ergebnis, Optionen wie im Auswahlfeld.
  // Tourakel hat dafuer die Schalter in der Planungsmaske (0.90.0).
  const sw = document.createElement("div");
  sw.className = "pl-switch";
  sw.setAttribute("role", "group");
  sw.setAttribute("aria-label", "Streckenart");
  [...$("pl-mode").options].forEach((o) => {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.mode = o.value;
    b.textContent = o.text.replace(/ \(.*\)/, "");
    b.addEventListener("click", () => {
      const mixed = pts.some((p, i) => i > 0 && p.mode && p.mode !== $("pl-mode").value);
      if (($("pl-mode").value === o.value && !mixed) || planBlocked()) return;
      $("pl-mode").value = o.value;
      pts.forEach((p) => delete p.mode);   // gilt fuer alle Abschnitte
      draw();
      needReplan();
    });
    sw.appendChild(b);
  });
  const mixedTag = document.createElement("span");
  mixedTag.className = "mixed";
  mixedTag.textContent = "gemischt";
  sw.appendChild(mixedTag);
  // Alle Abschnitte auf einmal umschalten (gemischt -> mit); das versteckte #pl-mode haelt den Stand (Speichern, Planen)
  function abState() { return AB.state(pts.slice(1).map((_p, k) => legMode(k + 1)), $("pl-mode").value); }
  function setAll() {
    $("pl-mode").value = AB.nextAll(abState());
    pts.forEach((p) => delete p.mode);   // gilt fuer alle Abschnitte
    draw();
  }
  if (preferSel) preferSel.addEventListener("change", needReplan);
  // Tourakel (0.90.0): alle Schalter stehen in der Planungsmaske und gelten schon vor dem Planen – data-state „on“ = erlaubt
  const abTop = TOURAKEL && $("pl-ab");
  if (abTop) {
    abTop.innerHTML = `${AB.pic()}<span>Autobahn</span><b class="ab-txt"></b>`;
    abTop.addEventListener("click", () => {
      setAll();
      needReplan();
    });
  }
  // Umweltzonen meiden, Standard aus. An: Zonen, in die das Fahrzeug laut Urteil nicht darf (aus der letzten Analyse),
  // werden gemieden; aus: alles wieder erlaubt. Vor der ersten Analyse merkt sich der Schalter nur den Wunsch (lezAnalyzed).
  const lz = TOURAKEL ? $("pl-avoid-lez") : null;
  if (lz) lz.addEventListener("click", () => {
    lezOn = !lezOn;
    syncSwitch();
    if (tourBar) tourDirty();
    if (lezOn) {
      const fresh = window.plannerResult && window.lezAvoidIds ? window.lezAvoidIds().filter((id) => !avoided.has(id)) : [];
      if (!fresh.length) return;
      fresh.forEach((id) => avoided.add(id));
      needReplan();
    } else if (avoided.size) {
      avoided.clear();
      needReplan();
    }
  });
  // Maut / Faehren meiden: gelten fuer die ganze Tour, auch im Reisepaket fuer Tourakel Navi
  const avoidSw = TOURAKEL ? ["toll", "ferry"].map((key) => [key, $(`pl-avoid-${key}`)]) : [];
  avoidSw.forEach(([key, b]) => b.addEventListener("click", () => {
    if (key === "toll") avoidToll = !avoidToll; else avoidFerry = !avoidFerry;
    syncSwitch();
    if (tourBar) tourDirty();
    needReplan();
  }));
  // Gemiedene Laender als Chips unter den Schaltern; ✕ erlaubt das Land wieder
  const ccBox = document.createElement("div");
  ccBox.id = "pl-cc"; ccBox.className = "pl-cc"; ccBox.hidden = true;
  function drawCC() {
    ccBox.hidden = !avoidCC.length;
    ccBox.replaceChildren(...avoidCC.map((c) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "ghost small"; b.dataset.cc = c.cc;
      b.textContent = `🚫 ohne ${c.name} ✕`;
      b.setAttribute("aria-label", `${c.name} wieder erlauben`);
      return b;
    }));
  }
  ccBox.addEventListener("click", (e) => {
    const b = e.target.closest("[data-cc]");
    if (b) toggleCC(b.dataset.cc);
  });
  // Land meiden oder wieder erlauben (Chip ✕ und Auswahl in der Maske) – geplant wird erst auf Knopfdruck
  function toggleCC(cc, name) {
    const had = avoidCC.some((c) => c.cc === cc);
    avoidCC = had ? avoidCC.filter((c) => c.cc !== cc) : [...avoidCC, { cc, name: name || cc }];
    if (!avoidCC.length || (!had && avoidCC.length === 1)) ccToll = null;   // Maut-Vergleich nur ueber die Laender-Karte
    drawCC();
    syncSwitch();
    if (tourBar) tourDirty();
    needReplan();
  }
  function syncSwitch() {
    const modes = new Set(pts.slice(1).map((_p, k) => legMode(k + 1)));
    const mixed = modes.size > 1;
    sw.querySelectorAll("button").forEach((b) => b.classList.toggle("on", !mixed && b.dataset.mode === $("pl-mode").value));
    mixedTag.hidden = !mixed;
    if (!abTop) return;
    const show = (el, state, checked) => {
      el.dataset.state = state;
      el.setAttribute("aria-checked", checked);
      el.querySelector(".ab-txt").textContent = AB.TEXT[state];
    };
    const st = abState();
    show(abTop, st, st === "mixed" ? "mixed" : String(st === "on"));
    avoidSw.forEach(([key, b]) => { const no = key === "toll" ? avoidToll : avoidFerry; show(b, no ? "off" : "on", String(no)); });
    show(lz, lezOn ? "off" : "on", String(lezOn));
    window.PlanForm.sync({ n: pts.length, ab: st, toll: avoidToll, ferry: avoidFerry, lez: lezOn, lezWaits: lezOn && !avoided.size && !window.plannerResult,
      countries: avoidCC, own: stageLimits() });
  }
  syncHook = syncSwitch;
  $("pl-mode").addEventListener("change", syncSwitch);
  if (TOURAKEL) $("pf-laender").before(ccBox); else $("pl-result").insertBefore(sw, $("pl-gpx"));
  syncSwitch();

  // Tourakel: Datei heisst wie die Ueberschrift („Rundreise-Verdon“)
  const gpxName = () => (TOURAKEL && window.ReiseTitel && naviPts
    ? ReiseTitel.fileName(ReiseTitel.title({ name: naviName, ...window.planner.titel() })) : lastName);
  $("pl-gpx").addEventListener("click", () => {
    if (!lastGpx) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lastGpx], { type: "application/gpx+xml" }));
    a.download = `${gpxName()}.gpx`; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  });

  // ------------------------------------------------ Nachtplatz-Vorschlaege (nur Tourakel)
  // Ueberschreitet eine Etappe das Tageslimit (Fahrzeit oder km), schlaegt der Server passende Stell-/Campingplaetze
  // im Fenster um diese Stelle vor. „Als Nacht“ setzt den Platz als Uebernachtung ein und plant neu.
  const nightLayer = L.layerGroup().addTo(map);
  const nightBox = document.createElement("div");
  nightBox.className = "pl-nights";
  nightBox.hidden = true;
  $("pl-result").after(nightBox);
  const nightSel = $("pl-nights");
  try { const v = localStorage.getItem("plNights"); if (nightSel && v !== null && [...nightSel.options].some((o) => o.value === v)) nightSel.value = v; } catch { /* egal */ }
  if (nightSel) nightSel.addEventListener("change", () => {
    try { localStorage.setItem("plNights", nightSel.value); } catch { /* egal */ }
    needReplan();
  });
  // Etappen verteilen (Ticket #92): letzter Tag kuerzer (Standard) | gleichmaessig | erster Tag laenger; individuell = 🌙 je Etappe
  const splitSel = $("pl-split");
  const SPLITS = ["limit", "even", "first_long"];
  try { const v = localStorage.getItem("plSplit"); if (splitSel && SPLITS.includes(v)) splitSel.value = v; } catch { /* egal */ }
  if (splitSel) splitSel.addEventListener("change", () => {
    try { localStorage.setItem("plSplit", splitSel.value); } catch { /* egal */ }
    needReplan();
  });
  const splitMode = () => (TOURAKEL && splitSel && SPLITS.includes(splitSel.value) ? splitSel.value : "limit");
  function nightLimit() { return TOURAKEL && nightSel ? +nightSel.value || 0 : 0; }
  function nightsBody() {
    const per = TOURAKEL ? stageLimits() : [], own = per.some((v) => v !== null);
    if (!nightLimit() && !own) return {};
    return { nights: { ...(nightLimit() ? { hours: nightLimit(), km: nightLimit() * 100 } : {}), ...(own ? { per_stage: per } : {}),
      ...(splitMode() !== "limit" ? { split: splitMode() } : {}) } };
  }
  // Fahrtage unter 300 km (1.0.0): erlaubt, aber ihr bestaetigt sie – gemerkt am Punkt, an dem die Etappe beginnt
  const shortBox = document.createElement("div");
  shortBox.className = "pl-short";
  shortBox.id = "pl-short";
  shortBox.hidden = true;
  $("pl-result").after(shortBox);
  let shortOpen = [];
  function showShort(stages) {
    shortOpen = TOURAKEL ? Aufenthalt.shortStages(pts, stages) : [];
    shortBox.hidden = !shortOpen.length;
    if (!shortOpen.length) { shortBox.innerHTML = ""; return; }
    const names = window.planner.names(), one = shortOpen.length === 1;
    shortBox.innerHTML = `<b>${one ? "Ein Fahrtag ist" : `${shortOpen.length} Fahrtage sind`} kürzer als ${Aufenthalt.SHORT_KM} km. Ist das so gewollt?</b>
      <ul>${shortOpen.map((s) => `<li>Etappe ${s.i + 1}${names[s.i] ? `: ${esc(names[s.i])}` : ""} · ${s.km} km</li>`).join("")}</ul>
      <button type="button" class="ghost small" id="pl-short-ok">✓ Passt so</button>
      <span class="muted small">Sonst eine Nacht verschieben oder weglassen und neu planen.</span>`;
  }
  shortBox.addEventListener("click", (e) => {
    if (!e.target.closest("#pl-short-ok")) return;
    shortOpen.forEach((s) => { if (pts[s.pt]) pts[s.pt].short_ok = Math.max(s.km, 1); });
    showShort(null);
    tourDirty();
  });

  /* Wann seid ihr zurueck? (1.6.0) Start und Ende der Reise gleich nach dem Planen, dieselben Werte wie im Fahrplan.
     Zeigt den Tag der Ankunft und wie er zum gewuenschten Ende liegt. */
  const zeitBox = document.createElement("div");
  zeitBox.className = "pl-short pl-zeit";
  zeitBox.id = "pl-zeit";
  zeitBox.hidden = true;
  $("pl-result").after(zeitBox);
  const naechteJe = () => Aufenthalt.nightsByStage(pts).map((v, i, a) => Aufenthalt.resolveNights(v, null, null, i === a.length - 1));
  const reiseTage = () => TripSum.place(naechteJe(), Aufenthalt.fixByStage(pts), tourStart);
  const istHeim = () => TripSum.heim(pts[0], pts[pts.length - 1]);
  const offeneNaechte = () => !!(lastHints && lastHints.items && lastHints.items.some((it) => !skipNights.has(nightKey(it))));
  function showZeit() {
    if (!TOURAKEL) return;
    zeitBox.hidden = !line || pts.length < 2;
    if (zeitBox.hidden) { zeitBox.innerHTML = ""; return; }
    const a = tourStart ? TripSum.arrival(tourStart, tourEnd, reiseTage()) : null;
    zeitBox.classList.toggle("late", !!(a && a.diff > 0));
    zeitBox.innerHTML = `${a ? `<b id="pl-back" role="status">🏁 ${esc(TripSum.arrivalText(a, istHeim()))}</b>` : ""}
      <div class="pl-zeit-tage"><span class="pair"><span class="lbl">Start</span> <span id="pl-start"></span></span>
      <span class="pair"><span class="lbl">Ende</span> <span id="pl-end"></span></span></div>
      ${!a ? '<p class="hint">Mit Startdatum seht ihr hier, an welchem Tag ihr ankommt.</p>'
    : tourEnd && a.diff === null ? '<p class="hint">Das Ende liegt vor dem Start.</p>'
      : offeneNaechte() ? '<p class="hint">Die vorgeschlagenen Nächte unten zählen erst mit, wenn ihr sie übernehmt.</p>' : ""}`;
    const setze = (id, tun) => (v) => { tun(v || null); tourDirty(); zeitNeu(); document.dispatchEvent(new CustomEvent("planner-nights")); $(id)?.focus(); };
    DatePick.attach($("pl-start"), { value: tourStart || "", label: "Startdatum", placeholder: "Datum wählen", onChange: setze("pl-start", (v) => { tourStart = v; }) });
    DatePick.attach($("pl-end"), { value: tourEnd || "", min: tourStart || "", near: a ? a.date : "", label: "Ende der Reise (zurück bzw. spätestens am Ziel)", placeholder: "optional",
      onChange: setze("pl-end", (v) => { tourEnd = v; }) });
  }
  // Start oder Ende geaendert: Tage in der Punktliste, Ankunft und Vorschlag neu – eine laufende oder offene Auswahl bleibt
  function zeitNeu() {
    if (!TOURAKEL || tourLoading || !line) return;
    draw();
    if (evenSet) drawEven(); else if (evenStages && !evenCtl) showEven(evenStages);
  }

  // Fahrtage angleichen (1.6.0): 401 · 394 · 711 km mit Ein-Nacht-Stopps dazwischen -> drei etwa gleich lange Tage.
  // Der Server sucht Plaetze an den neuen Tagesgrenzen, die Seite tauscht die alten Stopps erst auf „Übernehmen“ aus.
  const evenBox = document.createElement("div");
  evenBox.className = "pl-short pl-even";
  evenBox.id = "pl-even";
  evenBox.hidden = true;
  shortBox.after(evenBox);
  const evenLayer = L.layerGroup().addTo(map);
  const kmTag = (a) => `${a.map((v) => Math.round(v).toLocaleString("de-DE")).join(" · ")} km`;
  let evenRuns = [], evenSet = null, evenCtl = null, evenUndo = null, evenStages = null;   // evenSet = offene Auswahl {run, tage, items, wahl, km, points}
  const evenSig = (own = false) => JSON.stringify(pts.filter((p) => !own || !p.auto).map((p) => [p.lat, p.lon, !!p.stop, p.nights ?? 1, p.fix || ""]));
  let evenFor = "";
  function showEven(stages, note = "") {
    if (!TOURAKEL) return;
    if (evenCtl) { evenCtl.abort(); evenCtl = null; }
    evenSet = null; evenLayer.clearLayers(); evenStages = stages; evenFor = evenSig();
    // ungleich lange Folgen; dazu die, mit denen ihr durch weniger Fahrtage noch rechtzeitig zurueck waert
    evenRuns = stages ? Ausgleich.folgen(pts, stages).map((r) => ({ ...r, letzte: r.days })).filter((r) => Ausgleich.ungleich(r.km) || evenWahl(r).ziel < r.days) : [];
    const undo = stages && evenUndo && evenUndo.sig === evenSig(true);   // ohne die Zwischenpunkte, die der Server beim Planen setzt
    evenBox.hidden = !evenRuns.length && !undo;
    evenBox.innerHTML = (undo ? `<p>✓ Fahrtage angeglichen: ${kmTag(evenUndo.stages(stages))} <button type="button" class="linkbtn" id="pl-even-undo">rückgängig</button></p>` : "")
      + evenRuns.map((_, i) => `<div class="pl-even-run" data-even-run="${i}">${evenRunHtml(i)}</div>`).join("") + `<p class="hint" role="status" id="pl-even-st">${esc(note)}</p>`;
  }
  // Ankunft, wenn die Folge n Fahrtage hat – null ohne Startdatum
  function evenAnkunft(run, n) {
    if (!tourStart) return null;
    const { nights, fixes } = Ausgleich.mitTagen(naechteJe(), Aufenthalt.fixByStage(pts), run, n);
    return TripSum.arrival(tourStart, tourEnd, TripSum.place(nights, fixes, tourStart));
  }
  const evenMaxKm = () => nightLimit() * 100 || 600;
  // moegliche Zahlen von Fahrtagen und die vorgewaehlte: kommt ihr sonst nach dem Ende an, sind es weniger
  function evenWahl(run) {
    const wahl = Ausgleich.auswahl(run, evenMaxKm());
    return { wahl, ziel: Ausgleich.passend(run, wahl, (n) => (evenAnkunft(run, n) || {}).diff ?? 0) };
  }
  const evenRun = (i) => Ausgleich.letzte(evenRuns[i], pts, evenRuns[i].letzte);
  const evenZiel = (i) => evenRuns[i].ziel ?? evenWahl(evenRun(i)).ziel;
  function evenRunHtml(i) {
    const r = evenRuns[i], run = evenRun(i), { wahl } = evenWahl(run), ziel = evenZiel(i), km = run.km.reduce((a, b) => a + b, 0), zahl = (v) => Math.round(v).toLocaleString("de-DE");
    const wann = (n) => { const a = evenAnkunft(run, n); return a ? ` · ${istHeim() ? "zurück" : "am Ziel"} ${TripSum.tagText(a.date)}` : ""; };
    const teil = r.days > 2 ? `<label class="small">Welche: <select data-even-n="${i}" aria-label="Wie viele Fahrtage angleichen">${
      Array.from({ length: r.days - 1 }, (_, k) => r.days - k).map((n) => `<option value="${n}"${n === r.letzte ? " selected" : ""}>${n === r.days ? `alle ${n}` : `nur die letzten ${n}`}</option>`).join("")}</select></label>` : "";
    const auf = wahl.length > 1 ? `<label class="small">Verteilen auf: <select data-even-ziel="${i}" aria-label="Auf wie viele Fahrtage verteilen">${
      wahl.map((n) => `<option value="${n}"${n === ziel ? " selected" : ""}>${n} Tage, je ca. ${zahl(km / n)} km${wann(n)}</option>`).join("")}</select></label>` : "";
    const spaet = evenAnkunft(run, run.days);
    return `<b>Etappe ${r.first + 1} bis ${r.first + r.days}${Ausgleich.ungleich(r.km) ? " sind ungleich lang" : ""}: ${kmTag(r.km)}</b>
      ${ziel < run.days && spaet && spaet.diff > 0 ? `<p class="small">Mit ${ziel} statt ${run.days} Fahrtagen: ${esc(TripSum.arrivalText(evenAnkunft(run, ziel), istHeim()))}.</p>` : ""}
      ${teil || auf ? `<div class="pl-even-act">${teil}${auf}</div>` : ""}
      <div class="pl-even-act"><button type="button" class="ghost small" data-even="${i}">Auf ${ziel} × ca. ${zahl(km / ziel)} km angleichen</button></div>`;
  }
  // Punkte geaendert, Route noch da (z. B. Naechte im Fahrplan): Vorschlag neu bestimmen
  function syncEven() { if (evenStages && evenFor !== evenSig()) showEven(evenStages); }
  async function loadEven(i) {
    const run = evenRun(i), tage = evenZiel(i), ctl = new AbortController(), sig = evenSig(), st = $("pl-even-st");
    if (evenCtl) evenCtl.abort();
    evenCtl = ctl;
    evenBox.querySelectorAll("button, select").forEach((b) => { b.disabled = true; });
    st.textContent = `Suche Plätze für ${tage} gleich lange Fahrtage …`;
    try {
      const sent = Ausgleich.strecke(pts, run).map(({ poi, kind, charge, fee, site, price, short_ok, ...q }) => q);
      const { ok, j } = await PlanText.postJson("/api/plan", { ...planBody(), points: sent, nights: { days: tage } }, { signal: ctl.signal });
      if (evenCtl !== ctl) return;
      if (!ok) throw new Error(j.detail || "Plätze suchen hat nicht geklappt.");
      if (evenSig() !== sig || !line) { showEven(evenStages); return; }
      const h = j.night_hints;
      if (!h || h.items.length !== tage - 1) throw new Error("Für diese Strecke gibt es keinen Vorschlag.");
      evenCtl = null;
      // die bisherigen Stopps passen nur bei gleich vielen Tagen zu den Naechten
      const items = tage === run.days ? Ausgleich.mitAlten(h.items, pts, run) : h.items;
      if (items.some((it) => !it.options.length)) throw new Error("An einer der neuen Tagesgrenzen haben wir keinen passenden Platz gefunden.");
      const wahl = Ausgleich.beste(items, j.km);
      if (!wahl) throw new Error("Für diese Strecke gibt es keinen Vorschlag.");
      evenSet = { run, tage, items, wahl, km: j.km, min: j.minutes, points: h.points };
      drawEven();
    } catch (e) {
      if (evenCtl !== ctl) return;
      evenCtl = null;
      showEven(evenStages, e.message);
    }
  }
  function drawEven() {
    const { run, tage, items, wahl, km, min } = evenSet;
    const t = Ausgleich.tage(items, wahl, km), m = Ausgleich.tage(items, wahl, min, "at_min");
    const same = items.every((it, k) => it.options[wahl[k]].alt);
    const { nights, fixes } = Ausgleich.mitTagen(naechteJe(), Aufenthalt.fixByStage(pts), run, tage);
    const plan = tourStart ? TripSum.place(nights, fixes, tourStart) : null, an = plan && TripSum.arrival(tourStart, tourEnd, plan);
    evenLayer.clearLayers();
    evenBox.innerHTML = `<h4>Fahrtage angleichen <span class="muted small">bisher ${kmTag(run.km)}</span></h4>
      <p class="pl-even-sum" role="status">Neu etwa <b>${kmTag(t)}</b> <span class="muted small">(${m.map(hm).join(" · ")})</span>${an ? `<br>🏁 ${esc(TripSum.arrivalText(an, istHeim()))}` : ""}</p>`
      + items.map((it, k) => `<fieldset class="pl-night"><legend>${k + 1}. Nacht${plan ? ` (${TripSum.tagText(TripSum.isoPlus(tourStart, plan[run.first + k].day))})` : ""}, nach etwa ${Math.round(it.at_km)} km</legend><ul>${it.options.map((o, i) => {
        const f = o.alt ? null : placeFacts(o), [ic, kind] = KIND[o.kind] || ["🏕", "Platz"], id = `pl-even-${k}-${i}`;
        return `<li><input type="radio" name="pl-even-${k}" id="${id}" data-even-k="${k}" value="${i}"${wahl[k] === i ? " checked" : ""}>
          <label class="nmw" for="${id}"><b>${o.alt ? `Bisher: ${esc(o.name || "euer Stopp")}` : `${ic} ${esc(o.name)}`}</b>
          <span class="muted small">${o.alt ? "" : `${kind} · ${String(o.off_km).replace(".", ",")} km abseits · `}nach ${Math.round(o.at_km)} km${f && f.extras.length ? ` · ${f.extras.join(", ")}` : ""}</span>${f ? f.fit : ""}</label>${
          o.alt || typeof campDetails !== "function" ? "" : `<button type="button" class="ghost small" data-even-info="${k}:${i}" aria-expanded="false">ℹ Details</button>`}</li>
          <li class="pl-detail" data-even-detail="${k}:${i}" hidden></li>`;
      }).join("")}</ul>${it.options.every((o) => o.alt) ? '<p class="muted small">Hier haben wir keinen passenden Platz gefunden, euer Stopp bleibt.</p>' : ""}</fieldset>`).join("")
      + `<div class="pl-even-act"><button type="button" class="primary small" id="pl-even-ok"${same ? " disabled" : ""}>Übernehmen und neu planen</button>
        <button type="button" class="ghost small" id="pl-even-no">Abbrechen</button></div>`;
    items.forEach((it, k) => {
      const o = it.options[wahl[k]];
      L.marker([o.lat, o.lon], { icon: moon, zIndexOffset: 850 }).bindTooltip(esc(`${k + 1}. Nacht: ${o.name || "euer Stopp"}`)).addTo(evenLayer);
    });
  }
  function takeEven() {
    if (!evenSet || evenFor !== evenSig()) { showEven(evenStages); return; }
    const { run, tage, items, wahl, points } = evenSet, vorher = pts.map((p) => ({ ...p }));
    const naechte = items.map((it, k) => {
      const o = it.options[wahl[k]];
      return { at_km: o.at_km, punkt: o.alt ? o.punkt : { lat: o.lat, lon: o.lon, name: o.name, camp: o, ...campBudget(o.flags, o.kind) } };
    });
    pts.splice(0, pts.length, ...Ausgleich.neuePunkte(pts, run, naechte, points));
    evenUndo = { pts: vorher, sig: evenSig(true), stages: (st) => st.slice(run.first, run.first + tage).map((s) => s.km) };
    evenReplan();
  }
  function evenReplan() {
    avoided.clear(); lezNote = null; line = null; openRow = null;
    draw(); tourDirty();
    doPlan(true);
  }
  evenBox.addEventListener("change", (e) => {
    const n = e.target.closest("[data-even-n], [data-even-ziel]");
    if (n) {
      const feld = n.dataset.evenN !== undefined ? "even-n" : "even-ziel", i = +(n.dataset.evenN ?? n.dataset.evenZiel);
      if (feld === "even-n") { evenRuns[i].letzte = +n.value; delete evenRuns[i].ziel; } else evenRuns[i].ziel = +n.value;
      evenBox.querySelector(`[data-even-run="${i}"]`).innerHTML = evenRunHtml(i);
      evenBox.querySelector(`[data-${feld}="${i}"]`)?.focus();
      return;
    }
    const k = e.target.closest("[data-even-k]");
    if (!k || !evenSet) return;
    evenSet.wahl[+k.dataset.evenK] = +k.value;
    const id = k.id;
    drawEven();
    $(id).focus();
  });
  evenBox.addEventListener("click", (e) => {
    const go = e.target.closest("[data-even]"), inf = e.target.closest("[data-even-info]");
    if (go) loadEven(+go.dataset.even);
    else if (inf && evenSet) {
      const [k, i] = inf.dataset.evenInfo.split(":");
      toggleInfo(evenBox.querySelector(`[data-even-detail="${k}:${i}"]`), inf, evenSet.items[k].options[i]);
    } else if (e.target.closest("#pl-even-ok")) takeEven();
    else if (e.target.closest("#pl-even-no")) showEven(evenStages);
    else if (e.target.closest("#pl-even-undo") && evenUndo) {
      pts.splice(0, pts.length, ...evenUndo.pts);
      evenUndo = null;
      evenReplan();
    }
  });
  function clearNights() { nightLayer.clearLayers(); nightBox.hidden = true; nightBox.innerHTML = ""; }
  const KIND = { caravan_site: ["🚐", "Stellplatz"], camp_site: ["⛺", "Camping"] };
  const moon = L.divIcon({ className: "", iconSize: [26, 26], iconAnchor: [13, 13], html: '<div class="wp-night">🌙</div>' });
  let nightOpts = [], lastHints = null;
  // Ausstattung und „passt?“ eines vorgeschlagenen Platzes
  function placeFacts(o) {
    const f = o.flags || {};
    const extras = [f.dump && "Entsorgung", f.water && "Wasser", f.power && "Strom", f.fee === false && "kostenlos"].filter(Boolean);
    const lg = f.laenge, lgTxt = !lg ? "" : lg.kind === "none" ? " (ohne Längenbegrenzung)"
      : ` (${lg.level === "likely" ? "ca. " : "bis "}${String(lg.m).replace(".", ",")} m, ${lg.level === "likely" ? "geschätzt aus " : "laut "}${esc(lg.src)})`;
    const fit = o.fits === "ok" ? `<span class="fit ok">✓ passt${f.maxlength ? ` (bis ${String(f.maxlength).replace(".", ",")} m)` : lgTxt}</span>`
      : o.fits === "likely" ? `<span class="fit ok">✓ passt wahrscheinlich${lgTxt}</span>`
        : '<span class="fit unk">Maße nicht angegeben – vorher prüfen</span>';
    return { extras, fit };
  }
  const nightKey = (it) => `${it.stage}:${it.day || 1}`;
  function showNights(h) {
    clearNights();
    lastHints = h;
    if (!h || !h.items || !h.items.length) return;
    nightOpts = [];
    const many = h.items.some((it) => it.day > 1) || new Set(h.items.map((it) => it.stage)).size > 1;
    const ownLim = (it) => { const s = h.stages && h.stages[it.stage - 1]; return s && s.own && s.hours ? ` (eigene Einstellung: ${s.hours} h)` : ""; };
    nightBox.innerHTML = `<h4>🌙 Übernachtung vorschlagen <span class="muted small">${h.hours ? `nach ${h.hours} h bzw. ${h.km} km Fahrt` : "nur Etappen mit eigener Einstellung"}${
      h.split === "even" ? " · gleichmäßig verteilt" : h.split === "first_long" ? " · erster Tag länger" : ""}</span></h4>`
      + h.items.map((it) => {
        const head = `${many ? `Etappe ${it.stage}${it.day > 1 ? `, ${it.day}. Nacht` : ""}: ` : ""}nach ca. ${hm(it.at_min)} · ${Math.round(it.at_km)} km${ownLim(it)}`;
        const td = Aufenthalt.throughDay(h.items, it, (x) => skipNights.has(nightKey(x))), through = td ? `${hm(td.min)} · ${td.km} km` : "";
        if (skipNights.has(nightKey(it))) {
          return `<div class="pl-night skipped"><div class="hd">${head} – <span class="muted">wird durchgefahren${through ? `, ${through} am Stück` : ""}</span>
            <button type="button" class="linkbtn" data-unskip="${esc(nightKey(it))}">doch Vorschläge zeigen</button></div></div>`;
        }
        const rows = it.options.map((o) => {
          const k = nightOpts.push(o) - 1;
          const [ic, kind] = KIND[o.kind] || ["🏕", "Platz"];
          const { extras, fit } = placeFacts(o);
          return `<li><span class="ic">${ic}</span><span class="nmw"><b>${esc(o.name)}</b>
            <span class="muted small">${kind} · ${String(o.off_km).replace(".", ",")} km abseits · nach ${hm(o.at_min)}${extras.length ? " · " + extras.join(", ") : ""}</span>
            ${fit}</span><span class="pl-acts">${typeof campDetails === "function" ? `<button type="button" class="ghost small" data-info="${k}" aria-expanded="false">ℹ Details</button>` : ""}`
            + (o.taken ? '<span class="fit ok">✓ übernommen</span>' : `<button type="button" class="ghost small" data-night="${k}">Als Nacht</button>`)
            + `</span></li><li class="pl-detail" data-detail="${k}" hidden></li>`;
        }).join("");
        const none = it.data ? "Kein passender Platz bis 5 km neben der Strecke – Punkt auf der Karte setzen."
          : "Für diese Gegend fehlen lokale Kartendaten – Punkt auf der Karte setzen.";
        return `<div class="pl-night"><div class="hd">${head}<button type="button" class="linkbtn" data-skip="${esc(nightKey(it))}"
          title="Keine Übernachtung hier – die Etappe wird am Stück gefahren">🚐💨 Durchfahren${through ? `: ${through}` : ""}</button></div>${rows ? `<ul>${rows}</ul>` : `<p class="muted small">${none}</p>`}${
          it.dropped ? `<p class="muted small">${it.dropped === 1 ? "1 Platz" : `${it.dropped} Plätze`} ausgelassen – euer Fahrzeug kommt laut Karte nicht hin oder nicht wieder weg.</p>` : ""}</div>`;
      }).join("");
    nightBox.hidden = false;
    // Monde nur fuer Naechte, die nicht durchgefahren werden
    const shownOpts = new Set(h.items.filter((it) => !skipNights.has(nightKey(it))).flatMap((it) => it.options));
    nightOpts.forEach((o, k) => shownOpts.has(o) && L.marker([o.lat, o.lon], { icon: moon, zIndexOffset: 800 })
      .bindTooltip(`${esc(o.name)} – als Nacht übernehmen`).on("click", () => takeNight(k)).addTo(nightLayer));
  }
  function takeNight(k) {
    const o = nightOpts[k];
    if (!o || pts.length < 2 || pts.length >= 25) return;
    // camp: der Vorschlag selbst – fuer „ℹ“ in der Punktliste (Platz-Details + Karte)
    if (o.taken) return;
    pts.splice(CampFilter.insertIndex(pts, o), 0, { lat: o.lat, lon: o.lon, name: o.name, stop: true, camp: o, ...campBudget(o.flags, o.kind) });
    // nicht sofort neu planen (Ticket #49): die Route bleibt, die uebrigen Vorschlaege auch – weitere Naechte
    // lassen sich gleich dazunehmen; „Neu planen & prüfen“ / der Kasten „Noch zu tun“ sagen, was fehlt
    o.taken = true;
    avoided.clear(); lezNote = null;
    draw(); needReplan();
    showNights(lastHints); showZeit();
  }
  nightBox.addEventListener("click", (e) => {
    const b = e.target.closest("[data-night]");
    if (b) { takeNight(+b.dataset.night); return; }
    const sk = e.target.closest("[data-skip], [data-unskip]");
    if (sk) {
      if (sk.dataset.skip) skipNights.add(sk.dataset.skip); else skipNights.delete(sk.dataset.unskip);
      showNights(lastHints); showZeit();
      return;
    }
    const inf = e.target.closest("[data-info]");
    if (inf) toggleInfo(nightBox.querySelector(`[data-detail="${inf.dataset.info}"]`), inf, nightOpts[+inf.dataset.info]);
  });

  /* Details zu einem Platz: kleine eigene Karte mit Zoom auf den Platz (Karte/Luftbild umschaltbar)
     und dieselben Angaben wie im Karten-Popup – OSM, Tourismusamt, eigene Bewertungen, Einfahrt-Foto */
  const miniMaps = new WeakMap();
  // ℹ in der Punktliste: Karte mit Zoom auf den Punkt, bei einem uebernommenen Platz auch dessen Details
  let openPt = null;
  function showPtInfo(i) {
    const box = $("pl-list").querySelector(`[data-ptdetail="${i}"]`), p = pts[i];
    if (!box || !p) return;
    box.hidden = false;
    const btn = $("pl-list").querySelector(`[data-ptinfo="${i}"]`);
    if (btn) btn.setAttribute("aria-expanded", "true");
    if (p.camp && typeof campDetails === "function") {
      const c = campFromSuggestion(p.camp);
      box.innerHTML = `<div class="pl-detail-in"><div class="pl-mini"></div><div class="pl-info camppop">${campDetails(c)}</div></div>`;
      miniMap(box.querySelector(".pl-mini"), p.lat, p.lon, p.name);
      if (typeof loadMly === "function") loadMly(box.querySelector(".mlyph"));
      if (typeof DetailCard !== "undefined") DetailCard.loadCommons(box);
      enrichCamp(c).then(() => { const info = box.querySelector(".pl-info"); if (info && pts[i] === p) { info.innerHTML = campDetails(c); loadMly(info.querySelector(".mlyph")); if (typeof DetailCard !== "undefined") DetailCard.loadCommons(info); } });
    } else {
      const ll = `${(+p.lat).toFixed(5)}, ${(+p.lon).toFixed(5)}`;
      box.innerHTML = `<div class="pl-detail-in"><div class="pl-mini"></div><div class="pl-info"><b>${esc(short(p))}</b><br>`
        + `${typeof placeLinks === "function" ? placeLinks(p.lat, p.lon, short(p)) : esc(ll)}</div></div>`;
      miniMap(box.querySelector(".pl-mini"), p.lat, p.lon, short(p));
    }
  }
  $("pl-list").addEventListener("click", (e) => {
    const b = e.target.closest("[data-ptinfo]");
    if (!b) return;
    e.stopPropagation();
    const i = +b.dataset.ptinfo;
    if (openPt === i) { openPt = null; draw(); return; }
    openPt = i; draw();
  }, true);
  function toggleInfo(box, btn, o) {
    if (!box || !o) return;
    const open = box.hidden;
    box.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    btn.textContent = open ? "ℹ schließen" : "ℹ Details";
    if (!open || box.dataset.done) { if (open && miniMaps.has(box)) miniMaps.get(box).invalidateSize(); return; }
    box.dataset.done = "1";
    const p = campFromSuggestion(o);
    box.innerHTML = `<div class="pl-detail-in"><div class="pl-mini"></div><div class="pl-info camppop">${campDetails(p)}</div></div>`;
    miniMap(box.querySelector(".pl-mini"), o.lat, o.lon, o.name);
    if (typeof loadMly === "function") loadMly(box.querySelector(".mlyph"));
      if (typeof DetailCard !== "undefined") DetailCard.loadCommons(box);
    enrichCamp(p).then(() => {
      const info = box.querySelector(".pl-info");
      if (!info) return;
      info.innerHTML = campDetails(p);
      if (typeof loadMly === "function") loadMly(info.querySelector(".mlyph")); if (typeof DetailCard !== "undefined") DetailCard.loadCommons(info);
    });
  }
  function miniMap(el, lat, lon, name) {
    const m = L.map(el, { zoomControl: true, scrollWheelZoom: false, attributionControl: true }).setView([lat, lon], 16);
    const osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap",
      referrerPolicy: "strict-origin-when-cross-origin" });
    osm.addTo(m);   // Karte zuerst; Luftbild per Umschalter (Untergrund, Stellflaechen, Zufahrt)
    // Luftbild ueber den eigenen Server (der Anbieter sieht keine Nutzer-IP), nur wo es ein offenes amtliches gibt
    fetch(`/api/luftbild/quelle?lat=${(+lat).toFixed(6)}&lon=${(+lon).toFixed(6)}`).then((r) => (r.ok ? r.json() : null)).then((j) => {
      if (!j || !j.quelle || !el.isConnected) return;
      const sat = L.tileLayer(`/api/luftbild/${j.quelle.id}/{z}/{x}/{y}`, { maxZoom: 19, attribution: `Luftbild: ${esc(j.quelle.name)}` });
      L.control.layers({ "Karte": osm, "Luftbild": sat }, null, { collapsed: false, position: "topright" }).addTo(m);
    }).catch(() => { /* Zusatz: ohne Luftbild bleibt die Karte */ });
    // Google Maps hier einbetten erlauben Googles Bedingungen nur ueber deren kostenpflichtige Karten-API –
    // als Link oeffnet es dieselbe Stelle in Google Maps (Satellit, Street View von dort)
    const g = L.control({ position: "bottomleft" });
    g.onAdd = () => {
      const a = L.DomUtil.create("a", "pl-gmaps");
      a.href = `https://www.google.com/maps/@?api=1&map_action=map&center=${(+lat).toFixed(6)},${(+lon).toFixed(6)}&zoom=18&basemap=satellite`;
      a.target = "_blank"; a.rel = "noopener"; a.textContent = "Google Maps ↗";
      return a;
    };
    g.addTo(m);
    L.circleMarker([lat, lon], { radius: 8, color: "#fff", weight: 3, fillColor: "#17624f", fillOpacity: 1 }).bindTooltip(esc(name)).addTo(m);
    miniMaps.set(el.closest(".pl-detail"), m);
    setTimeout(() => m.invalidateSize(), 50);
  }

  /* ---------------------------------------------------------------- Meine Touren
     Speichern am Login auf dem Server (ohne Paketbau – das macht erst „Ans Navi schicken“), Öffnen, Kopie, frühere Stände,
     Löschen. Dazu ein Entwurf im Browser: bei Neuladen/Absturz lässt sich der ungespeicherte Stand zurückholen. */
  let tourId = null, tourName = "", tourDirtyFlag = false, tourNote = false, tourLoading = false, draftT = 0, savedSnap = null, savedAt = "";
  let tourStart = null, tourEnd = null;   // JJJJ-MM-TT, nur Tourakel
  let tourTime = null;   // HH:MM, null = 08:30
  let tourPause = null;   // auto | 2h20 | none (null = noch nicht gewaehlt -> Vorgabe des Browsers)
  let tourBudget = null;  // Reisebudget-Einstellungen (Ticket #96), null = Vorgaben
  let tourReise = null;   // „Diese Reise“ (#114): Füllstände/Schätzpreis, nur Abweichungen vom Fahrzeugprofil
  const DRAFT = "plDraft";
  const tourBar = TOURAKEL ? document.createElement("div") : null;
  if (tourBar) {
    tourBar.className = "pl-tour";
    tourBar.innerHTML = `<input type="text" id="pl-tname" maxlength="80" placeholder="Name der Tour, z. B. Verdon 2027" autocomplete="off">
      <button type="button" class="ghost small" id="pl-tsave">💾 Speichern</button>
      <details class="v-menu" id="pl-tmenu">
        <summary aria-label="Weitere Aktionen zur Tour" title="Meine Touren, Teilen, JSON">⋯</summary>
        <div class="v-menu-list" role="menu">
          <button type="button" role="menuitem" id="pl-topen" aria-expanded="false" aria-controls="pl-tours">📂 Meine Touren</button>
          <button type="button" role="menuitem" id="pl-tshare" title="Gespeicherte Tour mit einem anderen Login teilen">🔗 Teilen …</button>
          <button type="button" role="menuitem" id="pl-tjson" title="Diese Tour als Datei herunterladen, zum Ändern oder Weitergeben">⬇️ Als JSON sichern</button>
          <button type="button" role="menuitem" id="pl-tjsonin" title="Tour aus einer JSON-Datei in den Planer holen">⬆️ JSON öffnen …</button>
        </div>
      </details>
      <input type="file" id="pl-tjsonfile" accept=".json,application/json" hidden aria-label="JSON-Datei mit einer Tour">
      <span class="hint" id="pl-tstate"></span>
      <div class="pl-draft" id="pl-draft" hidden></div>
      <div class="pl-draft" id="pl-dazu" hidden></div>
      <div class="pl-tours" id="pl-tours" hidden></div>`;
    ($("pl-reise") || $("pl-list")).before(tourBar);
  }
  function tourState() {
    return { v: 1, pts: pts.map((p) => ({ ...p })), mode: $("pl-mode").value, prefer: preferSel ? preferSel.value : "std", nights: nightSel ? nightSel.value : null,
      ...(splitSel ? { split: splitSel.value } : {}), skip: [...skipNights], avoided: [...avoided], lez: lezOn, toll: avoidToll, ferry: avoidFerry, pause: tourPause,
      ...(avoidCC.length ? { countries: avoidCC.map((c) => ({ ...c })) } : {}),
      ...(tourBudget ? { budget: tourBudget } : {}), ...(tourReise ? { reise: tourReise } : {}),
      ...(tourStart ? { start: tourStart } : {}), ...(tourEnd ? { end: tourEnd } : {}), ...(tourTime ? { time: tourTime } : {}) };
  }
  function applyState(st) {
    tourLoading = true;
    pts.splice(0, pts.length, ...(st.pts || []).slice(0, 25));
    pts.forEach((p) => { if (p.fix !== undefined && !(TOURAKEL && Aufenthalt.startOk(p.fix))) delete p.fix; });
    tourPause = st.pause || null;
    tourStart = TOURAKEL ? Aufenthalt.startOk(st.start) : null;
    tourEnd = TOURAKEL ? Aufenthalt.startOk(st.end) : null;
    tourTime = TOURAKEL ? Aufenthalt.zeitOk(st.time) : null;
    tourBudget = st.budget && typeof st.budget === "object" ? st.budget : null;
    tourReise = st.reise && typeof st.reise === "object" && Object.keys(st.reise).length ? st.reise : null;
    if (TOURAKEL) document.dispatchEvent(new CustomEvent("planner:reise"));
    $("pl-mode").value = st.mode === "noway" ? "noway" : "fast";
    if (preferSel) preferSel.value = PlanText.PREFERS.includes(st.prefer) ? st.prefer : "std";
    if (nightSel && st.nights != null && [...nightSel.options].some((o) => o.value === String(st.nights))) nightSel.value = String(st.nights);
    if (splitSel) splitSel.value = SPLITS.includes(st.split) ? st.split : "limit";
    avoided.clear(); (st.avoided || []).forEach((z) => avoided.add(z));
    avoidToll = st.toll === true; avoidFerry = st.ferry === true;
    avoidCC = (Array.isArray(st.countries) ? st.countries : []).filter((c) => c && /^[A-Z]{2}$/.test(c.cc))
      .map((c) => ({ cc: c.cc, name: String(c.name || c.cc).slice(0, 40) }));
    ccToll = null; ccBase = null; drawCC();
    if (syncHook) syncHook();
    line = null; planned = false; lezNote = null; $("pl-result").hidden = true; $("pl-err").hidden = true; clearNights(); showShort(null); evenUndo = null; showEven(null);
    draw();
    skipNights.clear(); (st.skip || []).forEach((k) => skipNights.add(k));
    if (pts.length) map.fitBounds(L.latLngBounds(pts.map((p) => [p.lat, p.lon])).pad(0.15));
    tourLoading = false;
  }
  // note = ausdruecklicher Hinweis (z. B. „angehaengt“): bleibt stehen, solange die Tour ohnehin ungespeichert ist
  function setTourState(text, note = false) { tourNote = note; if (tourBar) $("pl-tstate").textContent = text; }
  function tourDirty() {
    if (!tourBar || tourLoading) return;
    // Neu planen allein aendert nichts: nur echte Unterschiede zum gespeicherten Stand zaehlen
    if (tourId && savedSnap === JSON.stringify(tourState()) && $("pl-tname").value === tourName) {
      tourDirtyFlag = false; setTourState(savedAt); return;
    }
    if (!(tourDirtyFlag && tourNote)) setTourState(tourId ? "ungespeicherte Änderungen" : (pts.length ? "noch nicht gespeichert" : ""));
    tourDirtyFlag = true;
    clearTimeout(draftT);
    draftT = setTimeout(() => {
      try {
        if (pts.length) localStorage.setItem(DRAFT, JSON.stringify({ at: Date.now(), id: tourId, name: $("pl-tname").value, state: tourState() }));
        else localStorage.removeItem(DRAFT);
      } catch { /* privat/voll – nur Komfort */ }
    }, 1500);
  }
  function tourClean(t) {
    tourId = t.id; tourName = t.name; tourDirtyFlag = false;
    $("pl-tname").value = t.name;
    savedSnap = JSON.stringify(tourState());
    savedAt = `✓ gespeichert ${new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}`;
    naviId = t.id;   // „Ans Navi schicken“ aktualisiert dieselbe Reise
    setTourState(savedAt);
    window.AusflugLink.zeigen(tourId);
    try { localStorage.removeItem(DRAFT); } catch { /* egal */ }
  }
  function tourStops() {
    return pts.map((p) => ({ lat: p.lat, lon: p.lon, name: PlanText.stopName(p), stop: !!p.stop, mode: p.mode, ...(p.stay ? { stay: p.stay } : {}),
      ...(p.prefer ? { prefer: p.prefer } : {}), ...(PlanText.isAuto(p) ? { auto: p.auto } : {}) }));
  }
  function autoName() {
    const nm = (p) => (p && p.name ? p.name.split(",")[0] : "");
    const a = nm(pts[0]), b = nm(pts[pts.length - 1]);
    return a && b ? `${a} – ${b}` : a || b || "Meine Tour";
  }
  async function saveTour(asNew = false) {
    if (pts.length < 2) { setTourState("Zum Speichern mindestens Start und Ziel setzen."); return; }
    const name = ($("pl-tname").value || "").trim() || autoName();
    setTourState("speichert …");
    try {
      const r = await fetch("/api/tours", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: asNew ? null : tourId, name, vehicle: vehOut(), mode: $("pl-mode").value, prefer: preferSel ? preferSel.value : "std",
          stops: tourStops(), plan: tourState(),
          pause: tourPause || undefined }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || `Fehler ${r.status}`);
      tourClean(j.trip);
      storeRoute();
      if (plannerAnalysis && plannerAnalysis.gpx === lastGpx) {
        storeAnalysis();
        document.dispatchEvent(new CustomEvent("planner:tourname"));   // Ueberschrift im Ergebnis nachziehen
      }
      if (!$("pl-tours").hidden) listTours();
    } catch (e) { setTourState(`⚠ ${e.message}`); }
  }
  // ---- Route zur Tour (0.93.0): die geplante Route liegt neben der Tour. Beim Oeffnen ist sie sofort da, solange Punkte,
  // Fahrzeug und Einstellungen noch dieselben sind (routeKey) – sonst wird neu geplant.
  async function storeRoute() {
    if (!TOURAKEL || !tourId || !routePlan || !planned || routeKey !== JSON.stringify(planBody())) return;
    const id = tourId, key = routeKey, plan = routePlan;
    try {
      const r = await fetch(`/api/trips/${id}/route`, { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: await gpxHash(key), plan }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Fehler ${r.status}`);
    } catch (e) {   // Tour selbst ist gespeichert; ohne Route wird beim Oeffnen neu geplant
      if (tourId === id) setTourState(`${savedAt} – ⚠ Route nicht mitgespeichert: ${e.message}`);
    }
  }
  function savedNote(s) {
    const n = $("pl-saved-note");
    if (!n) return;
    n.hidden = !s;
    n.textContent = s ? `📂 Gespeicherte Route vom ${dt(s.saved)}.${s.newer_maps ? " Die Straßenkarten sind inzwischen neuer." : ""} ` : "";
    if (!s) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "linkbtn"; b.textContent = "Neu planen";
    b.addEventListener("click", () => { if (!planBlocked()) doPlan(); });
    n.append(b);
  }
  // ---- Analyse zur Tour: fertige Analyse einer Planer-Route wird mit der Tour gespeichert und beim
  // Oeffnen sofort gezeigt. Passt die neu geplante Route nicht mehr (Hash), heisst der Knopf „Neu prüfen“.
  async function gpxHash(text) {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(buf)].slice(0, 16).map((b) => b.toString(16).padStart(2, "0")).join("");
  }
  function anaNote(text) {
    const n = $("pl-ana-note");
    if (n) { n.textContent = text || ""; n.hidden = !text; }
  }
  async function storeAnalysis() {
    if (!TOURAKEL || !tourId || !plannerAnalysis || tourDirtyFlag) return;
    const pa = plannerAnalysis;
    try {
      const r = await fetch(`/api/trips/${tourId}/analysis`, { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gpx_hash: await gpxHash(pa.gpx), result: pa.result }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Fehler ${r.status}`);
      pa.stored = true;
      anaNote(`💾 Analyse mit der Tour gespeichert (${new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}) – beim nächsten Öffnen sofort da.`);
    } catch (e) { anaNote(`⚠ Analyse nicht gespeichert: ${e.message}`); }
  }
  document.addEventListener("analysis-done", (e) => {
    if (!TOURAKEL) return;
    if (window.plannerResult) checking = null;   // Ergebnis ist da
    // nur Analysen der aktuell geplanten Route gehoeren zur Tour (nicht hochgeladene GPX oder Beispiele)
    if (!window.plannerResult || !lastGpx || analyzedGpx !== lastGpx) { plannerAnalysis = null; return; }
    plannerAnalysis = { gpx: lastGpx, result: e.detail };
    if (tourId && !tourDirtyFlag) storeAnalysis();
    else anaNote("Analyse fertig – „💾 Speichern“ legt sie mit der Tour ab.");
  });
  async function useStored(a) {
    if (!a || !a.result || !window.showAnalysisResult) return;
    const same = lastGpx && (await gpxHash(lastGpx)) === a.gpx_hash;
    window.plannerResult = true;
    window.showAnalysisResult(a.result);
    analyzedGpx = same ? lastGpx : "(gespeichert)";
    plannerAnalysis = same ? { gpx: lastGpx, result: a.result, stored: true } : null;
    analyzeState();
    anaNote(`📂 Gespeicherte Analyse vom ${dt(a.saved)}`
      + (same ? " – passt zur Route." : " – die Route hat sich seitdem geändert (z. B. neue Kartendaten): „Neu prüfen“ rechnet neu."));
  }

  async function openTour(id) {
    if (tourDirtyFlag && pts.length && !confirm("Ungespeicherte Änderungen verwerfen und die Tour öffnen?")) return;
    const j = await fetch(`/api/trips/${id}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!j) { setTourState("⚠ Tour nicht gefunden."); return; }
    const t = j.trip;
    // aeltere Reisen (nur ans Navi geschickt) haben keinen Planer-Stand – dann aus den Zielen bauen
    applyState(t.plan || { pts: t.stops.map((s) => ({ ...s })), mode: t.mode });
    if (t.pause) tourPause = t.pause;   // gespeicherte Reise gewinnt (auch aeltere Plaene ohne pause)
    tourClean(t);
    // Liste gleich zuklappen – nicht erst nach dem Laden: wer inzwischen „Meine Touren“ aufmacht, behaelt sie offen
    $("pl-tours").hidden = true; $("pl-topen").setAttribute("aria-expanded", "false");
    // gespeicherte Analyse holen; eingespielt wird sie nach dem Planen (Hash-Vergleich mit der neuen Route)
    analyzedGpx = null; plannerAnalysis = null; anaNote("");
    const load = (what) => fetch(`/api/trips/${id}/${what}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const [ana, route] = await Promise.all([load("analysis"), load("route")]);
    if (tourId !== id) return;   // inzwischen eine andere Tour geoeffnet
    storedPending = ana;
    if (pts.length < 2) return;
    // passt die gespeicherte Route noch, gleich zeigen – sonst neu planen (pruefen erst per Knopf)
    doPlan(false, route && route.plan && route.key === await gpxHash(JSON.stringify(planBody())) ? route : null);
  }
  // Zwei gespeicherte Touren zu einer Reise: die andere Tour hinten an die geoeffnete Planung.
  // Ziel A = Start B -> doppelter Punkt faellt weg (ImportPlan.merge), sonst plant der Planer das Verbindungsstueck.
  // Die Naht wird Etappen-Ende (Nacht), Naechte und Abschnitts-Einstellungen von B bleiben. Gespeichert wird erst per 💾.
  async function appendTour(id) {
    const j = await fetch(`/api/trips/${id}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!j) { setTourState("⚠ Tour nicht gefunden."); return; }
    const t = j.trip, other = ((t.plan && t.plan.pts) || t.stops || []).map((p) => ({ ...p }));
    const m = ImportPlan.merge(pts, other, 25, "end");
    if (!m) { setTourState(pts.length >= 25 ? "⚠ Eure Planung hat schon 25 Punkte – mehr geht nicht." : "⚠ Nichts anzuhängen."); return; }
    applyState({ ...tourState(), pts: m.points });
    tourDirty();
    $("pl-tours").hidden = true; $("pl-topen").setAttribute("aria-expanded", "false");
    setTourState(`✓ „${t.name}“ angehängt (${m.added} Punkt${m.added > 1 ? "e" : ""}) – „${PlanText.label(m.points[m.at - 1])}“ ist jetzt Etappen-Ende. `
      + `Prüfen, dann „💾 Speichern“ – das schreibt in ${tourId ? "die geöffnete Tour (soll sie bleiben, vorher „Kopie“ öffnen)" : "eine neue Tour"}.`, true);
    if (pts.length >= 2) doPlan();
  }
  // Tour aus dem Katalog (0.89.0, #97): /?katalog=<slug> holt die Punkte, geplant wird mit dem eigenen Fahrzeug. ab = Ort,
  // von dem es losgeht: kommt als neuer Start davor, der alte Start wird bei langer Anfahrt zum Etappen-Ende.
  async function openCatalog(slug, ab) {
    const j = await fetch(`/api/touren/${encodeURIComponent(slug)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!j) { setTourState("⚠ Diese Katalogtour gibt es nicht mehr."); return; }
    let list = j.pts, note = "";
    if (ab) {
      const r = await fetch(`/api/geocode?q=${encodeURIComponent(ab)}`).catch(() => null);
      const hits = r ? await r.json().catch(() => null) : null;
      const h = r && r.ok && Array.isArray(hits) && (hits.find((x) => x.in_area) || hits[0]);
      if (h) {
        list = PlanText.withApproach(list, { lat: h.lat, lon: h.lon, name: h.name });
        note = ` Anfahrt ab „${PlanText.label(list[0]).split(",")[0]}“ – falscher Ort? Den ersten Punkt im Planer ersetzen.`;
      } else note = ` „${ab}“ haben wir nicht gefunden – bitte euren Start oben selbst suchen.`;
    }
    applyState({ pts: list, mode: "fast" });
    $("pl-tname").value = j.titel;
    tourDirty();
    setTourState(`✓ „${j.titel}“ aus dem Katalog geladen.${note} Mit „💾 Speichern“ wird es eure Tour.`, true);
    doPlan();   // gleich planen (geprueft wird erst per Knopf)
  }
  // Tour als JSON (1.2.0): dasselbe Format wie die Schnittstelle, umgerechnet und geprueft auf dem Server (tourjson.py)
  async function tourJson(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : `Fehler ${r.status}`);
    return j;
  }
  async function saveJson() {
    if (pts.length < 2) { setTourState("Zum Sichern mindestens Start und Ziel setzen.", true); return; }
    const name = ($("pl-tname").value || "").trim() || autoName(), st = tourState();
    try {
      const j = await tourJson("/api/tour-json", JSON.stringify({ name, fahrzeug: store.active, planer: { ...st, budget: undefined, reise: undefined,
        pts: st.pts.map(({ lat, lon, name: n, custom, auto, stop, nights, fix, stay, mode }) => ({ lat, lon, name: n, custom, auto, stop, nights, fix, stay, mode })) } }));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([`${JSON.stringify(j, null, 2)}\n`], { type: "application/json" }));
      a.download = `${ReiseTitel.fileName(name)}.json`; document.body.appendChild(a); a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
      setTourState("✓ Als JSON gesichert. In der Datei stehen Namen und Koordinaten eurer Ziele – vor dem Weitergeben ansehen.", true);
    } catch (e) { setTourState(`⚠ ${e.message}`, true); }
  }
  async function openJson(file) {
    if (file.size > 64 * 1024) { setTourState("⚠ Die Datei ist zu groß – eine Tour hat höchstens 64 KB.", true); return; }
    if (tourDirtyFlag && pts.length && !confirm("Ungespeicherte Änderungen verwerfen und die Datei öffnen?")) return;
    const sig = JSON.stringify(tourState());
    setTourState("Datei wird gelesen, Orte werden gesucht …", true);
    try {
      const j = await tourJson("/api/tour-json/oeffnen", file);
      if (j.stand === "rueckfrage") {
        const z = j.unklar.map((u) => `Ziel ${u.ziel} „${u.ort}“ ${u.treffer.length ? `ist mehrdeutig (${u.treffer.slice(0, 3).map((t) => t.name).join(" | ")})` : "finden wir nicht"}`);
        throw new Error(`${z.join("; ")}. Schreibt den Ort in der Datei genauer oder gebt „lat“ und „lon“ an.`);
      }
      // waehrend der Ortssuche weitergeplant: nichts ueberschreiben
      if (JSON.stringify(tourState()) !== sig) throw new Error("Eure Planung hat sich inzwischen geändert – bitte die Datei noch einmal öffnen.");
      applyState(j.planer);
      tourId = null; naviId = null; savedSnap = null;   // immer eine neue Tour, vorhandene bleiben unberuehrt
      $("pl-tname").value = j.name;
      tourDirty();
      const fz = j.fahrzeug && j.fahrzeug !== store.active ? [`Gesichert mit Fahrzeug „${j.fahrzeug}“, geplant wird mit „${store.active}“.`] : [];
      setTourState([`✓ „${j.name}“ geöffnet.`, ...j.hinweise, ...fz, "Mit „💾 Speichern“ wird es eure Tour."].join(" "), true);
      doPlan();
    } catch (e) { setTourState(`⚠ ${e.message}`, true); }
  }
  // Ort von der Wellness-Karte (#158): /?dazu=<lat,lon>. Erst auf Knopfdruck einfügen – vorher lässt sich eine gespeicherte
  // Tour öffnen oder der Entwurf wiederherstellen, sonst landete der Ort in einer leeren Planung.
  function offerPlace(w) {
    const box = $("pl-dazu"), say = document.createElement("span"), add = document.createElement("button"), no = document.createElement("button");
    say.textContent = `📍 „${w.name}“ in eine Tour übernehmen: erst eure Tour öffnen oder den Entwurf wiederherstellen, dann einfügen. Ohne Tour beginnt damit eine neue. `;
    Object.assign(add, { type: "button", className: "ghost small", textContent: "➕ Hier einfügen" });
    Object.assign(no, { type: "button", className: "linkbtn", textContent: "verwerfen" });
    no.addEventListener("click", () => { box.hidden = true; });
    add.addEventListener("click", () => {
      if (window.planner.hasPoint({ ...w, osm: w.poi.osm })) { say.textContent = `„${w.name}“ ist schon in der Tour. `; return; }
      if (pts.length >= 25) { say.textContent = "Die Tour hat schon 25 Punkte – mehr geht nicht. "; return; }
      pts.splice(CampFilter.insertIndex(pts, w), 0, w);
      draw(); needReplan(); tourDirty();
      box.hidden = true;
      setTourState(`✓ „${w.name}“ eingefügt – jetzt ${pts.length < 2 ? "Start und Ziel ergänzen" : "die Route planen"}.`, true);
    });
    box.replaceChildren(say, add, " ", no);
    box.hidden = false;
  }
  const dt = (s) => (s ? new Date(s).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }) : "");
  async function listTours() {
    const box = $("pl-tours");
    const head = `<div class="pl-tours-h"><b>📂 Meine Touren</b><button type="button" class="pl-tclose" data-tclose aria-label="Meine Touren zuklappen" title="Zuklappen">✕</button></div>`;
    box.innerHTML = `${head}<p class="hint">lädt …</p>`;
    const list = await fetch("/api/trips").then((r) => (r.ok ? r.json() : [])).catch(() => []);
    box.innerHTML = head + (list.length ? `<ul>${list.map((t) => `<li class="${t.id === tourId ? "cur" : ""}">
        <span class="tn"><b>${esc(t.name)}</b><small>${esc(t.from || "")} → ${esc(t.to || "")} · ${t.stages} Etappe${t.stages > 1 ? "n" : ""} · ${dt(t.updated)}${t.package && t.package.state === "ready" ? ` · 📱 Paket ${(t.package.size / 1e9).toLocaleString("de-DE", { maximumFractionDigits: 1 })} GB auf dem Server` : ""}${t.analysis ? " · 📊 Analyse gespeichert" : ""}</small></span>
        <span class="ta"><button type="button" class="ghost small" data-topen="${t.id}">Öffnen</button>
        <button type="button" class="ghost small" data-tcopy="${t.id}" title="Als neue Tour kopieren">Kopie</button>
        ${pts.length >= 2 && t.id !== tourId && window.ImportPlan ? `<button type="button" class="ghost small" data-tappend="${t.id}" title="Diese Tour hinten an eure geöffnete Planung hängen – zusammen eine Reise">➕ Anhängen</button>` : ""}
        <button type="button" class="ghost small" data-tver="${t.id}" title="Frühere Stände">🕘</button>
        ${t.package && t.package.state === "ready" ? `<button type="button" class="ghost small" data-tpkdel="${t.id}" title="Nur das Navi-Paket vom Server löschen (Platz auf dem Server) – die Tour bleibt">Paket löschen</button>` : ""}
        <button type="button" class="ghost small" data-tdel="${t.id}" title="Löschen">🗑</button></span>
        <div class="tver" data-tvbox="${t.id}" hidden></div></li>`).join("")}</ul>`
      : `<p class="hint">Noch keine gespeicherten Touren – oben planen und „💾 Speichern“.</p>`);
  }
  if (tourBar) {
    // „Im Planer öffnen“ aus „Mein Konto“ kommt als /?tour=<id> – Planer aufklappen, Tour laden, Adresse aufräumen
    const tq = new URLSearchParams(location.search).get("tour");
    if (tq && /^[0-9a-f]{12}$/.test(tq)) {   // wie trips.ID_RE
      history.replaceState(null, "", location.pathname);
      const card = document.getElementById("planner-card");
      if (card) { card.open = true; card.scrollIntoView({ block: "start" }); }
      setTimeout(() => openTour(tq), 0);
    }
    const kat = new URLSearchParams(location.search).get("katalog");
    if (TOURAKEL && kat && /^[a-z0-9-]{1,60}$/.test(kat)) {
      const ab = (new URLSearchParams(location.search).get("ab") || "").trim().slice(0, 120);
      history.replaceState(null, "", location.pathname);
      const card = document.getElementById("planner-card");
      if (card) { card.open = true; card.scrollIntoView({ block: "start" }); }
      setTimeout(() => openCatalog(kat, ab), 0);
    }
    const dazu = TOURAKEL && PlanText.dazu(location.search);
    if (dazu) {
      history.replaceState(null, "", location.pathname);
      const card = document.getElementById("planner-card");
      if (card) { card.open = true; card.scrollIntoView({ block: "start" }); }
      offerPlace(dazu);
    }
    $("pl-tsave").addEventListener("click", () => saveTour());
    $("pl-tname").addEventListener("input", () => tourDirty());
    // geteilt wird der gespeicherte Stand – ungespeicherte Änderungen erst speichern
    $("pl-tshare").addEventListener("click", () => {
      if (!tourId || tourDirtyFlag || !window.Teilen) { $("pl-tstate").textContent = "Erst „💾 Speichern“ – geteilt wird die gespeicherte Tour."; return; }
      window.Teilen.open(tourId, $("pl-tname").value);
    });
    $("pl-tjson").addEventListener("click", saveJson);
    $("pl-tjsonin").addEventListener("click", () => $("pl-tjsonfile").click());
    $("pl-tjsonfile").addEventListener("change", (e) => {
      const f = e.target.files[0];
      if (f) openJson(f).finally(() => { e.target.value = ""; });   // dieselbe Datei noch einmal waehlen loest sonst nichts aus
    });
    $("pl-topen").addEventListener("click", () => {
      const box = $("pl-tours"), open = box.hidden;
      box.hidden = !open; $("pl-topen").setAttribute("aria-expanded", String(open));
      if (open) listTours();
    });
    // Menue „⋯“ (#115): nach jeder Aktion zu, auch bei Klick daneben oder Escape
    const tmenu = $("pl-tmenu");
    tmenu.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { tmenu.open = false; }));
    document.addEventListener("click", (e) => { if (tmenu.open && !tmenu.contains(e.target)) tmenu.open = false; });
    tmenu.addEventListener("keydown", (e) => { if (e.key === "Escape" && tmenu.open) { tmenu.open = false; tmenu.querySelector("summary").focus(); } });
    $("pl-tours").addEventListener("click", async (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.hasAttribute("data-tclose")) { $("pl-tours").hidden = true; $("pl-topen").setAttribute("aria-expanded", "false"); }
      else if (b.dataset.topen) openTour(b.dataset.topen);
      else if (b.dataset.tcopy) {
        const r = await fetch(`/api/trips/${b.dataset.tcopy}/copy`, { method: "POST" });
        if (!r.ok) alert((await r.json().catch(() => ({}))).detail || "Kopieren nicht möglich.");
        listTours();
      }
      else if (b.dataset.tappend) await appendTour(b.dataset.tappend);
      else if (b.dataset.tpkdel) {   // nur das Paket, die Tour bleibt
        if (!confirm("Navi-Paket vom Server löschen? Die Tour bleibt; aufs Handy schon geladene Pakete bleiben dort. Neu senden geht jederzeit.")) return;
        const r = await fetch(`/api/trips/${b.dataset.tpkdel}/package`, { method: "DELETE" });
        if (!r.ok) alert((await r.json().catch(() => ({}))).detail || "Löschen nicht möglich.");
        listTours();
      } else if (b.dataset.tdel) {
        if (!confirm("Tour löschen? Ein Offline-Paket dieser Reise im Navi wird ebenfalls gelöscht.")) return;
        await fetch(`/api/trips/${b.dataset.tdel}`, { method: "DELETE" });
        if (b.dataset.tdel === tourId) { tourId = null; naviId = null; setTourState("gelöscht – aktuelle Planung ist nicht mehr gespeichert"); }
        listTours();
      } else if (b.dataset.tver) {
        const vb = $("pl-tours").querySelector(`[data-tvbox="${b.dataset.tver}"]`);
        vb.hidden = !vb.hidden;
        if (vb.hidden) return;
        const j = await fetch(`/api/trips/${b.dataset.tver}/versions`).then((r) => r.json()).catch(() => ({ versions: [] }));
        vb.innerHTML = j.versions.length ? j.versions.map((v) => `<div>${dt(v.updated)} · ${esc(v.name || "")} · ${v.stops} Ziele
          <button type="button" class="linkbtn" data-trestore="${b.dataset.tver}" data-v="${v.v}">zurückholen</button></div>`).join("")
          : `<p class="hint">Noch keine früheren Stände.</p>`;
      } else if (b.dataset.trestore) {
        if (!confirm("Diesen früheren Stand zurückholen? Der jetzige bleibt als Version erhalten.")) return;
        const r = await fetch(`/api/trips/${b.dataset.trestore}/restore`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ v: b.dataset.v }) });
        if (r.ok) { tourDirtyFlag = false; openTour(b.dataset.trestore); }
      }
    });
    // Entwurf von vorhin anbieten (nur wenn wirklich etwas drin ist)
    try {
      const d = JSON.parse(localStorage.getItem(DRAFT) || "null");
      if (d && d.state && d.state.pts && d.state.pts.length) {
        const box = $("pl-draft");
        box.innerHTML = `📝 Ungespeicherter Entwurf vom ${new Date(d.at).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}`
          + ` (${d.state.pts.length} Punkte${d.name ? `, „${esc(d.name)}“` : ""}) <button type="button" class="ghost small" data-draft="1">Wiederherstellen</button>`
          + ` <button type="button" class="linkbtn" data-draft="0">verwerfen</button>`;
        box.hidden = false;
        box.addEventListener("click", (e) => {
          const b = e.target.closest("[data-draft]");
          if (!b) return;
          if (b.dataset.draft === "1") {
            applyState(d.state); tourId = d.id || null; naviId = tourId; $("pl-tname").value = d.name || "";
            tourDirty(); if ($("planner-card")) $("planner-card").open = true;
          } else { try { localStorage.removeItem(DRAFT); } catch { /* egal */ } }
          box.hidden = true;
        });
      }
    } catch { /* kaputter Entwurf – ignorieren */ }
    // Seite verlassen mit ungespeicherten Aenderungen: der Entwurf ist sicher, trotzdem kurz nachfragen
    window.addEventListener("beforeunload", (e) => { if (tourDirtyFlag && tourId) { e.preventDefault(); e.returnValue = ""; } });
  }

  /* ------------------------------------------------ Eckdaten aus einem GPX-Import (nur Tourakel)
     Start, Ziel, Etappen-Enden („Nacht“) und Zwischenpunkte der importierten Tour in den Planer – geplant wird dann
     mit dem eigenen Fahrzeugprofil, die importierte Tour bleibt als Geisterstrecke zum Vergleich (static-tourakel/tourakel.js). */
  const impBox = TOURAKEL && $("pl-import-box");
  if (impBox && window.ImportPlan) {
    const IR = () => window.importRoute;
    const syncImp = () => { impBox.hidden = !(IR() && IR().snap()); };
    document.addEventListener("import-changed", () => { syncImp(); $("pl-import-st").textContent = DEFAULT_ST; });
    syncImp();
    // keine Rueckfrage (confirm) – unterdrueckt der Browser Dialoge, gilt sie stumm als „Abbrechen“ und der Knopf
    // wirkte tot. Stattdessen sofort uebernehmen und „↩ Rückgängig“ anbieten (alter Planer-Stand samt Tour-Bezug).
    let undo = null;
    const st = $("pl-import-st");
    const DEFAULT_ST = "Start, Ziel, Etappen und Zwischenpunkte der importierten Tour – danach mit eurem Fahrzeug neu planen.";
    // gibt es schon eine eigene Planung, wird der Import EINGEFUEGT (eigener Start/Ziel bleiben);
    // „alles ersetzen“ uebernimmt wie ohne Planung nur die Punkte des Imports.
    impHook = () => {
      const ins = pts.length > 0;
      $("pl-import").textContent = ins ? "📥 Import in Planung einfügen" : "📥 Eckdaten aus Import übernehmen";
      $("pl-import").title = ins ? "Eure Punkte bleiben – die Punkte der importierten Tour kommen an passender Stelle dazwischen" : "";
      $("pl-import-replace").hidden = !ins;
      // feste Stelle statt kleinstem Umweg – Etappe fuer Etappe aus mehreren GPX zusammensetzen
      $("pl-import-end").hidden = $("pl-import-start").hidden = pts.length < 2;
    };
    impHook();
    const nm = (p) => (p ? (p.name || "").split(",")[0] || `${(+p.lat).toFixed(3)}, ${(+p.lon).toFixed(3)}` : "");
    const pickBox = $("pl-import-pick");
    let cand = [];
    const closePick = () => { pickBox.hidden = true; pickBox.innerHTML = ""; $("pl-import-sel").setAttribute("aria-expanded", "false"); };
    // chosen: nur die in „Punkte auswählen …“ angehakten Punkte statt aller
    function doImport(replace, chosen, where = "auto") {
      try {
        const s = IR() && IR().snap();
        if (!s) { st.textContent = "Keine importierte Tour gefunden – bitte die GPX nochmal ablegen."; return; }
        const r = chosen
          ? { points: chosen.map((p, k) => ({ ...p, stop: p.stop && k > 0 && k < chosen.length - 1 })), source: "sel", cut: false }
          : ImportPlan.pick(s.track, { stageEnds: s.stageEnds, wpts: s.wpts, places: s.places, max: 25 });
        if (chosen && !chosen.length) { st.textContent = "Bitte mindestens einen Punkt anhaken."; return; }
        if (chosen && !pts.length && chosen.length < 2) { st.textContent = "Für eine neue Planung mindestens zwei Punkte anhaken (Start und Ziel)."; return; }
        if (r.points.length < (chosen ? 1 : 2)) { st.textContent = "Die importierte Tour ist zu kurz zum Übernehmen."; return; }
        closePick();
        const before = pts.length ? { state: tourState(), tourId, naviId, savedSnap, name: tourBar ? $("pl-tname").value : "" } : null;
        let msg;
        if (pts.length && !replace) {
          const m = ImportPlan.merge(pts, r.points, 25, where);
          if (!m) {
            st.textContent = pts.length >= 25 ? "Eure Planung hat schon 25 Punkte – mehr geht nicht."
              : "Nichts einzufügen – die Punkte der importierten Tour liegen schon in eurer Planung.";
            return;
          }
          undo = before;
          applyState({ ...tourState(), pts: m.points });
          if (tourBar) tourDirty();   // eigene Tour bleibt dieselbe (gleicher Name, gleiche gespeicherte Tour)
          const a = m.points[m.at - 1], b = m.points[m.at + m.added];
          const n = `${m.added} Punkt${m.added > 1 ? "e" : ""} der importierten Tour`;
          if (where === "end" || where === "start") msg = `✓ ${n} ${where === "end" ? `hinten angehängt – „${nm(a)}“` : `vorne angefügt – „${nm(b)}“`}`
            + " ist jetzt Etappen-Ende (Nacht). Dann „Planen & prüfen“.";
          else msg = `✓ ${n} eingefügt${a && b ? ` zwischen „${nm(a)}“ und „${nm(b)}“`
            : a ? ` hinter „${nm(a)}“` : b ? ` vor „${nm(b)}“` : ""}${m.reversed ? " (in umgekehrter Richtung)" : ""}. Euer Start und Ziel bleiben – dann „Planen & prüfen“.`;
        } else {
          undo = before;
          applyState({ pts: r.points, mode: $("pl-mode").value, nights: nightSel ? nightSel.value : null });
          if (tourBar) {   // neue Tour – eine geoeffnete gespeicherte Tour wird nicht ueberschrieben
            tourId = null; naviId = null; savedSnap = null;
            $("pl-tname").value = (s.name || "").slice(0, 80);
            tourDirty();
          }
          const vias = r.points.length - 2 - r.points.filter((p) => p.stop).length, nights = r.points.filter((p) => p.stop).length;
          msg = `✓ übernommen: Start, Ziel${nights ? `, ${nights} Nacht${nights > 1 ? "-Punkte" : "-Punkt"}` : ""}${vias
            ? `, ${vias} Zwischenpunkt${vias > 1 ? "e" : ""} ${r.source === "wpt" ? "aus den Wegpunkten der GPX" : r.source === "sel" ? "(ausgewählt)" : "entlang der Strecke"}` : ""}${
            r.cut ? " (gekürzt – höchstens 25 Punkte)" : ""}. Prüfen, verschieben oder löschen – dann „Planen & prüfen“.`;
        }
        setPick(false);
        st.textContent = msg;
        if (undo) {
          const u = document.createElement("button");
          u.type = "button"; u.className = "linkbtn"; u.id = "pl-import-undo";
          u.textContent = "↩ Rückgängig (vorherige Punkte)";
          st.append(" ", u);
        }
      } catch (e) {
        st.textContent = `⚠ Übernehmen ging nicht: ${e && e.message ? e.message : e}`;
        console.error(e);
      }
    }
    // „Punkte auswählen …“: alle Punkte des Imports als Haekchen-Liste; mit eigener Planung erst mal keiner angehakt
    $("pl-import-sel").addEventListener("click", () => {
      if (!pickBox.hidden) { closePick(); return; }
      const s = IR() && IR().snap();
      if (!s) { st.textContent = "Keine importierte Tour gefunden – bitte die GPX nochmal ablegen."; return; }
      cand = ImportPlan.pick(s.track, { stageEnds: s.stageEnds, wpts: s.wpts, places: s.places, max: 25 }).points;
      const on = pts.length ? "" : " checked";
      const tag = (p, i) => (i === 0 ? "Start" : i === cand.length - 1 ? "Ziel" : p.stop ? "Nacht" : "Zwischenpunkt");
      pickBox.innerHTML = `<div class="pip-head"><b>Punkte der importierten Tour</b>
        <button type="button" class="linkbtn" data-pip-all="1">alle</button><button type="button" class="linkbtn" data-pip-all="0">keine</button></div>
        <ul>${cand.map((p, i) => `<li><label><input type="checkbox" data-pip="${i}"${on}> <span class="pip-tag">${tag(p, i)}</span> ${esc(nm(p))}</label></li>`).join("")}</ul>
        <button type="button" class="ghost small" id="pl-import-take">✓ Ausgewählte ${pts.length ? "einfügen" : "übernehmen"}</button>`;
      pickBox.hidden = false;
      $("pl-import-sel").setAttribute("aria-expanded", "true");
    });
    pickBox.addEventListener("click", (e) => {
      const all = e.target.closest("[data-pip-all]");
      if (all) pickBox.querySelectorAll("input[data-pip]").forEach((c) => { c.checked = all.dataset.pipAll === "1"; });
      if (e.target.closest("#pl-import-take")) {
        const sel = [...pickBox.querySelectorAll("input[data-pip]:checked")].map((c) => cand[+c.dataset.pip]).filter(Boolean);
        doImport(false, sel);
      }
    });
    document.addEventListener("import-changed", closePick);
    $("pl-import").addEventListener("click", () => doImport(false));
    $("pl-import-replace").addEventListener("click", () => doImport(true));
    $("pl-import-end").addEventListener("click", () => doImport(false, null, "end"));
    $("pl-import-start").addEventListener("click", () => doImport(false, null, "start"));
    st.addEventListener("click", (e) => {
      if (!e.target.closest("#pl-import-undo") || !undo) return;
      const u = undo; undo = null;
      applyState(u.state);
      if (tourBar) { tourId = u.tourId; naviId = u.naviId; savedSnap = u.savedSnap; $("pl-tname").value = u.name; tourDirty(); }
      st.textContent = "↩ Vorherige Punkte wiederhergestellt.";
    });
  }

  fetch("/api/plan/status").then((r) => r.json()).then((s) => {
    $("pl-area").textContent = s.area;
    if (!s.ok) { $("pl-off").hidden = false; $("pl-go").dataset.off = "1"; }
  }).catch(() => {});
  draw();
})();

/* Handy im Modus "Desktop-Website": Seite wird winzig zweispaltig – kurzer Tipp oben */
(function () {
  try {
    const phone = window.matchMedia("(pointer: coarse)").matches && Math.min(screen.width, screen.height) < 600;
    if (!phone || window.innerWidth < 900 || sessionStorage.getItem("deskHint")) return;
    const d = document.createElement("div");
    d.className = "desk-hint";
    d.innerHTML = "📱 Tipp: Im Browser-Menü (⋮) „Desktop-Website“ ausschalten – dann passt die Seite aufs Handy.<button type=button>OK</button>";
    d.querySelector("button").onclick = () => { d.remove(); try { sessionStorage.setItem("deskHint", "1"); } catch {} };
    document.body.prepend(d);
  } catch { /* nur Komfort */ }
})();


