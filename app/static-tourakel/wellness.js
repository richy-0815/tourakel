/* „🧖 Wellness“ (nur Tourakel, #154): Saunen, Thermen, Spas, Bäder, Plätze mit Sauna und Plätze an Thermen (#159) bis
   10 km neben der Route – Filter-Chips, Liste nach km, Kartenebene, Popup, „➕ In die Tour“ (aus shops.js). Läuft nach shops.js.
   Daten: wellness.py aus dem Deutschland-Datensatz der Läden. Reine Funktionen auch für Node; OSM-Texte landen nie per
   innerHTML im DOM. */
(function (root) {
  const KINDS = ["sauna", "therme", "spa", "bath", "camp", "platz"];
  const LABEL = { sauna: "Sauna", therme: "Therme", spa: "Spa & Wellness", bath: "Bad mit Sauna", camp: "Platz mit Sauna", platz: "Platz an Therme/Bad" };
  const ICON = { sauna: "🧖", therme: "♨️", spa: "💆", bath: "🏊", camp: "🏕️", platz: "🚐" };
  const NEAR_M = 3000;
  const kindOf = (p) => (p.flags || {}).kind;
  const icon = (p) => ICON[kindOf(p)] || "🧖";
  const name = (p) => p.name || p.label || "Wellness";

  /** f: {kinds: [..] (leer/fehlt = alle), openNow, near}; „Zeiten unbekannt“ bleibt bei openNow drin (wie bei den Läden) */
  function filterWellness(pois, f, now) {
    const kinds = (f && f.kinds) || [];
    return (pois || []).filter((p) => {
      if (p.group !== "wellness") return false;
      if (kinds.length && !kinds.includes(kindOf(p))) return false;
      if (f && f.near && p.off > NEAR_M) return false;
      return !(f && f.openNow && root.CampFilter.isOpen((p.flags || {}).hours, null, now) === false);
    });
  }
  /** nach km; auf gleicher Höhe (z. B. rund um den Start) das Nähere zuerst */
  const byKm = (a, b) => a.km - b.km || a.off - b.off;
  const counts = (pois) => Object.fromEntries(KINDS.map((k) => [k, (pois || []).filter((p) => p.group === "wellness" && kindOf(p) === k).length]));
  /** Hinweis zur Sauna – nur, wo die Art allein nichts darüber sagt */
  function saunaText(p) {
    const x = p.flags || {}, s = x.sauna, k = kindOf(p);
    if (k === "camp") {   // Herkunft zeigen: Angabe aus OSM, auf der Karte eingezeichnet oder von der Website gelesen
      const web = (x.src || []).includes("web") && !(x.src || []).includes("osm");
      return s === "likely" ? "Sauna wahrscheinlich, laut Website" : web ? "Sauna laut Website" : "";
    }
    if (k !== "therme" && k !== "spa") return "";
    return { yes: "mit Sauna", no: "ohne Sauna" }[s] || (k === "therme" ? "Sauna wahrscheinlich" : "");
  }
  const artText = (p) => ({ camp: "Campingplatz", stell: "Stellplatz" }[(p.flags || {}).art] || "");
  /** „120 m bis KissSalis Therme“ – nur an Plätzen neben Therme oder Bad */
  function nearText(p) {
    const n = (p.flags || {}).near;
    return n ? `${n.m < 20 ? "direkt" : `${n.m} m`} ${n.m < 20 ? "an" : "bis"} ${n.name || "Bad mit Sauna"}` : "";
  }
  /** Abstand lesbar: 850 m, 4,2 km */
  const offText = (m) => (m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} km`);
  /** Text für die leere Liste: Daten fehlen / nicht in Deutschland / nichts gefunden */
  function emptyText(notes) {
    const own = (notes || []).find((n) => n.t === "wellness"), shop = (notes || []).find((n) => n.t === "shop");
    if (own) return own.text;
    if (shop) return /nur Deutschland/.test(shop.label) ? "Wellness wird bisher nur in Deutschland angezeigt." : "Die Wellness-Daten sind gerade nicht verfügbar.";
    return "Keine Sauna, Therme oder Spa bis 10 km neben der Route.";
  }

  const api = { KINDS, LABEL, ICON, filterWellness, icon, name, counts, byKm, saunaText, artText, nearText, offText, emptyText };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }

  /* ---- Browser: nutzt tourakel.js (route, tab, layers, map, fmt, syncToggles) und shops.js (ShopList.tourButton, nextOpenText) ---- */
  const KEY = "tourakel.wellnessfilter";
  const F = (() => { try { return JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch { return {}; } })();
  if (!Array.isArray(F.kinds)) F.kinds = [];
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(F)); } catch { /* nur Komfort */ } };
  const markers = new Map();
  const el = (tag, props, ...kids) => {
    const n = document.createElement(tag);
    Object.assign(n, props || {});
    for (const k of kids) if (k != null && k !== false) n.append(k);
    return n;
  };

  /** actions: Knöpfe der Karte; ohne Angabe „➕ In die Tour“ des Planers (die Wellness-Karte hat keinen und gibt einen Link mit) */
  function wellnessPopup(p, actions) {
    const x = p.flags || {};
    return root.DetailCard.card(p, {
      icon: icon(p), title: name(p), group: "wellness", chips: [artText(p) || LABEL[x.kind] || p.label, x.kind === "camp" && !saunaText(p) ? "mit Sauna" : saunaText(p), nearText(p)].filter(Boolean),
      hours: x.hours || "", phone: x.phone, website: x.website, email: x.email, desc: x.description,
      more: /^https?:\/\//i.test(x.src_url || "") ? [{ href: x.src_url, text: "Sauna: Fundstelle ↗" }] : [],
      note: x.src_url ? "Die Sauna-Angabe haben wir automatisch von der Website gelesen – fragt vorher kurz nach." : x.guests ? "Laut OpenStreetMap nur für Gäste – fragt am besten vorher kurz nach." : "",
      actions: actions || [root.ShopList.tourButton(p, "wellness")],
      extra: x.addr ? [el("p", { className: "dc-addr", textContent: `📍 ${x.addr}` })] : [],
    });
  }

  function drawWellnessLayer(r, layer) {
    layer.clearLayers();
    markers.clear();
    for (const p of filterWellness(r.pois, F, new Date())) {
      const m = L.marker([p.lat, p.lon], { icon: L.divIcon({ className: "", html: `<div class="pin wellness">${icon(p)}</div>`, iconSize: [20, 20], iconAnchor: [10, 10] }) })
        .bindPopup(() => wellnessPopup(p)).addTo(layer);
      if (p.osm) markers.set(p.osm, m);
    }
  }

  function renderWellnessFilters(box, onChange) {
    box.hidden = tab !== "wellness";
    if (box.hidden) return;
    box.replaceChildren();
    const chip = (on, text, fn) => {
      const b = el("button", { type: "button", className: "chipf", textContent: text });
      b.setAttribute("aria-pressed", String(!!on));
      b.addEventListener("click", () => { fn(); save(); onChange(); });
      return b;
    };
    const n = counts(route && route.pois);
    // neuer Tab: die geplante Tour bleibt offen
    box.append(el("p", { className: "hint" }, el("a", { href: "/wellness", target: "_blank", rel: "noopener", textContent: "Alle Orte in Deutschland auf der Karte ansehen ↗" })),
    el("div", { className: "cfg" }, el("span", { textContent: "Art" }),
      ...KINDS.map((k) => chip(F.kinds.includes(k), `${ICON[k]} ${LABEL[k]} (${n[k]})`, () => {
        F.kinds = F.kinds.includes(k) ? F.kinds.filter((x) => x !== k) : [...F.kinds, k];
      }))),
    el("div", { className: "cfg" }, el("span", { textContent: "Nur" }),
      chip(F.openNow, "🕒 jetzt geöffnet", () => { F.openNow = !F.openNow; }),
      chip(F.near, "📏 bis 3 km neben der Route", () => { F.near = !F.near; })));
  }

  function renderWellnessList(r, list) {
    list.replaceChildren();
    const all = (r.pois || []).filter((p) => p.group === "wellness");
    const info = (text) => list.append(el("li", { className: "empty", textContent: text }));
    if (!all.length) { info(emptyText(r.notes)); return; }
    const now = new Date(), shown = filterWellness(all, F, now).sort(byKm);
    if (!shown.length) { info("Nichts passt zu den Filtern – ein paar abwählen."); return; }
    info(`${shown.length} von ${all.length} Orten`);
    for (const p of shown) {
      const x = p.flags || {}, li = el("li", { className: "shoprow" });
      li.dataset.ll = `${p.lat},${p.lon}`;
      li.dataset.wellness = p.osm || "";
      const hours = x.hours ? root.ShopList.nextOpenText(x.hours, now) : x.art ? "" : "Zeiten unbekannt";   // Plätze: ohne Zeiten nichts sagen
      li.append(el("span", { className: "km", textContent: `km ${fmt(p.km, 1)}` }),
        el("span", {}, `${icon(p)} ${name(p)} `,
          el("small", { textContent: [LABEL[x.kind] || p.label, artText(p) === "Stellplatz" ? "Stellplatz" : "", saunaText(p), nearText(p), `${offText(p.off)} abseits`, hours].filter(Boolean).join(" · ") })));
      const tb = root.ShopList.tourButton(p, "wellness");
      if (tb) li.append(tb);
      list.append(li);
    }
  }

  root.WellnessList = { ...api, drawWellnessLayer, renderWellnessFilters, renderWellnessList, wellnessPopup };

  // Klick in der Liste: tourakel.js zoomt hin, hier zusätzlich das Popup öffnen (Ebene ggf. einschalten)
  const list = document.getElementById("list");
  if (list) list.addEventListener("click", (e) => {
    const li = e.target.closest("[data-wellness]");
    const m = li && markers.get(li.dataset.wellness);
    if (!m) return;
    const cb = document.querySelector('#toggles input[data-m="wellness"]');
    if (cb && !cb.checked) { cb.checked = true; syncToggles(); }
    setTimeout(() => m.openPopup(), 50);
  });
  const box = document.getElementById("wellness-filters");
  if (box) root.wellnessChanged = () => {
    if (!route) return;
    renderWellnessFilters(box, root.wellnessChanged); renderWellnessList(route, list); drawWellnessLayer(route, layers.wellness); syncToggles();
  };
})(typeof window !== "undefined" ? window : globalThis);
