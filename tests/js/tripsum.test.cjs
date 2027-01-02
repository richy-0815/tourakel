// node --test tests/js/  –  Fahrplan-Zusammenfassung und späte Ankünfte (Ticket #92 Stufe 1)
const test = require("node:test");
const assert = require("node:assert");
const T = require("../../app/static-tourakel/tripsum.js");

const rows = [
  { i: 0, km: 512.4, nights: 1, arr: 15.2 },
  { i: 1, km: 430, nights: 3, arr: 16.5 },
  { i: 2, km: 291.6, nights: 0, arr: 14 },
];

test("counts: Fahrtage = Etappen, Standtage = Nächte − 1 außer am Ziel", () => {
  assert.deepStrictEqual(T.counts(rows), { drive: 3, rest: 2, km: 1234 });
  assert.deepStrictEqual(T.counts([{ i: 0, km: 100, nights: 5, arr: 12 }]), { drive: 1, rest: 0, km: 100 });
});

test("costParts wie die Kachel: Diesel nur mit Literpreis, Maut-Text unverändert", () => {
  assert.deepStrictEqual(T.costParts(120.4, 1.75, "ca. 85 €"), ["Diesel ≈ 211 €", "Maut ca. 85 €"]);
  assert.deepStrictEqual(T.costParts(120, 0, ""), []);
  assert.deepStrictEqual(T.costParts(120, 1.7, "ca. 30 € + 40 CHF"), ["Diesel ≈ 204 €", "Maut ca. 30 € + 40 CHF"]);
});

test("summary: eine Zeile, Einzahl/Mehrzahl, km mit Tausenderpunkt", () => {
  assert.strictEqual(T.summary(rows, 200, 1.8, "ca. 85 €"), "3 Fahrtage · 2 Standtage · 1.234 km · Diesel ≈ 360 € · Maut ca. 85 €");
  assert.strictEqual(T.summary([{ i: 0, km: 80, nights: 0, arr: 11 }], 0, 0, ""), "1 Fahrtag · 0 Standtage · 80 km");
  assert.strictEqual(T.summary([{ i: 0, km: 80, nights: 2, arr: 11 }, { i: 1, km: 20, nights: 0, arr: 12 }], 0, 0, ""),
    "2 Fahrtage · 1 Standtag · 100 km");
});

test("late/lateText: nur Ankünfte nach 16:00", () => {
  assert.deepStrictEqual(T.late(rows), [2]);
  assert.match(T.lateText(rows), /^Etappe 2 kommt erst nach 16:00 an/);
  const more = [{ i: 0, arr: 16.01 }, { i: 1, arr: 16 }, { i: 2, arr: 17 }, { i: 3, arr: 18 }];
  assert.match(T.lateText(more), /^Etappe 1, 3 und 4 kommen erst nach 16:00 an/);
  assert.strictEqual(T.lateText([{ i: 0, arr: 16 }]), "");
});

// Ticket #92 Stufe 2: Reisezeitraum
const reise = [{ i: 0, day: 0, nights: 1 }, { i: 1, day: 1, nights: 3 }, { i: 2, day: 4, nights: 1 }, { i: 3, day: 5, nights: 0 }];

test("period: freie bzw. fehlende Tage zwischen Start und Ende", () => {
  assert.deepStrictEqual(T.period("2027-06-01", "2027-06-14", reise), { span: 13, used: 5, free: 8 });
  assert.deepStrictEqual(T.period("2027-06-01", "2027-06-04", reise), { span: 3, used: 5, free: -2 });
  assert.strictEqual(T.period("", "2027-06-14", reise), null);
  assert.strictEqual(T.period("2027-06-14", "2027-06-01", reise), null);
  assert.deepStrictEqual(T.period("2027-03-27", "2027-03-29", [{ i: 0, day: 0, nights: 0 }]), { span: 2, used: 0, free: 2 });   // Zeitumstellung egal
});

test("spread even: freie Tage reihum, wer am wenigsten hat zuerst", () => {
  assert.deepStrictEqual(T.spread(reise, 8, "even"), [5, 4, 4]);   // 1+3+1 + 8 = 13 Nächte
  assert.deepStrictEqual(T.spread(reise, 1, "even"), [2, 3, 1]);
  assert.deepStrictEqual(T.spread(reise, 0, "even"), [1, 3, 1]);
  assert.deepStrictEqual(T.spread([{ i: 0, day: 0, nights: 0 }], 5, "even"), []);   // nur Start -> Ziel: nichts zu verteilen
});

test("spread one: alle an ein Etappenziel, höchstens 30 Nächte", () => {
  assert.deepStrictEqual(T.spread(reise, 8, "one", 1), [1, 11, 1]);
  assert.deepStrictEqual(T.spread(reise, 40, "one", 0), [30, 3, 1]);
  assert.deepStrictEqual(T.spread(reise, 2, "one", 9), [1, 3, 3]);   // Index außerhalb -> letztes Etappenziel
});

test("spread cut: fehlende Tage bei den längsten Aufenthalten abziehen, nie unter 1", () => {
  assert.deepStrictEqual(T.spread(reise, -2, "cut"), [1, 1, 1]);
  assert.deepStrictEqual(T.spread(reise, -5, "cut"), [1, 1, 1]);
  assert.deepStrictEqual(T.spread(reise, -2, "even"), [1, 3, 1]);   // ohne „cut“ nichts wegnehmen
});

