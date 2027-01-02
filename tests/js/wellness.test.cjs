// node --test tests/js/  –  „🧖 Wellness“ (#154)
const test = require("node:test");
const assert = require("node:assert");
globalThis.CampFilter = require("../../app/static-tourakel/camps-filter.js");
const W = require("../../app/static-tourakel/wellness.js");
const S = require("../../app/static-tourakel/shops.js");

const mk = (kind, off, flags = {}) => ({ group: "wellness", name: kind, label: kind, km: 1, off, flags: { kind, ...flags } });
const P = [mk("sauna", 500, { hours: "Mo-Fr 09:00-12:00" }), mk("therme", 5000, { sauna: "likely" }), mk("bath", 3000), { group: "shop", km: 2, off: 1, flags: { kind: "sauna" } }];
const kinds = (l) => l.map((p) => p.flags.kind);

test("filterWellness: nur die eigene Gruppe, Art und Abstand", () => {
  assert.deepStrictEqual(kinds(W.filterWellness(P, {})), ["sauna", "therme", "bath"]);
  assert.deepStrictEqual(kinds(W.filterWellness(P, { kinds: ["therme"] })), ["therme"]);
  assert.deepStrictEqual(kinds(W.filterWellness(P, { near: true })), ["sauna", "bath"]);
  assert.deepStrictEqual(W.filterWellness(undefined, {}), []);
});

test("filterWellness openNow: Geschlossenes fällt weg, unbekannte Zeiten bleiben", () => {
  assert.deepStrictEqual(kinds(W.filterWellness(P, { openNow: true }, new Date(2027, 4, 30, 14, 0))), ["therme", "bath"]);
});

test("Zählung, Symbol, Abstand", () => {
  assert.deepStrictEqual(W.counts(P), { sauna: 1, therme: 1, spa: 0, bath: 1, camp: 0, platz: 0 });
  assert.strictEqual(W.icon(P[1]), "♨️");
  assert.deepStrictEqual([W.offText(850), W.offText(4240)], ["850 m", "4,2 km"]);
});

test("saunaText: nur bei Therme und Spa", () => {
  assert.deepStrictEqual([mk("therme", 1, { sauna: "yes" }), mk("therme", 1, { sauna: "no" }), P[1], mk("spa", 1, { sauna: "likely" }), P[0]].map(W.saunaText),
    ["mit Sauna", "ohne Sauna", "Sauna wahrscheinlich", "", ""]);
});

test("emptyText: Datenlücke, Ausland, nichts da", () => {
  assert.match(W.emptyText([{ t: "shop", label: "Einkaufen: bisher nur Deutschland" }]), /nur in Deutschland/);
  assert.match(W.emptyText([{ t: "shop", label: "Einkaufsdaten fehlen" }]), /nicht verfügbar/);
  assert.strictEqual(W.emptyText([{ t: "wellness", text: "weg" }]), "weg");
  assert.match(W.emptyText([]), /10 km/);
});

test("Hinweis je Reise nur einmal, auch für Wellness", () => {
  const n = [{ t: "shop", label: "a" }, { t: "wellness", label: "a" }, { t: "wellness", label: "a" }];
  assert.deepStrictEqual(S.dedupeHints(n), n.slice(0, 2));
});

test("byKm: nach km, bei Gleichstand das Nähere zuerst", () => {
  const l = [{ km: 2, off: 1 }, { km: 0, off: 900 }, { km: 0, off: 100 }].sort(W.byKm);
  assert.deepStrictEqual(l.map((p) => p.off), [100, 900, 1]);
});

test("Plätze (#159): Herkunft der Sauna-Angabe und Therme nebenan", () => {
  const src = (sauna, ...s) => W.saunaText(mk("camp", 1, { sauna, src: s }));
  assert.deepStrictEqual([src("yes", "osm", "web"), src("yes", "karte"), src("yes", "web"), src("likely", "web")],
    ["", "", "Sauna laut Website", "Sauna wahrscheinlich, laut Website"]);
  const near = (m, name) => W.nearText(mk("platz", 1, { near: { m, name } }));
  assert.deepStrictEqual([near(120, "Moor-Therme"), near(5, "Moor-Therme"), near(90, ""), W.nearText(mk("camp", 1))],
    ["120 m bis Moor-Therme", "direkt an Moor-Therme", "90 m bis Bad mit Sauna", ""]);
  assert.strictEqual(W.artText(mk("platz", 1, { art: "stell" })), "Stellplatz");
});
