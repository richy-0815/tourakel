"""Seite und Endpunkte der Ausfluege (nur Tourakel, 1.4.0): /ausflug plant Rad- und Wandertouren, auch ohne Womo-Reise.

Nur mit Anmeldung, deshalb weder in hauptseite.public_paths noch in der Sitemap. Rechnen und Ablage: ausflug.py."""

import asyncio
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

import abbruch
import api_v1
import ausflug
import events
import hooks
import namen
import trips
import usage
import web
from web import access, who

router = APIRouter(dependencies=[Depends(web.tourakel_host)])

SCRIPTS = ("vendor/leaflet/leaflet.js", *(f"static-tourakel/{f}.js" for f in (
    "kartenapp", "camps-filter", "detailcard", "ausfluglink", "ausflug")))
STYLES = ("vendor/leaflet/leaflet.css", "static-tourakel/ausflug.css")

_BODY = '''<div class="au-grid">
<div class="au-links">
<section class="card">
<div class="au-chips" role="group" aria-label="Wie seid ihr unterwegs?">
<button type="button" class="chipf" data-art="rad" aria-pressed="true">🚲 Tourenrad</button>
<button type="button" class="chipf" data-art="mtb" aria-pressed="false">🚵 Mountainbike</button>
<button type="button" class="chipf" data-art="fuss" aria-pressed="false">🥾 Zu Fuß</button>
</div>
<label class="au-f" id="au-stufe-f" hidden>Schwierigkeit
<select id="au-stufe"><option value="1">leicht (T1, gute Wege)</option>
<option value="2">mittel (T2, Bergwege)</option>
<option value="3">anspruchsvoll (T3, Trittsicherheit nötig)</option></select></label>
<form id="au-suche" role="search"><label class="au-f">Ort suchen oder auf der Karte antippen
<span class="au-row"><input type="search" id="au-q" maxlength="120" placeholder="z. B. Campingplatz Waren" autocomplete="off">
<button type="submit" class="ghost">Suchen</button></span></label></form>
<ul class="au-treffer" id="au-treffer" hidden></ul>
<ol class="au-punkte" id="au-punkte"></ol>
<label class="au-chk"><input type="checkbox" id="au-runde"> zurück zum Start</label>
<p class="hint">Für eine Rundtour setzt ihr ein oder zwei Punkte dazwischen, sonst geht es oft auf demselben Weg zurück.</p>
</section>
<section class="card" id="au-erg" hidden aria-live="polite">
<p class="au-sum" id="au-sum"></p>
<div id="au-profil"></div>
<p class="hint" id="au-wege"></p>
<ul class="au-hinweise" id="au-hinweise"></ul>
</section>
<p class="error" id="au-err" role="alert" hidden></p>
<section class="card">
<label class="au-f">Name<input type="text" id="au-name" maxlength="80" placeholder="z. B. Müritz-Runde"></label>
<label class="au-f">Gehört zur Womo-Reise<select id="au-tour"><option value="">keine, eigener Ausflug</option></select></label>
<p class="au-row"><button type="button" class="au-btn" id="au-save" disabled>💾 Speichern</button>
<button type="button" class="ghost" id="au-gpx" disabled>GPX</button>
<button type="button" class="ghost" id="au-neu">Neuer Ausflug</button></p>
<p class="hint" id="au-state" role="status"></p>
</section>
</div>
<div class="au-rechts">
<div class="au-orte" role="group" aria-label="Orte auf der Karte zeigen">
<button type="button" class="chipf" data-orte="sehen" aria-pressed="true">⭐ Sehenswertes</button>
<button type="button" class="chipf" data-orte="essen" aria-pressed="false">🍽 Einkehr</button>
<button type="button" class="chipf" data-orte="wasser" aria-pressed="false">🚰 Trinkwasser</button>
<button type="button" class="chipf" data-orte="platz" aria-pressed="false">🏕 Plätze</button>
<span class="hint" id="au-orte-info" role="status"></span></div>
<div id="au-map" class="au-map" role="region" aria-label="Karte des Ausflugs"></div></div>
</div>
<section class="card"><h3>Meine Ausflüge</h3><ul class="au-liste" id="au-liste"></ul></section>
<p class="hint">Dauer geschätzt und ohne Pausen, Höhenmeter ungefähr. Die Wegedaten stammen aus OpenStreetMap und können Lücken haben.
Schilder, Sperrungen und Wetter vor Ort gehen vor.
Höhen: Copernicus DEM GLO-90 © DLR e.V./Airbus, bereitgestellt unter COPERNICUS durch EU und ESA.</p>'''


@router.get("/ausflug")
def seite():
    page = hooks.one("core.page")(True, "Ausflug", "Rad- und Wandertouren planen, vom Stellplatz aus oder ganz ohne Womo-Reise.",
                                  _BODY, SCRIPTS, STYLES, title=f"Ausflug mit Rad oder zu Fuß | {namen.TOURAKEL}")
    return HTMLResponse(page, headers={"Cache-Control": "no-cache"})


async def _lesen(request):
    body = await api_v1.lesen(request)
    if not isinstance(body, dict):
        raise HTTPException(400, "Ungültige Anfrage.")
    return body


def _out(user, a):
    t = trips.get(user, a.get("tour")) if a.get("tour") else None   # geloeschte Reise: Ausflug bleibt, Verknuepfung faellt weg
    return {**a, "tour": t["id"] if t else None, "tour_name": t["name"] if t else None}


@router.post("/api/ausflug/plan")
async def api_plan(request: Request):
    body, t0 = await _lesen(request), time.monotonic()
    try:
        res = await abbruch.ausfuehren(request, ausflug.plan, body)
    except ausflug.AusflugError as e:
        raise HTTPException(422, str(e)) from None
    access.info("%s plant Ausflug (%s, %d Punkte) -> %s km", who(request), body["art"], len(body["punkte"]), res["km"])
    events.log("planung", request.state.user, "tourakel", km=res["km"], mode=body["art"])
    usage.add(request.state.user, "tourakel", plans=1, plan_sec=round(time.monotonic() - t0, 1))
    res["gpx"] = ausflug.gpx(str(body.get("name") or "")[:ausflug.MAX_NAME], res["linie"])
    return res


@router.get("/api/ausflug/orte")
def api_orte(box: str = "", gruppen: str = ""):
    """Orte im Kartenausschnitt zum Antippen (aus den lokalen Kartendaten)."""
    try:
        return ausflug.orte(box, gruppen)
    except ausflug.AusflugError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/api/ausfluege")
def api_list(request: Request, tour: str | None = None):
    user = request.state.user
    return [_out(user, a) for a in ausflug.list_(user, tour)]


@router.get("/api/ausfluege/{aid}")
def api_get(aid: str, request: Request):
    a = ausflug.get(request.state.user, aid)
    if not a:
        raise HTTPException(404, "Diesen Ausflug gibt es nicht.")
    return _out(request.state.user, a)


@router.post("/api/ausfluege")
async def api_save(request: Request):
    user, body = request.state.user, await _lesen(request)
    try:
        a = await asyncio.to_thread(ausflug.save, user, body)
    except ausflug.AusflugError as e:
        raise HTTPException(422, str(e)) from None
    access.info("%s speichert Ausflug %s", who(request), a["id"])
    return _out(user, a)


@router.delete("/api/ausfluege/{aid}")
def api_delete(aid: str, request: Request):
    if not ausflug.delete(request.state.user, aid):
        raise HTTPException(404, "Diesen Ausflug gibt es nicht.")
    access.info("%s loescht Ausflug %s", who(request), aid)
    return Response(status_code=204)
