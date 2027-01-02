// node --test tests/js/  –  Wellness-Karte (/wellness, #158)
const test = require("node:test");
const assert = require("node:assert");
const K = require("../../app/static-tourakel/wellness-seite.js");
const P = require("../../app/static/plantext.js");

const mk = (name, lat, lon, addr) => ({ name, lat, lon, osm: "way/12", flags: { kind: "therme", addr } });
const O = [mk("Röder-Therme", 50, 10, "Am Bad 1, Bad Kissingen"), mk("Stadtsauna", 52, 13, "Berlin"), mk("Schloßbad", 48, 8)];
const names = (l) => l.map((p) => p.name);

test("suche: Name und Ort, Umlaute und ß egal, alle Wörter", () => {
  assert.deepStrictEqual(names(K.suche(O, "roder")), ["Röder-Therme"]);
  assert.deepStrictEqual(names(K.suche(O, "THERME kissingen")), ["Röder-Therme"]);
  assert.deepStrictEqual(names(K.suche(O, "schlossbad")), ["Schloßbad"]);
  assert.deepStrictEqual(names(K.suche(O, "therme berlin")), []);
  assert.strictEqual(K.suche(O, "  ").length, 3);
});

test("nachAbstand: nächste zuerst, Eingabe bleibt", () => {
  assert.deepStrictEqual(names(K.nachAbstand(O, { lat: 52, lon: 12 })), ["Stadtsauna", "Röder-Therme", "Schloßbad"]);
  assert.strictEqual(O[0].name, "Röder-Therme");
});

test("tourLink -> PlanText.dazu: der Ort kommt unverändert im Planer an", () => {
  const p = mk("Bad & Sauna <b>„X“</b>", 50.1234567, 10.5);
  const url = K.tourLink(p);
  assert.ok(url.startsWith("/?dazu=50.123457"));
  assert.deepStrictEqual(P.dazu(url.slice(1)), { lat: 50.123457, lon: 10.5, name: p.name, stop: false, poi: { osm: "way/12", what: "wellness", kind: "therme" } });
});

test("dazu: Unbrauchbares wird abgelehnt oder weggelassen", () => {
  for (const s of ["", "?tour=x", "?dazu=", "?dazu=abc", "?dazu=95,10", "?dazu=50,190", "?dazu=50"]) assert.strictEqual(P.dazu(s), null, s);
  const w = P.dazu("?dazu=50,10&osm=javascript:1&art=%3Cb%3E&name=" + "x".repeat(300));
  assert.deepStrictEqual([w.poi.osm, w.poi.kind, w.name.length], [null, null, 120]);
  assert.strictEqual(P.dazu("?dazu=50,10").name, "Ort von der Karte");
});
