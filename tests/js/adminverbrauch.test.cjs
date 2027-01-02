// node --test tests/js/  –  Admin „Verbrauch je Login“: Sortieren und Einheiten
const test = require("node:test");
const assert = require("node:assert");
const V = require("../../app/static/admin-verbrauch.js");

const rows = [{ name: "berta", laufzeit_s: 5 }, { name: "Anton", laufzeit_s: 100 }, { name: "carl", laufzeit_s: 5 }];
const names = (k, d) => V.sortRows(rows, k, d).map((r) => r.name);

test("nach Zahl, Gleichstand nach Name", () => {
  assert.deepStrictEqual(names("laufzeit_s", true), ["Anton", "berta", "carl"]);
  assert.deepStrictEqual(names("laufzeit_s", false), ["berta", "carl", "Anton"]);
  assert.strictEqual(rows[0].name, "berta");   // Eingabe bleibt unveraendert
});

test("nach Name in beide Richtungen", () => {
  assert.deepStrictEqual(names("name", false), ["Anton", "berta", "carl"]);
  assert.deepStrictEqual(names("name", true), ["carl", "berta", "Anton"]);
});

test("Einheiten", () => {
  assert.deepStrictEqual([0, 42, 90, 5400].map(V.dauer), ["–", "42 s", "1,5 min", "1,5 h"]);
  assert.deepStrictEqual([0, 200, 2.5e6, 3.25e9].map(V.groesse), ["–", "1 kB", "2,5 MB", "3,25 GB"]);
});
