const test = require("node:test");
const assert = require("node:assert");
const K = require("../../app/static-tourakel/kipppunkt.js");

test("Auslastung und Stufe", () => {
  assert.deepEqual(K.lage(0, 32, 78), { pct: 0, stufe: "ok" });
  assert.equal(K.lage(50, 32, 78).pct, 44);
  assert.equal(K.lage(60, 32, 78).stufe, "eng");
  assert.equal(K.lage(77, 32, 78).stufe, "eng");
  assert.deepEqual(K.lage(78, 32, 78), { pct: 69, stufe: "cloud" });
});

test("über 100 % bleibt die Zahl ehrlich", () => {
  assert.equal(K.lage(225, 32, 78).pct, 200);
});

test("Text nennt den Kipppunkt", () => {
  assert.match(K.text("ok", 78), /78/);
  assert.match(K.text("eng", 78), /78/);
  assert.match(K.text("cloud", 78), /Cloud/);
});
