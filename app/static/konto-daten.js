/* „Meine Daten“: Übersicht im Konto (/api/me/data/overview, Kennungen kt-…) und im Admin-Fenster (admin.js, adm-…).
   Der Download im Konto ist ein normaler Link. */
(function () {
  const $ = (id) => document.getElementById(id);
  const two = (n) => String(n).padStart(2, "0");
  const when = (s) => {
    const t = new Date(s * 1000);
    return `${two(t.getDate())}.${two(t.getMonth() + 1)}. ${two(t.getHours())}:${two(t.getMinutes())}`;
  };
  const el = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });

  function fill(dl, rows) {
    dl.replaceChildren();
    for (const r of rows) dl.append(el("dt", r.label), el("dd", r.value));
  }

  function show(pfx, v) {
    fill($(`${pfx}-daten-stored`), v.gespeichert);
    fill($(`${pfx}-daten-month`), v.monat.werte);
    const body = $(`${pfx}-logins-body`);
    body.replaceChildren();
    $(`${pfx}-logins-sum`).textContent = `(${v.anmeldungen.length})`;
    if (!v.anmeldungen.length) {
      const td = el("td", "keine");
      td.colSpan = 4;
      const tr = document.createElement("tr");
      tr.append(td);
      body.append(tr);
      return;
    }
    for (const a of v.anmeldungen) {
      const tr = document.createElement("tr");
      tr.append(el("td", when(a.t)), el("td", a.device), el("td", a.ip), el("td", a.ok ? "✓" : "✗ Fehlversuch"));
      if (!a.ok) tr.className = "bad";
      body.append(tr);
    }
  }
  /** Leeren und eine Zeile Text zeigen („lädt …“, Fehler) – damit nie Werte eines anderen Logins stehen bleiben. */
  function note(pfx, text) {
    $(`${pfx}-daten-stored`).replaceChildren(el("dt", text));
    $(`${pfx}-daten-month`).replaceChildren();
    $(`${pfx}-logins-body`).replaceChildren();
    $(`${pfx}-logins-sum`).textContent = "";
  }
  window.DatenUebersicht = { show, note };

  if (!$("kt-daten")) return;
  fetch("/api/me/data/overview").then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
    .then((v) => show("kt", v)).catch(() => note("kt", "konnte nicht geladen werden"));
})();
