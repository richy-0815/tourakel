"""Wellness-Karte (nur Tourakel, #158): /wellness zeigt alle Saunen, Thermen und Spas ohne geplante Route.

Nur mit Anmeldung, deshalb weder in hauptseite.public_paths noch in der Sitemap. Die Orte kommen aus demselben Datensatz wie der
Reiter „Wellness“ (wellness.py); Popup und Texte teilt sich die Seite mit der App (wellness.js, detailcard.js)."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

import namen
import hooks
import web
import wellness

router = APIRouter(dependencies=[Depends(web.tourakel_host)])

SCRIPTS = ("vendor/leaflet/leaflet.js", *(f"static-tourakel/{f}.js" for f in (
    "kartenapp", "camps-filter", "detailcard", "shops", "wellness", "wellness-seite")))
STYLES = ("vendor/leaflet/leaflet.css", "static-tourakel/wellness-seite.css")

_BODY = '''<form class="card wk-filter campf" id="wk-filter" role="search">
<label class="wk-q">Name oder Ort<input type="search" id="wk-q" maxlength="80" placeholder="z. B. Therme oder Bad Kissingen" autocomplete="off"></label>
<div class="cfg" id="wk-kinds"><span>Art</span></div>
<div class="cfg" id="wk-only"><span>Nur</span></div>
</form>
<p class="hint" id="wk-n" role="status">lädt …</p>
<div id="wk-map" class="wk-map" role="region" aria-label="Karte der Wellness-Orte"></div>
<section class="card"><h3>Orte im Kartenausschnitt</h3><ul class="wk-list" id="wk-list"></ul><p class="hint" id="wk-more" hidden></p></section>
<p class="hint">Bisher nur Deutschland. Daten: © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap-Mitwirkende</a>
(ODbL)<span id="wk-stand"></span>, bei Campingplätzen teils von deren Websites gelesen. Ohne Gewähr – schaut vor der Fahrt auf die Website.</p>'''


@router.get("/wellness")
def seite():
    page = hooks.one("core.page")(True, "Wellness", "Alle Saunen, Thermen, Spas und Plätze mit Sauna auf einer Karte, auch ohne geplante Route.",
                                  _BODY, SCRIPTS, STYLES, title=f"Wellness-Karte | {namen.TOURAKEL}")
    return HTMLResponse(page, headers={"Cache-Control": "no-cache"})


@router.get("/api/wellness")
def api_wellness():
    d = wellness.alle()
    if d is None:
        raise HTTPException(503, "Die Wellness-Daten sind gerade nicht verfügbar.")
    return JSONResponse(d, headers={"Cache-Control": "private, max-age=3600"})
