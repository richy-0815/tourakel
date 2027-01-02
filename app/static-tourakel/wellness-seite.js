/* Wellness-Karte (/wellness, #158): alle Orte ohne Route – Suche, Filter, Liste zum Kartenausschnitt, Popup wie in der App.
   Orte aus /api/wellness (wellness.py). Reine Funktionen in Node per require (tests/js/wellness-seite.test.cjs). */
(function (root) {
  const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ß/g, "ss");
  /** Alle Wörter der Suche müssen in Name oder Adresse stehen (Groß/Klein und Umlaut-Punkte egal) */
  function suche(pois, q) {
    const words = norm(q).split(/\s+/).filter(Boolean);
    if (!words.length) return pois;
    return pois.filter((p) => { const t = norm(`${p.name} ${(p.flags || {}).addr || ""}`); return words.every((w) => t.includes(w)); });
  }
  /** Nächste zuerst, von der Kartenmitte aus */
  function nachAbstand(pois, m) {
    const k = Math.cos((m.lat * Math.PI) / 180), d = (p) => Math.hypot(p.lat - m.lat, (p.lon - m.lon) * k);
    return [...pois].sort((a, b) => d(a) - d(b));
  }
  /** Adresse, mit der der Planer den Ort übernimmt (planner.js: /?dazu=…) */
  function tourLink(p) {
    const q = new URLSearchParams({ dazu: `${(+p.lat).toFixed(6)},${(+p.lon).toFixed(6)}`, name: String(p.name || "").slice(0, 120) });
    if (p.osm) q.set("osm", p.osm);
    if ((p.flags || {}).kind) q.set("art", p.flags.kind);
    return `/?${q}`;
  }
  const api = { suche, nachAbstand, tourLink };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }

  const $ = (id) => document.getElementById(id);
  const W = root.WellnessList, MAX = 50;
  const FARBE = { sauna: "#c2410c", therme: "#0c8599", spa: "#9c36b5", bath: "#1c6dd0", camp: "#2b8a3e", platz: "#8a6100" };
  const el = (tag, props, ...kids) => { const n = Object.assign(document.createElement(tag), props || {}); n.append(...kids.filter((k) => k)); return n; };
  const kind = (p) => (p.flags || {}).kind;
  const F = { kinds: [], openNow: false };
  let orte = [], shown = [];

  const map = L.map("wk-map", { preferCanvas: true, zoomSnap: 0.5 }).fitBounds([[47.3, 5.9], [55, 15]]);
  // ohne Referer blockt OSM die Kacheln (403)
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, referrerPolicy: "strict-origin-when-cross-origin",
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-Mitwirkende</a>' }).addTo(map);
  const layer = L.layerGroup().addTo(map), marker = new Map();
  const popup = (p) => W.wellnessPopup(p, [el("a", { className: "dc-btn", href: tourLink(p), textContent: "➕ In die Tour" })]);

  function chips() {
    const n = W.counts(orte);
    const chip = (on, kids, fn) => {
      const b = el("button", { type: "button", className: "chipf" }, ...kids);
      b.setAttribute("aria-pressed", String(on));
      b.addEventListener("click", () => { b.setAttribute("aria-pressed", String(fn())); zeichnen(); });
      return b;
    };
    $("wk-kinds").append(...W.KINDS.map((k) => {
      const dot = el("i", { className: "wk-dot" });
      dot.style.background = FARBE[k];
      return chip(false, [dot, `${W.LABEL[k]} (${n[k]})`], () => {
        F.kinds = F.kinds.includes(k) ? F.kinds.filter((x) => x !== k) : [...F.kinds, k];
        return F.kinds.includes(k);
      });
    }));
    $("wk-only").append(chip(false, ["🕒 jetzt geöffnet"], () => { F.openNow = !F.openNow; return F.openNow; }));
  }

  function zeichnen() {
    shown = suche(W.filterWellness(orte, F, new Date()), $("wk-q").value);
    layer.clearLayers(); marker.clear();
    for (const p of shown) {
      marker.set(p, L.circleMarker([p.lat, p.lon], { radius: 7, color: "#fff", weight: 1.5, fillColor: FARBE[kind(p)], fillOpacity: 0.95 })
        .bindPopup(() => popup(p), { maxWidth: 340 }).addTo(layer));
    }
    $("wk-n").textContent = shown.length ? `${shown.length} von ${orte.length} Orten${F.openNow ? " · Orte ohne bekannte Zeiten bleiben dabei" : ""}`
      : "Nichts passt zu Suche und Filtern.";
    liste();
  }

  function liste() {
    const b = map.getBounds(), c = map.getCenter();
    const sicht = nachAbstand(shown.filter((p) => b.contains([p.lat, p.lon])), { lat: c.lat, lon: c.lng });
    $("wk-list").replaceChildren(...sicht.slice(0, MAX).map((p) => {
      const x = p.flags || {}, zeiten = x.hours ? root.ShopList.nextOpenText(x.hours, new Date()) : "";
      const bt = el("button", { type: "button" }, el("span", { textContent: `${W.icon(p)} ${W.name(p)}` }),
        el("small", { textContent: [W.LABEL[x.kind], W.saunaText(p), W.nearText(p), x.addr, zeiten].filter(Boolean).join(" · ") }));
      bt.addEventListener("click", () => {
        $("wk-map").scrollIntoView({ block: "center" });
        map.setView([p.lat, p.lon], Math.max(map.getZoom(), 13), { animate: false });
        const m = marker.get(p);
        if (m) m.openPopup();
      });
      return el("li", {}, bt);
    }));
    $("wk-more").hidden = sicht.length > 0 && sicht.length <= MAX;
    $("wk-more").textContent = sicht.length ? `Die ${MAX} nächsten zur Kartenmitte von ${sicht.length}. Zoomt hinein für die übrigen.` : "Hier liegt kein passender Ort.";
  }

  let warten = 0;
  $("wk-filter").addEventListener("submit", (e) => e.preventDefault());
  $("wk-q").addEventListener("input", () => {
    clearTimeout(warten);
    warten = setTimeout(() => {
      zeichnen();
      if ($("wk-q").value.trim() && shown.length) map.fitBounds(L.latLngBounds(shown.map((p) => [p.lat, p.lon])), { padding: [30, 30], maxZoom: 13 });
    }, 250);
  });
  map.on("moveend", () => { if (orte.length) liste(); });

  fetch("/api/wellness").then(async (r) => {
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Die Orte konnten nicht geladen werden.");
    orte = j.orte;
    if (j.stand) $("wk-stand").textContent = `, Stand ${j.stand.split("-").reverse().join(".")}`;
    chips(); zeichnen();
  }).catch((e) => { $("wk-n").textContent = e.message; });
})(typeof window !== "undefined" ? window : globalThis);
