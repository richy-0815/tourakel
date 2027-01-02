/* Admin – Kachel „Verbrauch je Login“ (nur Oberadmin): sortierbare Tabelle aus /api/admin/usage.
   Reine Funktionen (sortRows, dauer, groesse) per require testbar. */
(function () {
  const num = (x, d) => (Number(x) || 0).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
  function dauer(s) {
    if (!(s > 0)) return "–";
    if (s < 60) return `${num(s, 0)} s`;
    if (s < 3600) return `${num(s / 60, 1)} min`;
    return `${num(s / 3600, 1)} h`;
  }
  function groesse(b) {
    if (!(b > 0)) return "–";
    if (b < 1e6) return `${num(Math.max(1, b / 1e3), 0)} kB`;
    if (b < 1e9) return `${num(b / 1e6, 1)} MB`;
    return `${num(b / 1e9, 2)} GB`;
  }
  /** Neue, sortierte Liste; bei Gleichstand immer nach Name aufsteigend. */
  function sortRows(rows, key, desc) {
    const byName = (a, b) => a.name.localeCompare(b.name, "de");
    return [...rows].sort((a, b) => {
      const d = key === "name" ? byName(a, b) : (a[key] || 0) - (b[key] || 0);
      return (desc ? -d : d) || byName(a, b);
    });
  }
  const COLS = [
    { key: "name", label: "Login" },
    { key: "laufzeit_s", label: "Laufzeit", fmt: dauer },
    { key: "speicher_b", label: "Speicher", fmt: groesse },
    { key: "analysen", label: "Analysen" },
    { key: "planungen", label: "Planungen" },
    { key: "tage", label: "Aktive Tage" },
  ];
  const api = { sortRows, dauer, groesse };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  const $ = (id) => document.getElementById(id);
  if (!$("vb-card")) return;
  const el = (tag, props, ...kids) => {
    const n = Object.assign(document.createElement(tag), props);
    n.append(...kids);
    return n;
  };
  const monthName = (m) => new Date(`${m}-15T12:00:00`).toLocaleDateString("de-DE", { month: "long", year: "numeric" });
  let rows = [], key = "laufzeit_s", desc = true, wanted = "";

  // Spaltenkoepfe bleiben stehen (nur aria-sort wechselt), damit der Tastatur-Fokus beim Sortieren nicht verloren geht
  function drawHead(cols) {
    $("vb-head").replaceChildren(...cols.map((c) => {
      const b = el("button", { type: "button", textContent: c.label });
      b.addEventListener("click", () => {
        if (key === c.key) desc = !desc;
        else { key = c.key; desc = c.key !== "name"; }   // Zahlen zuerst gross -> klein, Namen A -> Z
        draw(cols);
      });
      const th = el("th", { scope: "col" }, b);
      th.dataset.key = c.key;
      return th;
    }));
  }
  function draw(cols) {
    for (const th of $("vb-head").children) {
      if (th.dataset.key === key) th.setAttribute("aria-sort", desc ? "descending" : "ascending");
      else th.removeAttribute("aria-sort");
    }
    $("vb-rows").replaceChildren(...sortRows(rows, key, desc).map((r) => el("tr", {}, ...cols.map((c) => {
      const td = el("td", { textContent: c.fmt ? c.fmt(r[c.key]) : r[c.key] });
      if (c.key === "laufzeit_s") td.title = `Analysen ${dauer(r.analyse_s)} · Planungen ${dauer(r.plan_s)} · Paket-Bau ${dauer(r.bau_s)}`;
      return td;
    }))));
  }
  async function load(month) {
    wanted = month;
    $("vb-msg").hidden = false;
    $("vb-msg").textContent = "lädt …";
    try {
      const r = await fetch(`/api/admin/usage${month ? `?month=${month}` : ""}`);
      if (!r.ok) throw new Error(`Fehler ${r.status}`);
      const v = await r.json();
      if (wanted !== month) return;                      // inzwischen anderer Monat gewaehlt
      rows = v.rows;
      const cols = COLS.filter((c) => c.key !== "speicher_b" || rows.some((x) => "speicher_b" in x));
      $("vb-month").replaceChildren(...v.months.map((m) => el("option", { value: m, textContent: monthName(m), selected: m === v.month })));
      if (!$("vb-head").children.length) drawHead(cols);
      draw(cols);
      $("vb-msg").hidden = true;
    } catch (e) {
      if (wanted !== month) return;
      $("vb-rows").replaceChildren();                    // nie Zahlen eines anderen Monats stehen lassen
      $("vb-msg").textContent = `konnte nicht geladen werden: ${e.message}`;
    }
  }
  $("vb-month").addEventListener("change", (e) => load(e.target.value));
  load("");
})();
