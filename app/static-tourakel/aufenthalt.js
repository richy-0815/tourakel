/* Aufenthalte an Zwischenpunkten und Fahrpausen (nur Tourakel) – reine Funktionen fuer Planer
   und Fahrplan. Im Browser window.Aufenthalt, in Node per require (tests/js/aufenthalt.test.cjs). */
(function (root) {
  // Auswahl im Planer (Minuten); 0 = kein Aufenthalt
  const OPTIONS = [0, 15, 30, 45, 60, 90, 120, 180, 240, 360];
  function fmt(min) {
    const m = Math.round(min || 0);
    if (m < 60) return `${m} min`;
    return m % 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} h` : `${m / 60} h`;
  }

  /** Aufenthalte je Etappe aus den Planer-Punkten und den Abschnitten der Planung (/api/plan „legs“: {km, min, to}).
      -> [[{km (ab Etappenstart), min, name}], …] je Etappe. Etappen enden an „Nacht“-Punkten und am Ziel. */
  function byStage(pts, legs) {
    const out = [[]];
    let km = 0;
    for (const leg of legs || []) {
      km += leg.km || 0;
      const p = pts[leg.to];
      if (!p || leg.to >= pts.length - 1) break;
      if (p.stop) { out.push([]); km = 0; continue; }
      if (p.stay > 0) out[out.length - 1].push({ km: Math.round(km * 10) / 10, min: Math.round(p.stay), name: p.name || "" });
    }
    return out;
  }
  const sumMin = (stays) => (stays || []).reduce((a, s) => a + s.min, 0);

  // Fahrpausen (Stunden): „auto“ = bisherige Schätzung 45–105 min je nach Länge, „2h20“ = 20 min nach jeden vollen 2 h
  // Fahrt, „none“ = ohne. Aufenthalte zählen nicht als Fahrpause.
  const PAUSE = { auto: "Pausen geschätzt (45–105 min)", "2h20": "20 min alle 2 h", none: "ohne Pausen" };
  function pauseHours(km, driveH, mode = "auto") {
    if (mode === "none") return 0;
    if (mode === "2h20") return Math.floor(Math.max(driveH, 0) / 2 - 1e-9) * 20 / 60;
    return Math.min(105, Math.max(45, 45 + (km - 250) / 270 * 60)) / 60;
  }

  /** Wetter-Stützpunkte [[lat, lon, isoUtc, km]] (WeatherUI.stagePoints, linear ohne Aufenthalt) um die Aufenthalte
      davor verschieben. k0 = km des Etappenstarts in derselben Zählung wie die Punkte. */
  function shiftPoints(points, stays, k0 = 0) {
    if (!stays || !stays.length) return points;
    return points.map(([la, lo, iso, km]) => {
      const before = stays.filter((s) => s.km + k0 <= km + 0.05).reduce((a, s) => a + s.min, 0);
      return before ? [la, lo, new Date(Date.parse(iso) + before * 60000).toISOString(), km] : [la, lo, iso, km];
    });
  }

  /* Naechte am Nacht-Punkt (Ticket #45): pts[i].nights gilt fuer die Etappe, die dort endet.
     nightStops: Indizes der Nacht-Punkte (ohne Start/Ziel) = Ende von Etappe 0, 1, … */
  const NIGHTS_MAX = 30;
  const nightStops = (pts) => (pts || []).flatMap((p, i) => (p && p.stop && i > 0 && i < pts.length - 1 ? [i] : []));
  const okNights = (v) => Number.isInteger(v) && v >= 0 && v <= NIGHTS_MAX;
  // je Etappe die Naechte vom Punkt oder null (letzte Etappe endet am Ziel: immer null)
  function nightsByStage(pts) {
    if (!pts || pts.length < 2) return [];
    return [...nightStops(pts).map((i) => (okNights(pts[i].nights) ? pts[i].nights : null)), null];
  }
  // je Etappe der feste Ankunftstag am Nacht-Punkt (ISO) oder null (1.5.0)
  const fixByStage = (pts) => (!pts || pts.length < 2 ? [] : [...nightStops(pts).map((i) => startOk(pts[i].fix) || null), null]);
  // Naechte einer Etappe im Fahrplan: Punkt > Browser-Speicher (alt) > Reise-Datei > 1 (Ziel: 0)
  function resolveNights(fromPoint, fromCfg, fromStage, isLast) {
    for (const v of [fromPoint, fromCfg, fromStage]) if (okNights(v)) return v;
    return isLast ? 0 : 1;
  }

  /** Startdatum der Tour (1.0.0): JJJJ-MM-TT oder null */
  function startOk(v) {
    if (typeof v !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return null;
    const t = new Date(`${v}T00:00Z`);
    return !Number.isNaN(t.getTime()) && t.toISOString().slice(0, 10) === v ? v : null;
  }

  /** Uhrzeit HH:MM oder null */
  const zeitOk = (v) => (typeof v === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(v) ? v : null);
  /** Eigene Abfahrtszeit je Etappe (1.0.0): pts[i].dep am Start bzw. am Nacht-Punkt, wo die Etappe beginnt; null = Vorgabe */
  const depStops = (pts) => (pts && pts.length > 1 ? [0, ...nightStops(pts)] : []);
  const depByStage = (pts) => depStops(pts).map((i) => zeitOk(pts[i].dep));

  /** „Berlin → Gambach“ je Etappe aus den Planer-Punkten (kurz: Punkt -> Name oder ""); null, wenn ein Name fehlt (1.0.0) */
  function stageNames(pts, kurz) {
    const stops = depStops(pts);
    return stops.map((i, n) => {
      const a = kurz(pts[i]), b = kurz(pts[n + 1 < stops.length ? stops[n + 1] : pts.length - 1]);
      return a && b ? `${a} → ${b}` : null;
    });
  }

  /* Fahrtage unter 300 km (1.0.0) gehen, sollen aber bestaetigt sein: pts[i].short_ok = bestaetigte km am Startpunkt der Etappe.
     Wird die Etappe danach noch deutlich kuerzer, fragt der Planer wieder. */
  const SHORT_KM = 300, SHORT_SPIEL = 25;   // SHORT_KM wie MIN_TAG_KM in app/nights.py
  /** stages [{km}] der geplanten Route -> [{i, pt, km}] der kurzen, nicht bestaetigten Etappen; ohne Uebernachtung keine */
  function shortStages(pts, stages) {
    const from = depStops(pts);
    if (from.length < 2 || !stages || stages.length !== from.length) return [];
    return stages.map((s, i) => ({ i, pt: from[i], km: Math.round(s.km) }))
      .filter((s) => s.km < SHORT_KM && !(pts[s.pt].short_ok <= s.km + SHORT_SPIEL));
  }

  /** „Durchfahren“ bei Nacht it (1.0.0): Laenge des Fahrtags von der Nacht davor bis zur naechsten bzw. zum Etappenziel -> {min, km}.
      items = night_hints.items, skipped(it) = wird schon durchgefahren */
  function throughDay(items, it, skipped) {
    const day = (x) => x.day || 1, rest = items.filter((x) => x.stage === it.stage && x !== it && !skipped(x));
    const a = rest.filter((x) => day(x) < day(it)).pop(), b = rest.find((x) => day(x) > day(it));
    const min = (b ? b.at_min : it.end_min) - (a ? a.at_min : 0), km = (b ? b.at_km : it.end_km) - (a ? a.at_km : 0);
    return min > 0 && km > 0 ? { min, km: Math.round(km) } : null;
  }

  const api = { throughDay, SHORT_KM, shortStages, stageNames, startOk, zeitOk, depStops, depByStage, OPTIONS, fmt, byStage, sumMin, PAUSE, pauseHours, shiftPoints, NIGHTS_MAX, nightStops, nightsByStage, fixByStage, resolveNights };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Aufenthalt = api;
})(typeof window !== "undefined" ? window : globalThis);
