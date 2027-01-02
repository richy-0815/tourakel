/* Einmaliger Umzug der Browser-Einstellungen (1.5.0): Schluessel hiessen bis 1.4.0 „rig.…“. Laeuft vor allen anderen Skripten.
   Kopiert nur, was es unter dem neuen Namen noch nicht gibt; die alten Eintraege bleiben fuer ein Zurueck auf 1.4.0 liegen. */
(function (root) {
  const ALT = "rig.", NEU = "tourakel.", FERTIG = "tourakel.umzug";
  /** -> Zahl der kopierten Eintraege */
  function umzug(st) {
    if (st.getItem(FERTIG)) return 0;
    const alt = Array.from({ length: st.length }, (_, i) => st.key(i)).filter((k) => k && k.startsWith(ALT));
    let n = 0;
    for (const k of alt) {
      const neu = NEU + k.slice(ALT.length);
      if (st.getItem(neu) === null) { st.setItem(neu, st.getItem(k)); n++; }
    }
    st.setItem(FERTIG, "1");
    return n;
  }
  /** Fahrzeugprofile im Cookie: Wert unter dem alten Namen oder null */
  const altesCookie = (c) => ((c || "").match(/(?:^|; )rig_profiles=([^;]*)/) || [])[1] || null;
  if (typeof module !== "undefined" && module.exports) { module.exports = { umzug, altesCookie }; return; }
  root.Umzug = { altesCookie };
  try { umzug(root.localStorage); } catch { /* privat oder voll: dann gelten die Einstellungen am Login */ }
})(typeof window !== "undefined" ? window : globalThis);