test("periodText", () => {
  assert.match(T.periodText({ span: 13, used: 5, free: 8 }), /13 Tage Reisezeit, davon 5 Tage .* 8 Tage sind noch frei/);
  assert.match(T.periodText({ span: 5, used: 5, free: 0 }), /passt genau/);
  assert.match(T.periodText({ span: 3, used: 5, free: -2 }), /^Es fehlen 2 Tage/);
  assert.match(T.periodText({ span: 4, used: 5, free: -1 }), /^Es fehlt 1 Tag:/);
  assert.strictEqual(T.periodText(null), "");
});

// 1.5.0: feste Termine – Start Mo 17.05.2027, Verdon So 30.05. bis Fr 04.06. (5 Nächte)
test("place: Fahrtag liegt auf dem festen Termin, freie Tage stehen davor", () => {
  assert.deepStrictEqual(T.place([1, 5, 1, 0], [null, "2027-05-30", null, null], "2027-05-17"), [
    { day: 0, gap: 0, late: 0 }, { day: 13, gap: 12, late: 0 }, { day: 18, gap: 0, late: 0 }, { day: 19, gap: 0, late: 0 }]);
  assert.deepStrictEqual(T.place([5, 0], ["2027-05-30", null], "2027-05-17").map((d) => [d.day, d.gap]), [[13, 13], [18, 0]]);
});

test("place: zu spät bleibt beim echten Tag; ohne Start oder Termin wie bisher", () => {
  assert.deepStrictEqual(T.place([4, 2, 0], [null, "2027-05-19", null], "2027-05-17"), [
    { day: 0, gap: 0, late: 0 }, { day: 4, gap: 0, late: 2 }, { day: 6, gap: 0, late: 0 }]);
  assert.deepStrictEqual(T.place([1, 3, 0], [null, "2027-05-30", null], "").map((d) => d.day), [0, 1, 4]);
  assert.deepStrictEqual(T.place([1, 0], [], "2027-05-17").map((d) => d.day), [0, 1]);
});

test("place: mehrere feste Termine, jeder zählt ab dem davor", () => {
  assert.deepStrictEqual(T.place([2, 1, 1, 0], ["2027-05-18", null, "2027-05-25", null], "2027-05-17").map((d) => [d.day, d.gap]),
    [[1, 1], [3, 0], [8, 4], [9, 0]]);
});

test("stopsFor/spread: feste Termine ändern sich nie von selbst", () => {
  const r = [{ nights: 1 }, { nights: 1 }, { nights: 5, fix: "2027-05-30" }, { nights: 2 }, { nights: 0 }];
  assert.deepStrictEqual(T.stopsFor(r, 2), [0, 1]);
  assert.deepStrictEqual(T.stopsFor(r), [3]);
  assert.deepStrictEqual(T.stopsFor(r.map(({ nights }) => ({ nights }))), [0, 1, 2, 3]);
  assert.deepStrictEqual(T.stopsFor([{ nights: 5, fix: "2027-05-30" }, { nights: 0 }], 0), []);
  assert.deepStrictEqual(T.spread(r, 11, "even", 0, [0, 1]), [7, 6, 5, 2]);
  assert.deepStrictEqual(T.spread(r, 3, "one", 0, [3]), [1, 1, 5, 5]);
  assert.deepStrictEqual(T.spread(r, -3, "cut", 0, [3]), [1, 1, 5, 1]);
  assert.deepStrictEqual(T.spread(r, 3, "even", 0, []), [1, 1, 5, 2]);
});

test("periodText mit festem Termin", () => {
  assert.match(T.periodText({ span: 20, used: 18, free: 2 }, true), /2 Tage sind noch frei nach dem letzten festen Termin/);
  assert.match(T.periodText({ span: 18, used: 18, free: 0 }, true), /nach dem letzten festen Termin passt es genau/);
});

test("arrival: Tag der Rückkehr gegen das Ende", () => {
  const rows = T.place([4, 1, 1, 0], [], "2027-05-31").map((d, i) => ({ i, ...d }));   // Mo 31.05. + 6 Tage
  const text = (ende, heim) => T.arrivalText(T.arrival("2027-05-31", ende, rows), heim);
  assert.deepStrictEqual(T.arrival("2027-05-31", "2027-06-05", rows), { date: "2027-06-06", end: "2027-06-05", diff: 1 });
  assert.strictEqual(text("2027-06-05", true), "Zurück am So 06.06., 1 Tag nach eurem Ende (Sa 05.06.)");
  assert.strictEqual(text("2027-06-08", false), "Am Ziel am So 06.06., 2 Tage vor eurem Ende (Di 08.06.)");
  assert.strictEqual(text("2027-06-06", true), "Zurück am So 06.06., genau an eurem Ende");
  assert.strictEqual(text("", true), "Zurück am So 06.06.");
  assert.strictEqual(text("2027-05-01", true), "Zurück am So 06.06.");   // Ende vor dem Start zaehlt nicht
  assert.strictEqual(T.arrival("", "2027-06-05", rows), null);
  assert.strictEqual(T.arrivalText(null), "");
  assert.strictEqual(T.arrival("2026-12-30", "", [{ day: 3 }]).date, "2027-01-02");
});

test("heim: Rundreise endet nahe am Start", () => {
  const berlin = { lat: 52.5, lon: 13.4 };
  assert.strictEqual(T.heim(berlin, { lat: 52.65, lon: 13.3 }), true);
  assert.strictEqual(T.heim(berlin, { lat: 43.8, lon: 6.5 }), false);
  assert.strictEqual(T.heim(berlin, null), false);
});
