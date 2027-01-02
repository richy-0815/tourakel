// node --test tests/js/  –  Aufenthalte und Fahrpausen
const test = require("node:test");
const assert = require("node:assert");
const A = require("../../app/static-tourakel/aufenthalt.js");

test("fmt", () => {
  assert.deepStrictEqual([0, 15, 45, 60, 90, 120, 135].map(A.fmt), ["0 min", "15 min", "45 min", "1 h", "1:30 h", "2 h", "2:15 h"]);
});

test("byStage: Aufenthalte je Etappe mit km ab Etappenstart, Nacht beginnt neue Etappe", () => {
  const pts = [{}, { stay: 120, name: "Dom" }, { stop: true, stay: 60 }, {}, { stay: 30, name: "See" }, {}];
  const legs = [{ km: 50, to: 1 }, { km: 70, to: 2 }, { km: 40, to: 4 }, { km: 25, to: 5 }];
  assert.deepStrictEqual(A.byStage(pts, legs), [[{ km: 50, min: 120, name: "Dom" }], [{ km: 40, min: 30, name: "See" }]]);
});

test("byStage: ohne Abschnitte oder Aufenthalte leer", () => {
  assert.deepStrictEqual(A.byStage([{}, {}], [{ km: 10, to: 1 }]), [[]]);
  assert.deepStrictEqual(A.byStage([{}, {}], null), [[]]);
  assert.strictEqual(A.sumMin([{ min: 30 }, { min: 90 }]), 120);
});

test("pauseHours: geschätzt wie bisher, 20 min je volle 2 h, ohne", () => {
  assert.strictEqual(A.pauseHours(250, 4), 0.75);
  assert.strictEqual(A.pauseHours(800, 9), 1.75);
  assert.strictEqual(A.pauseHours(300, 4.5, "2h20"), 40 / 60);
  assert.strictEqual(A.pauseHours(300, 4, "2h20"), 20 / 60);    // genau 4 h: Pause nach 2 h, am Ziel keine
  assert.strictEqual(A.pauseHours(100, 1.5, "2h20"), 0);
  assert.strictEqual(A.pauseHours(500, 6, "none"), 0);
});

test("shiftPoints: Punkte hinter dem Aufenthalt später, davor unverändert", () => {
  const p = [[48, 11, "2027-05-24T06:00:00.000Z", 0], [48.1, 11.1, "2027-05-24T07:00:00.000Z", 60], [48.2, 11.2, "2027-05-24T08:00:00.000Z", 120]];
  const out = A.shiftPoints(p, [{ km: 60, min: 90 }]);
  assert.deepStrictEqual(out.map((x) => x[2]), ["2027-05-24T06:00:00.000Z", "2027-05-24T08:30:00.000Z", "2027-05-24T09:30:00.000Z"]);
  assert.strictEqual(A.shiftPoints(p, []), p);
  assert.deepStrictEqual(A.shiftPoints(p, [{ km: 10, min: 30 }], 100)[1][2], "2027-05-24T07:00:00.000Z");   // k0 verschiebt die Zählung
});

test("Nächte am Nacht-Punkt (#45): je Etappe, Start/Ziel zählen nicht, letzte Etappe null", () => {
  const pts = [{ stop: true, nights: 9 }, { stop: true, nights: 3 }, {}, { stop: true }, { stop: true, nights: 99 }, { nights: 2 }];
  assert.deepStrictEqual(A.nightStops(pts), [1, 3, 4]);
  assert.deepStrictEqual(A.nightsByStage(pts), [3, null, null, null]);   // 99 ungültig
  assert.deepStrictEqual(A.nightsByStage([{}]), []);
  assert.deepStrictEqual(A.fixByStage([{}, { stop: true, fix: "2027-05-30" }, { fix: "2027-06-01" }, { stop: true, fix: "bald" }, {}]), ["2027-05-30", null, null]);
  assert.deepStrictEqual(A.fixByStage([]), []);
  assert.deepStrictEqual(A.nightsByStage([{}, {}]), [null]);
});

