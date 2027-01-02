/* Mein Konto – „Schnittstelle“ (nur Tourakel, 1.0.0): Schlüssel für eigene Programme anlegen und löschen.
   Reine Funktionen (usedText, countText) auch fuer node --test; im Browser window.KontoSchluessel. */
(function (root) {
  const two = (n) => String(n).padStart(2, "0");
  const datum = (t) => `${two(t.getDate())}.${two(t.getMonth() + 1)}.${two(t.getFullYear() % 100)}`;
  const tag = (t) => new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime();

  function usedText(iso, now = new Date()) {
    if (!iso) return "noch nie benutzt";
    const t = new Date(iso), n = Math.round((tag(now) - tag(t)) / 864e5);
    return `zuletzt benutzt ${n <= 0 ? "heute" : n === 1 ? "gestern" : `am ${datum(t)}`}`;
  }
  const countText = (n, max = 5) => `${n} von ${max} Schlüsseln`;

  const api = { usedText, countText };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  root.KontoSchluessel = api;

  /* ---------------------------------------------------------------- Seite */
  const $ = (id) => document.getElementById(id);
  const form = $("ks-form");
  if (!form) return;
  const csrf = () => (document.cookie.match(/(?:^|; )ra_csrf=([^;]+)/) || [])[1] || "";
  const URL_ = "/api/me/schluessel";

  async function send(method, url, body) {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json", "X-RA-CSRF": csrf() },
      body: body ? JSON.stringify(body) : undefined });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || `Fehler ${r.status}`);
    return j;
  }
  function note(text, bad) {
    const m = $("ks-msg");
    m.textContent = text;
    m.className = bad ? "lg-err" : "lg-ok";
    m.hidden = !text;
  }
  function zeile(k) {
    const li = document.createElement("li"), b = document.createElement("b"), s = document.createElement("small"), x = document.createElement("button");
    b.textContent = k.name;   // Namen nur als Text einsetzen
    s.textContent = `angelegt am ${datum(new Date(k.created))} · ${usedText(k.used)}`;
    Object.assign(x, { type: "button", className: "ghost small", textContent: "Löschen", title: `Schlüssel „${k.name}“ löschen` });
    x.addEventListener("click", async () => {
      if (!confirm(`Schlüssel „${k.name}“ löschen? Programme mit diesem Schlüssel kommen dann nicht mehr rein.`)) return;
      try {
        await send("DELETE", `${URL_}/${encodeURIComponent(k.id)}`);
        $("ks-neu").hidden = true;
        note("Schlüssel gelöscht.");
      } catch (e) { note(e.message, true); }
      load();
    });
    li.append(b, s, x);
    return li;
  }
  async function load() {
    try {
      const j = await send("GET", URL_);
      $("ks-sum").textContent = countText(j.keys.length, j.max);
      $("ks-liste").replaceChildren(...j.keys.map(zeile));
      form.closest("details").hidden = j.keys.length >= j.max;
    } catch { $("ks-sum").textContent = "konnte nicht geladen werden"; }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const k = await send("POST", URL_, { name: form.elements.name.value, password: form.elements.password.value });
      form.reset();
      note("");
      $("ks-key").value = k.key;
      $("ks-neu").hidden = false;
      $("ks-key").select();
    } catch (err) { note(err.message, true); }
    load();
  });
  $("ks-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("ks-key").value); note("Schlüssel kopiert."); }
    catch { $("ks-key").select(); note("Bitte von Hand kopieren.", true); }
  });
  load();
})(typeof window !== "undefined" ? window : globalThis);
