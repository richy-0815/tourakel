/* Technik-Seite (1.6.4, #178): Regler „Ab wann in die Cloud?“. Zahlen kommen vom Server (data-Attribute).
   Reine Funktionen auch für node --test. */
(function (root) {
  const lage = (n, sek, kipp) => ({
    pct: Math.round((n * sek) / 36),
    stufe: n >= kipp ? "cloud" : n >= kipp * 0.7 ? "eng" : "ok",
  });
  const text = (stufe, kipp) => ({
    ok: `Reicht locker. Ab etwa ${kipp} Planungen pro Stunde wird es zu viel.`,
    eng: `Es wird eng, manche warten schon. Ab etwa ${kipp} Planungen pro Stunde ist Schluss.`,
    cloud: "Kipppunkt erreicht: Jetzt müsste Tourakel auf einen Server in der Cloud umziehen.",
  })[stufe];
  if (typeof module !== "undefined" && module.exports) { module.exports = { lage, text }; return; }

  const box = root.document.getElementById("kipp");
  if (!box) return;
  const regler = box.querySelector("input"), $ = (s) => box.querySelector(s);
  const sek = Number(box.dataset.sek), kipp = Number(box.dataset.kipp);
  function zeigen() {
    const n = Number(regler.value), l = lage(n, sek, kipp);
    box.dataset.stufe = l.stufe;
    $(".kp-n").textContent = n;
    $(".kp-pct").textContent = `${l.pct} %`;
    $(".kp-fill").style.width = `${Math.min(100, l.pct)}%`;
    const t = text(l.stufe, kipp), ziel = $(".kp-text");
    if (ziel.textContent !== t) ziel.textContent = t;   // Vorleser melden nur echte Wechsel
    regler.setAttribute("aria-valuetext", `${n} Planungen pro Stunde, ${l.pct} Prozent ausgelastet`);
  }
  regler.addEventListener("input", zeigen);
  zeigen();
})(typeof window !== "undefined" ? window : globalThis);
