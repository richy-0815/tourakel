/* Ausflüge (1.4.0): gemeinsame Texte und der Weg vom Planer zur Seite /ausflug.
   Reine Funktionen auch in Node (tests/js/ausflug.test.cjs); im Browser window.AusflugLink. */
(function (root) {
  const ICON = { rad: "🚲", mtb: "🚵", fuss: "🥾" };
  const km = (x) => `${Number(x).toLocaleString("de-DE", { maximumFractionDigits: 1 })} km`;
  const zeit = (min) => `${Math.floor(Math.round(min) / 60)}:${String(Math.round(min) % 60).padStart(2, "0")} h`;
  /** Eckdaten in einer Zeile; was fehlt, fällt weg */
  const eckdaten = (a) => [a.km != null ? km(a.km) : "", a.minuten != null ? `ca. ${zeit(a.minuten)}` : "",
    a.hoch != null ? `${Math.round(a.hoch).toLocaleString("de-DE")} m bergauf` : ""].filter(Boolean).join(" · ");
  /** Adresse der Seite mit gesetztem Start (Punkt der Reise) und Reise */
  function href(p, tour) {
    const q = new URLSearchParams({ ab: `${(+p.lat).toFixed(6)},${(+p.lon).toFixed(6)}` });
    if (p.name) q.set("name", String(p.name).slice(0, 120));
    if (tour) q.set("tour", tour);
    return `/ausflug?${q}`;
  }
  /** Gegenstück zu href: {start, tour, id} aus der Adresse, Unsinn wird ignoriert */
  function lesen(search) {
    const q = new URLSearchParams(search), m = /^(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)$/.exec(q.get("ab") || "");
    const hex = (k) => (/^[0-9a-f]{12}$/.test(q.get(k) || "") ? q.get(k) : null);
    const ok = m && Math.abs(+m[1]) <= 90 && Math.abs(+m[2]) <= 180;
    return { start: ok ? { lat: +m[1], lon: +m[2], name: (q.get("name") || "").slice(0, 120) } : null, tour: hex("tour"), id: hex("id") };
  }
  /** Stelle in der Liste mit dem kleinsten Umweg. Runde: auch zwischen letztem Punkt und Start. */
  function stelle(punkte, p, runde) {
    if (punkte.length < 2) return punkte.length;
    const d = (a, b) => Math.hypot(a.lat - b.lat, (a.lon - b.lon) * Math.cos((a.lat * Math.PI) / 180));
    const l = runde ? [...punkte, punkte[0]] : punkte;
    let best = 1, kosten = Infinity;
    for (let i = 1; i < l.length; i++) {
      const c = d(l[i - 1], p) + d(p, l[i]) - d(l[i - 1], l[i]);
      if (c < kosten) { kosten = c; best = i; }
    }
    return best;
  }
  const api = { ICON, km, zeit, eckdaten, href, lesen, stelle };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }

  /* Planer: Ausflüge der geöffneten Reise unter der Punktliste. zeigen() läuft bei jedem Neuzeichnen, geladen wird nur bei anderer Reise. */
  let tour = null, nr = 0;
  async function laden() {
    const box = document.getElementById("pl-ausfluege"), meine = ++nr;
    if (!box) return;
    const liste = tour ? await fetch(`/api/ausfluege?tour=${encodeURIComponent(tour)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null) : [];
    if (meine !== nr || !liste) return;   // inzwischen eine andere Reise bzw. gerade nicht erreichbar: Anzeige lassen
    const kopf = document.createElement("b");
    kopf.textContent = "Ausflüge zu dieser Reise";
    const ul = document.createElement("ul");
    for (const a of liste) {
      const li = document.createElement("li"), link = document.createElement("a"), info = document.createElement("small");
      Object.assign(link, { href: `/ausflug?id=${a.id}`, target: "_blank", rel: "noopener", textContent: `${ICON[a.art]} ${a.name}` });
      info.textContent = eckdaten(a);
      li.append(link, " ", info); ul.append(li);
    }
    box.replaceChildren(kopf, ul);
    box.hidden = !liste.length;
  }
  api.zeigen = (id) => {
    if ((id || null) === tour) return;
    tour = id || null;
    const box = document.getElementById("pl-ausfluege");
    if (box) { box.hidden = true; box.replaceChildren(); }
    laden();
  };
  // zurück aus dem Ausflug-Tab: neu Gespeichertes gleich zeigen
  document.addEventListener("visibilitychange", () => { if (!document.hidden && tour) laden(); });
  root.AusflugLink = api;
})(typeof window !== "undefined" ? window : globalThis);