test("Nächte im Fahrplan: Punkt vor Browser-Speicher vor Reise-Datei, sonst 1 bzw. 0 am Ziel", () => {
  assert.strictEqual(A.resolveNights(3, 2, 1, false), 3);
  assert.strictEqual(A.resolveNights(null, 2, 1, false), 2);
  assert.strictEqual(A.resolveNights(null, undefined, 4, false), 4);
  assert.strictEqual(A.resolveNights(null, undefined, undefined, false), 1);
  assert.strictEqual(A.resolveNights(null, undefined, undefined, true), 0);
  assert.strictEqual(A.resolveNights(0, 2, 1, false), 0);   // 0 Nächte ist erlaubt (weiter am selben Tag)
  assert.strictEqual(A.resolveNights(-1, 31, "2", false), 1);
});

test("Startdatum der Tour: nur echte Tage", () => {
  assert.equal(A.startOk("2027-05-14"), "2027-05-14");
  for (const v of ["2027-02-30", "14.05.2027", "", null, 5, "2027-05-14T08:00"]) assert.equal(A.startOk(v), null);
});

test("Abfahrt je Etappe: Zeit hängt am Punkt, an dem die Etappe beginnt", () => {
  const pts = [{ dep: "07:00" }, { dep: "10:00" }, { stop: true, dep: "9:5" }, { stop: true, dep: "11:15" }, { dep: "12:00" }];
  assert.deepStrictEqual(A.depByStage(pts), ["07:00", null, "11:15"]);
  assert.deepStrictEqual(A.depStops([{}]), []);
  assert.equal(A.zeitOk("24:00"), null);
});

test("Etappen heißen nach ihren Orten", () => {
  const kurz = (p) => p.name.split(",")[0];
  const pts = [{ name: "Am Pilz, Berlin, Deutschland" }, { name: "Pause" }, { name: "Gambach", stop: true }, { name: "", stop: true }, { name: "Seelbach" }];
  assert.deepStrictEqual(A.stageNames(pts, kurz), ["Am Pilz → Gambach", null, null]);
  assert.deepStrictEqual(A.stageNames(pts.slice(0, 3), kurz), ["Am Pilz → Gambach"]);
  assert.deepStrictEqual(A.stageNames([], kurz), []);
});

test("kurze Fahrtage: unter 300 km nur mit Bestätigung (1.0.0)", () => {
  const pts = [{}, { stop: true }, {}, { stop: true }, {}], st = [{ km: 500 }, { km: 180.4 }, { km: 299.4 }];
  assert.deepEqual(A.shortStages(pts, st), [{ i: 1, pt: 1, km: 180 }, { i: 2, pt: 3, km: 299 }]);
  pts[1].short_ok = 180;
  assert.deepEqual(A.shortStages(pts, st).map((s) => s.i), [2]);
  st[1].km = 170;   // kleine Änderung: bleibt bestätigt
  assert.deepEqual(A.shortStages(pts, st).map((s) => s.i), [2]);
  st[1].km = 60;    // viel kürzer: neu fragen
  assert.deepEqual(A.shortStages(pts, st).map((s) => s.i), [1, 2]);
  assert.deepEqual(A.shortStages([{}, {}], [{ km: 50 }]), []);   // ohne Übernachtung kein Hinweis
  assert.deepEqual(A.shortStages(pts, [{ km: 50 }]), []);        // Etappen passen nicht zu den Punkten
  const py = require("node:fs").readFileSync(require("node:path").join(__dirname, "../../app/nights.py"), "utf8");
  assert.equal(Number(/^MIN_TAG_KM = (\d+)/m.exec(py)[1]), A.SHORT_KM);
});

test("Durchfahren: Länge des Fahrtags ohne diese Nacht (1.0.0)", () => {
  const e = { stage: 4, end_min: 900, end_km: 1200.4 }, a = { ...e, day: 1, at_min: 300, at_km: 405 }, b = { ...e, day: 2, at_min: 600, at_km: 810 };
  const andere = { stage: 5, day: 1, at_min: 200, at_km: 250, end_min: 400, end_km: 500 }, keine = () => false;
  assert.deepEqual(A.throughDay([andere], andere, keine), { min: 400, km: 500 });
  assert.deepEqual(A.throughDay([a, b, andere], a, keine), { min: 600, km: 810 });          // bis zur nächsten Nacht
  assert.deepEqual(A.throughDay([a, b, andere], b, keine), { min: 600, km: 795 });          // ab der Nacht davor
  assert.deepEqual(A.throughDay([a, b, andere], a, (x) => x === b), { min: 900, km: 1200 }); // beide weg: ganze Etappe
  assert.equal(A.throughDay([{ stage: 1, at_min: 5, at_km: 5 }], { stage: 1 }, keine), null);
});
