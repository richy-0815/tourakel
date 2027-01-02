/* Kraftstoff des Fahrzeugs (Tourakel, seit 1.3.0): was Tankplan, Preise und Kosten davon wissen muessen – reine
   Funktionen, im Browser window.Kraftstoff, in Node per require (tests/js/kraftstoff.test.cjs).
   Profil: fuel = diesel | petrol | gas | electric (auch fuer Umweltzonen und Navi), octane = e5 | e10 (nur Benzin). */
(function (root) {
  const NAMES = { diesel: "Diesel", e5: "Super E5", e10: "Super E10", gas: "Gas", electric: "Elektro" };
  const NO_PLAN = "Für Gas und Elektro gibt es noch keinen Tankplan.";
  const fuelOf = (veh) => (veh && veh.fuel) || "diesel";

  /** Sorte fuer die Preisabfrage: diesel | e5 | e10, null = kein Tankplan (Gas, Elektro). */
  function kind(veh) {
    const f = fuelOf(veh);
    if (f === "petrol") return veh.octane === "e10" ? "e10" : "e5";
    return f === "gas" || f === "electric" ? null : "diesel";
  }
  const label = (veh) => NAMES[kind(veh) || fuelOf(veh)];
  const adblue = (veh) => kind(veh) === "diesel";

  /** Kommt die Tankstelle fuer dieses Fahrzeug infrage? OSM kennt nur fuel:diesel; ohne Diesel sind es meist reine
      Autogas-Stationen (diesel false ohne eigene Angabe oder mit LPG) – die haben auch kein Benzin. */
  function sells(poi, veh) {
    const f = poi.flags;
    if (!f) return true;
    if (f.card_only) return false;
    if (f.diesel !== false || !kind(veh)) return true;   // ohne Tankplan: einfach alle zeigen
    return kind(veh) !== "diesel" && !!f.diesel_known && !f.lpg;
  }

  const api = { NO_PLAN, kind, label, adblue, sells };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Kraftstoff = api;
})(typeof window !== "undefined" ? window : globalThis);
