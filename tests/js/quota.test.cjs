// node --test tests/js/  –  Speicher-Quota: Text und Ampel (Mein Konto, Benutzerverwaltung)
const test = require("node:test");
const assert = require("node:assert");
const Q = require("../../app/static-tourakel/quota.js");
const u = (mb, trips) => ({ bytes: mb * 1e6, trips, max_bytes: 5e8, max_trips: 100 });

test("Text", () => {
  assert.equal(Q.text(u(120, 14)), "120 MB von 500 MB, 14 von 100 Touren");
  assert.equal(Q.text(u(0, 0)), "0 MB von 500 MB, 0 von 100 Touren");
  assert.equal(Q.text(u(0.2, 1)), "0,2 MB von 500 MB, 1 von 100 Touren");
  assert.equal(Q.text({ ...u(1200, 3), max_bytes: 5e9 }), "1,2 GB von 5 GB, 3 von 100 Touren");
});

test("Ampel nimmt den schlechteren Wert", () => {
  assert.equal(Q.level(u(120, 14)), "");
  assert.equal(Q.level(u(400, 1)), "warn");
  assert.equal(Q.level(u(1, 80)), "warn");
  assert.equal(Q.level(u(500, 1)), "bad");
  assert.equal(Q.level(u(1, 130)), "bad");
});

test("Balken bleibt zwischen 0 und 100", () => {
  assert.equal(Q.percent(u(250, 0)), 50);
  assert.equal(Q.percent(u(900, 0)), 100);
  assert.equal(Q.percent(u(0, 0)), 0);
});
