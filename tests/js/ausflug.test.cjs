const test = require("node:test");
const assert = require("node:assert");
const A = require("../../app/static-tourakel/ausfluglink.js");

test("Adresse hin und zurück", () => {
  const h = A.href({ lat: 53.5140001, lon: 12.685, name: "Platz & See" }, "0123456789ab");
  assert.deepEqual(A.lesen(h.slice(h.indexOf("?"))), { start: { lat: 53.514, lon: 12.685, name: "Platz & See" }, tour: "0123456789ab", id: null });
  assert.equal(A.lesen(A.href({ lat: -1, lon: -2 }).slice(8)).tour, null);
});

test("Unsinn in der Adresse wird ignoriert", () => {
  for (const s of ["", "?ab=1", "?ab=95,1", "?ab=1,200", "?ab=x,y", "?tour=../x&id=<b>"]) assert.deepEqual(A.lesen(s), { start: null, tour: null, id: null });
});

test("Eckdaten: fehlende Werte fallen weg", () => {
  assert.equal(A.eckdaten({ km: 22.9, minuten: 84, hoch: 1404 }), "22,9 km · ca. 1:24 h · 1.404 m bergauf");
  assert.equal(A.eckdaten({ km: 5, minuten: null, hoch: null }), "5 km");
  assert.equal(A.eckdaten({ km: 1, minuten: 59.7, hoch: 0 }), "1 km · ca. 1:00 h · 0 m bergauf");
});

test("Neuer Punkt kommt an die Stelle mit dem kleinsten Umweg", () => {
  const p = (lat, lon) => ({ lat, lon }), l = [p(47, 11), p(47, 11.1), p(47.1, 11.1)];
  assert.equal(A.stelle([], p(47, 11)), 0);
  assert.equal(A.stelle([l[0]], p(47, 11)), 1);
  assert.equal(A.stelle(l, p(47, 11.05)), 1);
  assert.equal(A.stelle(l, p(47.05, 11.1)), 2);
  assert.equal(A.stelle(l, p(47.05, 11.05), true), 3);   // Rückweg der Runde
});
