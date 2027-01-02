// node --test tests/js/  –  Fahrtage angleichen (1.6.0)
const test = require("node:test");
const assert = require("node:assert");
const A = require("../../app/static-tourakel/ausgleich.js");

const P = (lat, x = {}) => ({ lat, lon: 6, name: `P${lat}`, ...x });
// Start, 4 Naechte Verdon, zwei Durchgangsplaetze, Ziel
const pts = [P(52), P(43.8, { stop: true, nights: 4 }), P(46), P(47, { stop: true }), P(49.5, { stop: true, nights: 1, mode: "noway" }), P(52.1)];
const stages = [{ km: 900, min: 600 }, { km: 401, min: 285 }, { km: 394, min: 243 }, { km: 711, min: 412 }];

test("Folge erkannt: 401 · 394 · 711 km nach dem langen Aufenthalt", () => {
  assert.deepStrictEqual(A.runs(pts, stages), [{ first: 1, days: 3, from: 1, to: 5, km: [401, 394, 711], min: [285, 243, 412] }]);
});

test("Fester Termin, mehrere Nächte, 0 Nächte und gleich lange Tage bleiben in Ruhe", () => {
  const mit = (x) => pts.map((p, i) => (i === 3 || i === 4 ? { ...p, ...x } : p));
  assert.deepStrictEqual(A.runs(mit({ fix: "2027-06-08" }), stages), []);
  assert.deepStrictEqual(A.runs(mit({ nights: 2 }), stages), []);
  assert.deepStrictEqual(A.runs(mit({ nights: 0 }), stages), []);
  assert.deepStrictEqual(A.runs(pts, [900, 480, 510, 520].map((km) => ({ km, min: km }))), []);
  assert.deepStrictEqual(A.runs(pts, stages.slice(1)), []);   // Planung passt nicht zu den Punkten
  assert.deepStrictEqual(A.runs([], null), []);
});

test("nur die letzten zwei Fahrtage", () => {
  const r = A.runs(pts, stages)[0];
  assert.deepStrictEqual(A.letzte(r, pts, 2), { first: 2, days: 2, from: 3, to: 5, km: [394, 711], min: [243, 412] });
  assert.strictEqual(A.letzte(r, pts, 3), r);
});

test("Strecke ohne Nächte und ohne automatische Zwischenpunkte", () => {
  const r = A.runs(pts, stages)[0];
  assert.deepStrictEqual(A.strecke(pts, r), [P(43.8), P(46), P(52.1)]);
  assert.deepStrictEqual(A.strecke(pts.map((p, i) => (i === 2 ? { ...p, auto: "short" } : p)), r), [P(43.8), P(52.1)]);
});

const o = (at_km, x = {}) => ({ name: `bei ${at_km}`, lat: 47 + at_km / 1000, lon: 6.5, at_km, at_min: at_km * 0.6, off_km: 1, fits: "ok", ...x });

test("beste Wahl hält den längsten Tag kurz und meidet Umwege", () => {
  const items = [{ options: [o(430), o(505), o(500, { off_km: 5 })] }, { options: [o(960), o(1010)] }];
  const w = A.beste(items, 1506);
  assert.deepStrictEqual(w, [1, 1]);
  assert.deepStrictEqual(A.tage(items, w, 1506), [505, 505, 496]);
  assert.strictEqual(A.beste([{ options: [] }], 1000), null);
});

test("bisherige Stopps bleiben wählbar, doppelt gibt es sie nicht", () => {
  const r = A.runs(pts, stages)[0];
  const it = A.mitAlten([{ options: [o(500)] }, { options: [{ ...o(1000), lat: 49.5, lon: 6 }] }], pts, r);
  assert.deepStrictEqual(it.map((x) => x.options.map((y) => [!!y.alt, y.at_km])), [[[false, 500], [true, 401]], [[true, 795]]]);
});

test("neue Punktliste: Zwischenpunkt bleibt an seiner Stelle der Strecke, Rest der Reise unverändert", () => {
  const r = A.runs(pts, stages)[0], n = (name, at_km) => ({ at_km, punkt: { lat: 1, lon: 1, name } });
  const kms = [{ lat: 43.8, lon: 6, km: 0 }, { lat: 46, lon: 6, km: 620 }, { lat: 52.1, lon: 6, km: 1506 }];
  const neu = A.neuePunkte(pts, r, [n("A", 500), n("B", 1000)], kms);
  assert.deepStrictEqual(neu.map((p) => p.name), ["P52", "P43.8", "A", "P46", "B", "P52.1"]);
  assert.deepStrictEqual([neu[2].stop, neu[4].stop, neu[4].mode], [true, true, "noway"]);
  assert.strictEqual(neu[1], pts[1]);
});

test("andere Zahl von Fahrtagen: Nächte und Termine rücken mit", () => {
  const r = A.runs(pts, stages)[0];
  assert.deepStrictEqual(A.mitTagen([4, 1, 1, 0], [null, null, null, null], r, 4).nights, [4, 1, 1, 1, 0]);
  assert.deepStrictEqual(A.mitTagen([4, 1, 1, 0], [null, null, null, null], r, 2).nights, [4, 1, 0]);
  // Folge endet an einem festen Termin mit 5 Naechten
  const f = { first: 0, days: 2 };
  assert.deepStrictEqual(A.mitTagen([1, 5, 0], [null, "2027-06-08", null], f, 3), { nights: [1, 1, 5, 0], fixes: [null, null, "2027-06-08", null] });
});

test("Auswahl der Fahrtage: je Tag 300 km bis zum Limit, die bisherige Zahl immer", () => {
  const r = A.runs(pts, stages)[0];   // 1506 km
  assert.deepStrictEqual(A.auswahl(r, 600), [3, 4, 5]);
  assert.deepStrictEqual(A.auswahl(r, 800), [2, 3, 4, 5]);
  assert.deepStrictEqual(A.auswahl(r, 370), [3, 5]);
});

test("passend: nur bei zu später Ankunft weniger Fahrtage", () => {
  const r = { days: 4 }, nach = (d) => (n) => n - 4 + d;   // ein Fahrtag weniger = einen Tag frueher da
  assert.strictEqual(A.passend(r, [2, 3, 4, 5], nach(1)), 3);
  assert.strictEqual(A.passend(r, [3, 4, 5], nach(3)), 3);
  assert.strictEqual(A.passend(r, [4, 5], nach(1)), 4);
  assert.strictEqual(A.passend(r, [2, 3, 4, 5], nach(0)), 4);
  assert.strictEqual(A.passend(r, [2, 3, 4, 5], nach(-2)), 4);
});

test("folgen: auch gleich lange Fahrtage", () => {
  const gleich = [900, 480, 510, 520].map((km) => ({ km, min: km }));
  assert.strictEqual(A.folgen(pts, gleich).length, 1);
  assert.strictEqual(A.runs(pts, gleich).length, 0);
});
