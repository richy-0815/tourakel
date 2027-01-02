// node --test tests/js/  –  Browser-Einstellungen ziehen auf den neuen Namen um (1.5.0)
const test = require("node:test");
const assert = require("node:assert");
const U = require("../../app/static-tourakel/umzug.js");
const speicher = (d) => { const m = new Map(Object.entries(d)); return { m, get length() { return m.size; }, key: (i) => [...m.keys()][i],
  getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) }; };

test("umzug: kopiert einmal, überschreibt nichts, lässt Altes liegen", () => {
  const s = speicher({ "rig.profiles": "{1}", "rig.trip.A – B": "x", "rig.colW": "alt", "tourakel.colW": "neu", "ra.theme": "dark" });
  assert.strictEqual(U.umzug(s), 2);
  assert.deepStrictEqual([s.getItem("tourakel.profiles"), s.getItem("tourakel.trip.A – B"), s.getItem("tourakel.colW"), s.getItem("rig.profiles")], ["{1}", "x", "neu", "{1}"]);
  s.m.delete("tourakel.trip.A – B");
  assert.strictEqual(U.umzug(s), 0);   // gelöscht bleibt gelöscht
});

test("altesCookie", () => {
  assert.strictEqual(U.altesCookie("a=1; rig_profiles=%7B%7D; b=2"), "%7B%7D");
  assert.strictEqual(U.altesCookie("xrig_profiles=1"), null);
  assert.strictEqual(U.altesCookie(""), null);
});
