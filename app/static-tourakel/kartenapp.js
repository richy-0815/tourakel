// Ort in einer anderen App oeffnen (statt OSM-Seite): Android geo: (Auswahl: Google Maps, OsmAnd, Tourakel Navi …),
// iPhone/iPad/Mac Apple Karten, sonst Google Maps im Browser; dazu Koordinaten zum Kopieren
const UA = navigator.userAgent;
const IS_ANDROID = /Android/i.test(UA), IS_APPLE = /iPhone|iPad|iPod|Macintosh/i.test(UA);
// biome-ignore lint/correctness/noUnusedVariables: globale Funktion, wird von tourakel.js und detailcard.js (andere Skripte) genutzt
function appHref(lat, lon, name) {
  const ll = `${(+lat).toFixed(6)},${(+lon).toFixed(6)}`, q = encodeURIComponent(name || "Ziel");
  if (IS_ANDROID) return `geo:${ll}?q=${ll}(${q})`;
  if (IS_APPLE) return `https://maps.apple.com/?ll=${ll}&q=${q}`;
  return `https://www.google.com/maps/search/?api=1&query=${ll}`;
}
// Koordinaten kopieren – ueberall auf der Seite und in Karten-Popups
document.addEventListener("click", (e) => {
  const b = e.target.closest("button.coord");
  if (!b) return;
  e.stopPropagation();
  const done = () => { const t = b.textContent; b.textContent = "✓ kopiert"; setTimeout(() => { b.textContent = t; }, 1400); };
  (navigator.clipboard ? navigator.clipboard.writeText(b.dataset.copy) : Promise.reject()).then(done)
    .catch(() => { window.prompt("Koordinaten:", b.dataset.copy); });
}, true);
