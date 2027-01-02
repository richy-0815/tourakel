// node --test tests/js/  –  „Schnittstelle“ im Konto: Texte je Schlüssel
const test = require("node:test");
const assert = require("node:assert");
const K = require("../../app/static-tourakel/konto-schluessel.js");

test("usedText: nie, heute, gestern, Datum", () => {
  const now = new Date("2026-12-29T00:30:00");
  assert.equal(K.usedText(null, now), "noch nie benutzt");
  assert.equal(K.usedText("2026-12-29T00:10:00", now), "zuletzt benutzt heute");
  assert.equal(K.usedText("2026-12-28T23:50:00", now), "zuletzt benutzt gestern");
  assert.equal(K.usedText("2026-12-03T08:00:00", now), "zuletzt benutzt am 03.12.26");
  assert.equal(K.usedText("2026-12-29T09:00:00", now), "zuletzt benutzt heute");   // Uhr des Browsers geht nach
});

test("countText", () => {
  assert.equal(K.countText(2), "2 von 5 Schlüsseln");
  assert.equal(K.countText(0, 5), "0 von 5 Schlüsseln");
});
