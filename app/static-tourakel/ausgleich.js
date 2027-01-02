/* Fahrtage angleichen (1.6.0, nur Tourakel) – reine Funktionen fuer den Planer: aufeinanderfolgende Fahrtage mit freien
   Ein-Nacht-Stopps dazwischen gleich lang machen. Im Browser window.Ausgleich, in Node per require (tests/js/ausgleich.test.cjs). */
(function (root) {
  const MIN_KM = 50, MIN_ANTEIL = 1.12;   // ab so viel ueber dem Durchschnitt lohnt der Vorschlag
  const MIN_TAG = 300;                    // km, wie SHORT_KM in aufenthalt.js
  const MAX_TAGE = 8;                     // wie _even_hints in app/planner.py
  // verschiebbar: genau eine Nacht und kein fester Termin
  const frei = (p) => !!(p && p.stop && (p.nights ?? 1) === 1 && !p.fix);
  const summe = (a) => a.reduce((x, y) => x + y, 0);

  /** Zu ungleiche Folgen von Fahrtagen: stages [{km, min}] der Planung -> [{first, days, from, to, km, min}]
      (first = Nummer der ersten Etappe ab 0, from/to = Punkte an den festen Enden). */
  const runs = (pts, stages) => folgen(pts, stages).filter((r) => ungleich(r.km));
  /** Alle Folgen, auch schon gleich lange (fuer weniger oder mehr Fahrtage bis zum Ende der Reise) */
  function folgen(pts, stages) {
    const ends = (pts || []).flatMap((p, i) => (i > 0 && (p.stop || i === pts.length - 1) ? [i] : []));
    if (!stages || stages.length !== ends.length) return [];
    const out = [];
    for (let a = 0; a < ends.length;) {
      let b = a;
      while (b < ends.length - 1 && frei(pts[ends[b]])) b++;
      if (b > a) out.push(part(stages, ends, Math.max(a, b - MAX_TAGE + 1), b));
      a = b + 1;
    }
    return out;
  }
  function part(stages, ends, a, b) {
    const s = stages.slice(a, b + 1);
    return { first: a, days: s.length, from: a ? ends[a - 1] : 0, to: ends[b], km: s.map((x) => x.km), min: s.map((x) => x.min) };
  }
  function ungleich(km) {
    const avg = summe(km) / km.length, max = Math.max(...km);
    return km.length > 1 && max - avg >= MIN_KM && max >= avg * MIN_ANTEIL;
  }
  /** Nur die letzten n Fahrtage einer Folge */
  function letzte(run, pts, n) {
    if (n >= run.days) return run;
    const ends = pts.flatMap((p, i) => (i > run.from && i <= run.to && (p.stop || i === run.to) ? [i] : []));
    const k = run.days - n;
    return { first: run.first + k, days: n, from: ends[k - 1], to: run.to, km: run.km.slice(k), min: run.min.slice(k) };
  }
  /** Naechte und feste Termine je Etappe, wenn die Folge n statt run.days Fahrtage hat (dazwischen je eine Nacht) */
  function mitTagen(nights, fixes, run, n) {
    const bis = run.first + run.days - 1, neu = (a, leer) => [...a.slice(0, run.first), ...Array(n - 1).fill(leer), ...a.slice(bis)];
    return { nights: neu(nights, 1), fixes: neu(fixes, null) };
  }
  /** Zahlen von Fahrtagen, die sich anbieten: die bisherige und bis zu zwei weniger/mehr mit MIN_TAG..maxKm je Tag */
  function auswahl(run, maxKm) {
    const km = summe(run.km), out = [];
    for (let n = Math.max(2, run.days - 2); n <= Math.min(MAX_TAGE, run.days + 2); n++) {
      if (n === run.days || (km / n >= MIN_TAG && km / n <= maxKm)) out.push(n);
    }
    return out;
  }
  /** Beste Zahl, wenn ihr mit der bisherigen zu spaet kommt: diff(n) = Tage nach dem Ende. Sonst bleibt es bei der bisherigen. */
  function passend(run, wahl, diff) {
    if (!(diff(run.days) > 0)) return run.days;
    return wahl.filter((n) => n <= run.days).reduce((b, n) => (Math.abs(diff(n)) < Math.abs(diff(b)) ? n : b), run.days);
  }
  // vom Server gesetzte Zwischenpunkte („Route bevorzugen“) gehoeren zur alten Strecke
  const bleibt = (p) => !p.stop && !p.auto;
  /** Punkte der Folge ohne ihre Uebernachtungen – so wird die Strecke neu geplant */
  function strecke(pts, run) {
    const ohne = ({ stop, nights, fix, dep, night_hours, camp, ...p }) => p;
    return [pts[run.from], ...pts.slice(run.from + 1, run.to).filter(bleibt), pts[run.to]].map(ohne);
  }

  /** Bisherige Stopps als Wahl neben den Vorschlaegen: Nacht k liegt nach den ersten k+1 Fahrtagen. */
  function mitAlten(items, pts, run) {
    const alt = pts.slice(run.from + 1, run.to).filter((p) => p.stop);
    return items.map((it, k) => {
      const p = alt[k];
      if (!p) return it;
      const km = summe(run.km.slice(0, k + 1)), min = summe(run.min.slice(0, k + 1));
      const rest = it.options.filter((o) => Math.hypot(o.lat - p.lat, o.lon - p.lon) > 0.002);
      return { ...it, options: [...rest, { alt: true, punkt: p, name: p.name || "", lat: p.lat, lon: p.lon, at_km: km, at_min: min, off_km: 0 }] };
    });
  }
  /** Tageslaengen bei dieser Wahl (Index je Nacht) */
  function tage(items, wahl, total, feld = "at_km") {
    const at = [0, ...items.map((it, k) => it.options[wahl[k]][feld]), total];
    return at.slice(1).map((v, i) => v - at[i]);
  }
  /** Beste Wahl: laengster Tag so kurz wie moeglich, dabei wenig Umweg und lieber Plaetze mit bekannten Massen */
  function beste(items, total) {
    if (!items.length || items.some((it) => !it.options.length)) return null;
    let best = null, cost = Infinity;
    const lauf = (wahl) => {
      if (wahl.length < items.length) { items[wahl.length].options.forEach((_, i) => lauf([...wahl, i])); return; }
      const t = tage(items, wahl, total);
      if (Math.min(...t) <= 0) return;
      const c = Math.max(...t) + summe(wahl.map((i, k) => {
        const o = items[k].options[i];
        return (o.off_km || 0) * 3 + (o.alt || o.fits === "ok" ? 0 : o.fits === "likely" ? 5 : 15);
      }));
      if (c < cost) { cost = c; best = wahl; }
    };
    lauf([]);
    return best;
  }
  /** Neue Punktliste: Zwischenpunkte bleiben, die Naechte liegen an den gewaehlten Plaetzen – nach km auf der Strecke sortiert
      (kms = night_hints.points), nicht nach Luftlinie: Hin- und Rueckweg liegen oft nebeneinander. */
  function neuePunkte(pts, run, naechte, kms) {
    const alt = pts.slice(run.from + 1, run.to).filter((p) => p.stop);
    let pos = 0;
    const vias = pts.slice(run.from + 1, run.to).filter(bleibt).map((p) => {
      const i = (kms || []).findIndex((q, k) => k >= pos && q.lat === p.lat && q.lon === p.lon);
      if (i >= 0) pos = i + 1;
      return { p, km: i >= 0 ? kms[i].km : 0 };
    });
    const neu = naechte.map((n, k) => ({ p: { ...n.punkt, stop: true, ...(alt.length === naechte.length && alt[k].mode ? { mode: alt[k].mode } : {}) }, km: n.at_km }));
    const mitte = [...vias, ...neu].map((x, i) => ({ ...x, i })).sort((a, b) => a.km - b.km || a.i - b.i).map((x) => x.p);
    return [...pts.slice(0, run.from + 1), ...mitte, ...pts.slice(run.to)];
  }

  const api = { runs, folgen, ungleich, letzte, mitTagen, auswahl, passend, strecke, mitAlten, tage, beste, neuePunkte };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Ausgleich = api;
})(typeof window !== "undefined" ? window : globalThis);
