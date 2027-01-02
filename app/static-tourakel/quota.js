/* Speicher-Quota (0.99.0, nur Tourakel): Text, Ampel und Balken für „Mein Konto“ und die Benutzerverwaltung.
   Stand vom Server: {bytes, trips, max_bytes, max_trips}. Reine Funktionen auch für node --test. */
(function (root) {
  const size = (b) => {
    const gb = b >= 1e9, x = b / (gb ? 1e9 : 1e6);
    return `${x.toLocaleString("de-DE", { maximumFractionDigits: x < 10 ? 1 : 0 })} ${gb ? "GB" : "MB"}`;
  };
  const share = (q) => Math.max(q.bytes / q.max_bytes, q.trips / q.max_trips);
  const text = (q) => `${size(q.bytes)} von ${size(q.max_bytes)}, ${q.trips} von ${q.max_trips} Touren`;
  const level = (q) => (share(q) >= 1 ? "bad" : share(q) >= 0.8 ? "warn" : "");
  const percent = (q) => Math.min(100, Math.round((q.bytes / q.max_bytes) * 100));
  const api = { text, level, percent };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  root.Quota = api;
})(typeof window !== "undefined" ? window : globalThis);
