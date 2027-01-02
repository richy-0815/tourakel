"use strict";
const test = require("node:test");
const assert = require("node:assert");
const K = require("../../app/static-tourakel/kraftstoff.js");
const F = require("../../app/static-tourakel/fuelplan.js");
const R = require("../../app/static-tourakel/reisezeile.js");
const T = require("../../app/static-tourakel/tripsum.js");
const B = require("../../app/static-tourakel/budget.js");

test("Sorte und Name: alte Profile ohne Angabe bleiben Diesel, Benzin ohne Sorte ist E5", () => {
  const of = (v) => [K.kind(v), K.label(v), K.adblue(v)];
  assert.deepStrictEqual(of({}), ["diesel", "Diesel", true]);
  assert.deepStrictEqual(of(undefined), ["diesel", "Diesel", true]);
  assert.deepStrictEqual(of({ fuel: "diesel", octane: "e10" }), ["diesel", "Diesel", true]);
  assert.deepStrictEqual(of({ fuel: "petrol" }), ["e5", "Super E5", false]);
  assert.deepStrictEqual(of({ fuel: "petrol", octane: "e10" }), ["e10", "Super E10", false]);
  assert.deepStrictEqual(of({ fuel: "gas" }), [null, "Gas", false]);
  assert.deepStrictEqual(of({ fuel: "electric" }), [null, "Elektro", false]);
});

test("Tankstellen: ohne Diesel nur für Dieselfahrer raus, reine Autogas-Stationen für alle", () => {
  const petrol = { fuel: "petrol" }, noDiesel = { flags: { diesel: false, diesel_known: true } };
  assert.ok(!K.sells(noDiesel, {}) && K.sells(noDiesel, petrol));
  assert.ok(!K.sells({ flags: { diesel: false, diesel_known: false } }, petrol));
  assert.ok(!K.sells({ flags: { diesel: false, diesel_known: true, lpg: true } }, petrol));
  assert.ok(!K.sells({ flags: { diesel: true, card_only: true } }, petrol));
  assert.ok(K.sells({ flags: { diesel: false, lpg: true } }, { fuel: "gas" }));
  assert.ok(K.sells({ flags: { diesel: true, lpg: true } }, petrol) && K.sells({}, petrol));
});

test("Preise und Texte mit dem Kraftstoff des Fahrzeugs", () => {
  const [s, a] = F.withLivePrices([{ osm: "a", km: 1 }, { osm: "b", km: 2 }], { a: { price: 1.85, kind: "e5" }, b: { price: 1.9, avg: true } });
  assert.strictEqual(s.price, 1.85);
  assert.strictEqual(a.localBase, 1.9);
  assert.strictEqual(R.summary({ start: 80, price: 1.9 }, { adblue: false, fuel: "Super E10" }), "Super E10 80 % · Schätzpreis 1,90 €/l");
  assert.deepStrictEqual(T.costParts(100, 1.9, "", "Super E5"), ["Super E5 ≈ 190 €"]);
  assert.match(T.summary([{ km: 10, nights: 0 }], 10, 2, "", "Super E5"), /Super E5 ≈ 20 €/);
  assert.strictEqual(B.build({ liters: 10, price: 2, fuel: "Super E5" }).lines[0].label, "Super E5");
});
