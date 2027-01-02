/* Seite /ausflug (1.4.0): Rad- und Wandertouren planen, speichern, mit einer Womo-Reise verknüpfen. Gerechnet wird in ausflug.py. */
(function () {
  const A = window.AusflugLink, MAX = 15;
  const $ = (id) => document.getElementById(id);
  const el = (tag, props, ...kids) => { const n = Object.assign(document.createElement(tag), props || {}); n.append(...kids.filter((k) => k)); return n; };
  const farbe = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  let punkte = [], art = "rad", id = null, erg = null, lauf = null, warten = 0, dirty = false;

  const map = L.map("au-map", { zoomSnap: 0.5 }).fitBounds([[47.3, 5.9], [55, 15]]);
  // ohne Referer blockt OSM die Kacheln (403)
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, referrerPolicy: "strict-origin-when-cross-origin",
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-Mitwirkende</a>' }).addTo(map);
  const orteLayer = L.layerGroup().addTo(map), strecke = L.layerGroup().addTo(map), marker = L.layerGroup().addTo(map);

  const name = (p, i) => p.name || `Punkt ${i + 1}`;
  const status = (t) => { $("au-state").textContent = t; };
  const fehler = (t) => { $("au-err").textContent = t || ""; $("au-err").hidden = !t; };
  const grund = async (r) => { const j = await r.json().catch(() => ({})); return typeof j.detail === "string" ? j.detail : `Das hat nicht geklappt (Fehler ${r.status}).`; };
  const zustand = () => ({ punkte: punkte.map((p) => ({ lat: p.lat, lon: p.lon, name: p.name || "" })), art, stufe: Number($("au-stufe").value), runde: $("au-runde").checked });

  function geaendert() { dirty = true; if (id) status("ungespeicherte Änderungen"); }

  /* ---- Punkte */
  function zeichnen() {
    marker.clearLayers();
    punkte.forEach((p, i) => {
      const letzter = i === punkte.length - 1 && i > 0 && !$("au-runde").checked;
      const kl = i === 0 ? "start" : letzter ? "ziel" : "";
      L.marker([p.lat, p.lon], { draggable: true, title: name(p, i), icon: L.divIcon({ className: "", iconSize: [28, 28], iconAnchor: [14, 14],
        html: `<div class="au-pin ${kl}">${i + 1}</div>` }) })
        .on("dragend", (e) => { const ll = e.target.getLatLng(); Object.assign(p, { lat: ll.lat, lon: ll.lng, name: "" }); benennen(p); neu(); })
        .addTo(marker);
    });
    $("au-punkte").replaceChildren(...punkte.map((p, i) => {
      const b = (text, label, fn, aus) => { const x = el("button", { type: "button", className: "ghost small", textContent: text, title: label, disabled: !!aus }); x.setAttribute("aria-label", `${name(p, i)}: ${label}`); x.addEventListener("click", fn); return x; };
      return el("li", {}, el("span", { textContent: name(p, i) }),
        b("↑", "nach oben", () => { punkte.splice(i - 1, 0, ...punkte.splice(i, 1)); neu(); }, i === 0),
        b("↓", "nach unten", () => { punkte.splice(i + 1, 0, ...punkte.splice(i, 1)); neu(); }, i === punkte.length - 1),
        b("✕", "entfernen", () => { punkte.splice(i, 1); neu(); }));
    }));
    $("au-save").disabled = punkte.length < 2;
  }
  async function benennen(p) {
    const lat = p.lat, lon = p.lon;
    const j = await fetch(`/api/place?lat=${lat}&lon=${lon}`).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
    if (j.name && !p.name && p.lat === lat && p.lon === lon) { p.name = j.name; zeichnen(); }
  }
  function dazu(lat, lon, nm) {
    if (punkte.length >= MAX) { fehler(`Höchstens ${MAX} Punkte.`); return; }
    const p = { lat, lon, name: nm || "" };
    punkte.push(p);
    if (!nm) benennen(p);
    neu();
  }
  // Ist ein Popup offen, schließt der Tipp daneben nur das Popup – sonst entstünde dabei ein ungewollter Punkt
  let popupOffen = false;
  map.on("preclick", () => { popupOffen = !!document.querySelector("#au-map .leaflet-popup"); });
  map.on("click", (e) => { if (popupOffen) return; const ll = e.latlng.wrap(); dazu(ll.lat, ll.lng); });

  /** Ort an einer Stelle einsetzen: "start" ersetzt nichts, sondern kommt davor, "ende" dahinter, "weg" an die Stelle mit dem kleinsten Umweg */
  function einsetzen(p, wo) {
    if (punkte.length >= MAX) { fehler(`Höchstens ${MAX} Punkte.`); return; }
    const i = wo === "start" ? 0 : wo === "ende" ? punkte.length : A.stelle(punkte, p, $("au-runde").checked);
    const neuer = { lat: p.lat, lon: p.lon, name: p.name || "" };
    punkte.splice(i, 0, neuer);
    if (!neuer.name) benennen(neuer);
    map.closePopup(); neu();
  }

  /* ---- Orte im Ausschnitt: antippen, ansehen, in den Ausflug übernehmen */
  const OICON = { Aussichtspunkt: "🔭", Aussichtsturm: "🔭", Museum: "🏛", "Burg/Schloss": "🏰", Festung: "🏰", Ruine: "🏚", Kloster: "⛪", Wasserfall: "💧", Pass: "⛰️",
    Gipfel: "🏔", Badestelle: "🏖", Tierpark: "🦌", Leuchtturm: "🗼", Picknickplatz: "🧺", "Café": "☕", Biergarten: "🍺", "Eiscafé": "🍦" };
  const GICON = { sehen: "⭐", essen: "🍽", wasser: "🚰", platz: "🏕" }, ORTE_ZOOM = 12;
  const gruppen = () => [...document.querySelectorAll("[data-orte][aria-pressed=true]")].map((b) => b.dataset.orte);
  let orteLauf = null, orteT = 0;
  function ortPopup(o) {
    const x = o.flags || {}, titel = o.name || o.label, wiki = /^([a-z]{2,3}):(.+)$/.exec(x.wikipedia || "");
    const knopf = (text, wo) => { const b = el("button", { type: "button", className: "dc-btn", textContent: text }); b.addEventListener("click", () => einsetzen({ ...o, name: titel }, wo)); return b; };
    const m = Number.parseFloat(o.ele);
    return window.DetailCard.card(o, { icon: OICON[o.label] || GICON[o.gruppe], title: titel, chips: [o.label], meta: Number.isFinite(m) ? `${Math.round(m).toLocaleString("de-DE")} m` : "",
      hours: x.hours || "", phone: x.phone, website: x.website, email: x.email, services: [],
      more: wiki ? [{ href: `https://${wiki[1]}.wikipedia.org/wiki/${encodeURIComponent(wiki[2].replace(/ /g, "_"))}`, text: "Wikipedia ↗" }] : [],
      actions: punkte.length ? [punkte.length > 1 ? knopf("➕ In den Ausflug", "weg") : null, knopf(punkte.length > 1 ? "Als letztes Ziel" : "➕ Als Ziel", "ende"), knopf("Als Start", "start")]
        : [knopf("➕ Als Start", "start")] });
  }
  function orteLaden() {
    clearTimeout(orteT);
    orteT = setTimeout(async () => {
      if (orteLauf) orteLauf.abort();
      const g = gruppen(), info = $("au-orte-info");
      if (!g.length || map.getZoom() < ORTE_ZOOM) { orteLayer.clearLayers(); info.textContent = g.length ? "Zoomt weiter hinein, dann erscheinen Orte." : ""; return; }
      const ich = new AbortController(), b = map.getBounds();
      orteLauf = ich;
      try {
        const box = [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()].map((x) => x.toFixed(5)).join(",");
        const r = await fetch(`/api/ausflug/orte?box=${box}&gruppen=${g.join(",")}`, { signal: ich.signal });
        if (!r.ok) throw new Error(await grund(r));
        const j = await r.json();
        if (orteLauf !== ich) return;
        // ein offenes Popup bleibt stehen (die Karte rückt beim Öffnen selbst und lädt dadurch neu)
        orteLayer.eachLayer((m) => { if (!m.isPopupOpen()) orteLayer.removeLayer(m); });
        const da = new Set(orteLayer.getLayers().map((m) => m.osm));
        for (const o of j.orte) {
          if (da.has(o.osm)) continue;
          const m = L.marker([o.lat, o.lon], { title: o.name || o.label, zIndexOffset: -500, icon: L.divIcon({ className: "", iconSize: [28, 28], iconAnchor: [14, 14],
            html: `<div class="au-ort">${OICON[o.label] || GICON[o.gruppe]}</div>` }) }).bindPopup(() => ortPopup(o), { maxWidth: 320 });
          m.osm = o.osm; m.addTo(orteLayer);
        }
        info.textContent = j.mehr ? "Hier gibt es noch mehr. Zoomt hinein, um alle zu sehen." : j.orte.length ? "" : "Hier ist nichts Passendes eingetragen.";
      } catch (e) { if (e.name !== "AbortError" && orteLauf === ich) info.textContent = e instanceof TypeError ? "Die Orte lassen sich gerade nicht laden." : e.message; }
    }, 250);
  }
  document.querySelectorAll("[data-orte]").forEach((b) => { b.addEventListener("click", () => {
    b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true")); map.closePopup(); orteLaden();
  }); });
  map.on("moveend", orteLaden);

  /* ---- Rechnen: kurz nach der letzten Änderung, ein alter Lauf wird abgebrochen */
  function leeren() { erg = null; strecke.clearLayers(); $("au-erg").hidden = true; $("au-gpx").disabled = true; }
  function neu() { geaendert(); zeichnen(); planen(400); }
  function planen(ms, einpassen) {
    clearTimeout(warten); if (lauf) lauf.abort();
    leeren(); fehler("");
    if (punkte.length >= 2) warten = setTimeout(() => rechnen(einpassen), ms);
  }
  async function rechnen(einpassen) {
    const ich = new AbortController();
    lauf = ich;
    try {
      const r = await fetch("/api/ausflug/plan", { method: "POST", headers: { "Content-Type": "application/json" }, signal: ich.signal,
        body: JSON.stringify({ ...zustand(), name: $("au-name").value }) });
      if (!r.ok) throw new Error(await grund(r));
      const j = await r.json();
      if (lauf !== ich) return;
      erg = j; zeigen(einpassen);
    } catch (e) { if (e.name !== "AbortError" && lauf === ich) fehler(e instanceof TypeError ? "Keine Verbindung. Bitte noch einmal versuchen." : e.message); }
  }
  function zeigen(einpassen) {
    strecke.clearLayers();
    const l = L.polyline(erg.linie, { color: "#fff", weight: 8, opacity: 0.8, interactive: false }).addTo(strecke);
    L.polyline(erg.linie, { color: "#1c6dd0", weight: 4, interactive: false }).addTo(strecke);
    // breite unsichtbare Linie zum Antippen: Zwischenpunkt an dieser Stelle, danach verschiebbar
    L.polyline(erg.linie, { color: "#000", opacity: 0, weight: 22, bubblingMouseEvents: false }).addTo(strecke)
      .bindTooltip("Antippen setzt hier einen Zwischenpunkt", { sticky: true })
      .on("click", (e) => { const ll = e.latlng.wrap(); if (document.querySelector("#au-map .leaflet-popup")) map.closePopup(); else einsetzen({ lat: ll.lat, lon: ll.lng }, "weg"); });
    for (const s of erg.schwer) L.polyline(s, { color: "#d6336c", weight: 5, interactive: false }).addTo(strecke);
    if (einpassen || !map.getBounds().contains(l.getBounds())) map.fitBounds(l.getBounds(), { padding: [30, 30] });
    $("au-erg").hidden = false; $("au-gpx").disabled = false;
    $("au-sum").textContent = `${A.ICON[art]} ${A.eckdaten(erg)}`;
    const w = erg.wege, teil = (x, t) => (x >= 0.05 ? `${A.km(x)} ${t}` : "");
    $("au-wege").textContent = [erg.hoechster != null ? `höchster Punkt ca. ${erg.hoechster.toLocaleString("de-DE")} m` : "", teil(w.fest, "befestigt"), teil(w.schotter, "Schotter"),
      teil(w.natur, "Naturweg"), teil(w.strasse, "davon auf Straßen")].filter(Boolean).join(" · ");
    $("au-hinweise").replaceChildren(...erg.hinweise.map((t) => el("li", { textContent: t })));
    profil();
  }
  function profil() {
    const box = $("au-profil"), P = erg.profil;
    box.replaceChildren();
    if (P.length < 2) return;
    const W = 600, H = 110, zs = P.map((p) => p[1]), lo = Math.min(...zs), hi = Math.max(...zs, lo + 50), ges = P[P.length - 1][0] || 1;
    const xy = P.map(([x, z]) => `${((x / ges) * W).toFixed(1)},${(H - 4 - ((z - lo) / (hi - lo)) * (H - 12)).toFixed(1)}`);
    const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), poly = document.createElementNS(ns, "polygon");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("preserveAspectRatio", "none"); svg.setAttribute("class", "au-svg"); svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Höhenprofil von ${lo} bis ${Math.max(...zs)} m`);
    poly.setAttribute("points", `0,${H} ${xy.join(" ")} ${W},${H}`); poly.setAttribute("fill", farbe("--accent") || "#1c6dd0"); poly.setAttribute("fill-opacity", "0.5");
    svg.append(poly);
    box.append(svg, el("p", { className: "hint au-ach" }, el("span", { textContent: `${lo.toLocaleString("de-DE")} bis ${Math.max(...zs).toLocaleString("de-DE")} m` }), el("span", { textContent: A.km(ges) })));
  }

  /* ---- Einstellungen */
  function setArt(a) {
    art = a;
    document.querySelectorAll("[data-art]").forEach((b) => { b.setAttribute("aria-pressed", String(b.dataset.art === a)); });
    $("au-stufe-f").hidden = a !== "fuss";
  }
  document.querySelectorAll("[data-art]").forEach((b) => { b.addEventListener("click", () => { if (art !== b.dataset.art) { setArt(b.dataset.art); neu(); } }); });
  $("au-stufe").addEventListener("change", neu);
  $("au-runde").addEventListener("change", neu);
  $("au-name").addEventListener("input", geaendert);
  $("au-tour").addEventListener("change", geaendert);

  /* ---- Ortssuche */
  $("au-suche").addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = $("au-q").value.trim(), ul = $("au-treffer");
    if (q.length < 2) return;
    ul.hidden = false; ul.replaceChildren(el("li", { className: "hint", textContent: "sucht …" }));
    try {
      const r = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`);
      if (!r.ok) throw new Error(await grund(r));
      const treffer = await r.json();
      ul.replaceChildren(...(treffer.length ? treffer.map((t) => {
        const b = el("button", { type: "button", textContent: t.in_area ? t.name : `${t.name} (außerhalb des Planungsgebiets)` });
        b.addEventListener("click", () => {
          ul.hidden = true; $("au-q").value = "";
          map.setView([t.lat, t.lon], Math.max(map.getZoom(), 13), { animate: false });
          dazu(t.lat, t.lon, t.name.split(",")[0].slice(0, 120));
        });
        return el("li", {}, b);
      }) : [el("li", { className: "hint", textContent: "Nichts gefunden. Setzt den Punkt auf der Karte." })]));
    } catch (err) { ul.replaceChildren(el("li", { className: "hint", textContent: err.message })); }
  });

  /* ---- Speichern, Öffnen, Liste */
  const verwerfen = () => !dirty || punkte.length === 0 || confirm("Ungespeicherte Änderungen verwerfen?");
  function setzen(a) {
    clearTimeout(warten); if (lauf) lauf.abort();
    id = a.id || null; punkte = a.punkte.map((p) => ({ ...p }));
    setArt(a.art); $("au-stufe").value = String(a.stufe); $("au-runde").checked = a.runde;
    $("au-name").value = a.id ? a.name : ""; $("au-tour").value = a.tour || "";
    if ($("au-tour").selectedIndex < 0) $("au-tour").value = "";
    dirty = false; status(""); zeichnen(); planen(0, true);
  }
  async function liste() {
    const r = await fetch("/api/ausfluege").catch(() => null);
    if (!r || !r.ok) { $("au-liste").replaceChildren(el("li", { className: "hint", textContent: "Die Liste lässt sich gerade nicht laden." })); return; }
    const alle = await r.json();
    $("au-liste").replaceChildren(...(alle.length ? alle.map((a) => {
      const auf = el("button", { type: "button", className: "au-auf" }, el("span", { textContent: `${A.ICON[a.art]} ${a.name}` }),
        el("small", { textContent: [A.eckdaten(a), a.tour_name ? `Reise: ${a.tour_name}` : ""].filter(Boolean).join(" · ") }));
      auf.addEventListener("click", () => { if (verwerfen()) { setzen(a); $("au-map").scrollIntoView({ block: "nearest" }); } });
      const weg = el("button", { type: "button", className: "ghost small", textContent: "Löschen" });
      weg.setAttribute("aria-label", `${a.name} löschen`);
      weg.addEventListener("click", async () => {
        if (!confirm(`Ausflug „${a.name}“ löschen?`)) return;
        const d = await fetch(`/api/ausfluege/${a.id}`, { method: "DELETE" }).catch(() => null);
        if (!d || (!d.ok && d.status !== 404)) { status("Löschen hat nicht geklappt."); return; }
        if (a.id === id) { id = null; dirty = true; status("gelöscht, die Planung hier ist nicht mehr gespeichert"); }
        liste();
      });
      return el("li", {}, auf, weg);
    }) : [el("li", { className: "hint", textContent: "Noch keine Ausflüge gespeichert." })]));
  }
  $("au-save").addEventListener("click", async () => {
    status("speichert …"); $("au-save").disabled = true;
    // Wer gleich nach einer Änderung speichert, ist schneller als die Rechnung – sonst fehlen km und Dauer in der Liste
    if (!erg) { clearTimeout(warten); if (lauf) lauf.abort(); fehler(""); await rechnen(false); }
    const vorher = JSON.stringify([zustand(), $("au-name").value, $("au-tour").value]);
    try {
      const titel = $("au-name").value.trim() || [punkte[0], punkte[punkte.length - 1]].map((p) => p.name).filter(Boolean).filter((x, i, l) => l.indexOf(x) === i).join(" – ").slice(0, 80);
      const r = await fetch("/api/ausfluege", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...zustand(), id, name: titel, tour: $("au-tour").value || null, ...(erg ? { km: erg.km, minuten: erg.minuten, hoch: erg.hoch } : {}) }) });
      if (!r.ok) throw new Error(await grund(r));
      const a = await r.json();
      id = a.id;
      if (vorher === JSON.stringify([zustand(), $("au-name").value, $("au-tour").value])) { dirty = false; $("au-name").value = a.name; status("✓ gespeichert"); } else status("ungespeicherte Änderungen");
      liste();
    } catch (e) { status(`⚠ ${e instanceof TypeError ? "Keine Verbindung, nicht gespeichert." : e.message}`); }
    $("au-save").disabled = punkte.length < 2;
  });
  $("au-neu").addEventListener("click", () => { if (verwerfen()) setzen({ punkte: [], art, stufe: Number($("au-stufe").value), runde: false, tour: $("au-tour").value }); });
  $("au-gpx").addEventListener("click", () => {
    if (!erg) return;
    const a = el("a", { href: URL.createObjectURL(new Blob([erg.gpx], { type: "application/gpx+xml" })), download: `${($("au-name").value.trim() || "Ausflug").replace(/[\\/:*?"<>|]+/g, "-")}.gpx` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
  });
  window.addEventListener("beforeunload", (e) => { if (dirty && punkte.length > 1) { e.preventDefault(); e.returnValue = ""; } });

  (async () => {
    const q = A.lesen(location.search);
    const reisen = await fetch("/api/trips").then((r) => (r.ok ? r.json() : [])).catch(() => []);
    $("au-tour").append(...reisen.map((t) => el("option", { value: t.id, textContent: t.name })));
    liste();
    if (q.id) {
      const r = await fetch(`/api/ausfluege/${q.id}`).catch(() => null);
      if (r?.ok) setzen(await r.json()); else fehler("Diesen Ausflug gibt es nicht mehr.");
    } else if (q.start && !punkte.length) {
      punkte = [q.start];
      if (!q.start.name) benennen(q.start);
      if (reisen.some((t) => t.id === q.tour)) $("au-tour").value = q.tour;
      map.setView([q.start.lat, q.start.lon], 13);
      zeichnen(); status("Start gesetzt. Tippt auf die Karte oder auf einen Ort, wohin es gehen soll.");
    }
    orteLaden();
    document.body.dataset.ausflug = "bereit";
  })();
  zeichnen();
})();
