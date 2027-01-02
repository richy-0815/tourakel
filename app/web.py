"""Anfrage-Helfer des Kerns (seit 0.46.5, Trennung Ride/Tourakel Schritt 3c): von main und den App-Routern benutzt,
damit die App-Router main nicht importieren muessen."""

import logging
import os
import threading
import time
from urllib.parse import quote

from fastapi import HTTPException, Request

import auth
import namen
import twofa

access = logging.getLogger("zugriff")


APPS = ("ride", "tourakel")


def single_app():
    """Phase 2 (seit 0.47.0): RA_APP=ride|tourakel -> dieser Container bedient nur diese App. Leer: beide (Host-Verteiler)."""
    a = namen.neu(os.environ.get("RA_APP", "").strip())
    return a if a in APPS else None


def served_apps():
    return (single_app(),) if single_app() else APPS


def app_of_host(host) -> str:
    """Welche App bedient diesen Host? Tourakel-Hosts beginnen mit einem Namen aus namen.TOURAKEL_HOSTS, alles andere: Ride."""
    return "tourakel" if (host or "").lower().startswith(namen.TOURAKEL_HOSTS) else "ride"


def _host(scope) -> str:
    hdr = dict(scope.get("headers") or [])
    return (hdr.get(b"x-forwarded-host") or hdr.get(b"host") or b"").decode("latin-1")


def umzug_ziel(method: str, host: str, path: str, query: str, has_auth: bool) -> str | None:
    """Neue Adresse einer Seite, die noch unter einer frueheren Tourakel-Adresse aufgerufen wird, sonst None (1.1.0). path/query unveraendert
    (kodiert). Nie umgeleitet wird, was Programme holen: sie verlieren beim Wechsel des Hosts ihre Anmeldung."""
    if method not in ("GET", "HEAD") or has_auth or host.lower().split(":")[0] not in namen.ALT_HOSTS:
        return None
    if path.startswith(("/api/", "/app/", "/static", "/vendor")):
        return None
    return namen.TOURAKEL_URL + path + (f"?{query}" if query else "")


def umzug(request: Request) -> str | None:
    """umzug_ziel fuer eine Anfrage."""
    sc = request.scope
    raw = (sc.get("raw_path") or quote(sc["path"]).encode()).decode("latin-1").split("?")[0]
    return umzug_ziel(request.method, _host(sc), raw, sc.get("query_string", b"").decode("latin-1"), "authorization" in request.headers)


def app_of_scope(scope) -> str:
    """App einer Anfrage: von der App selbst gesetzt (ProfileScope), sonst aus dem Host-Kopf."""
    if scope.get("ra_app") in APPS:
        return scope["ra_app"]
    return app_of_host(_host(scope))


def is_tourakel(request: Request) -> bool:
    """Seit 0.46.8 entscheidet nur noch der Host (bzw. der Host-Verteiler), nicht mehr "?app=tourakel" (Review 13.11.2026)."""
    return app_of_scope(request.scope) == "tourakel"


class ProfileScope:
    """Aeusserste Schicht jeder App (seit 0.46.8): die App sagt selbst, wer sie ist – unabhaengig vom Host-Kopf."""

    def __init__(self, app, profile):
        self.app, self.profile = app, profile

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope["ra_app"] = self.profile
        await self.app(scope, receive, send)


class HostDispatch:
    """Uebergang Phase 1 -> 2 (Spec): ein Prozess, je App eine eigene FastAPI-App; der Host waehlt die App.
    In Phase 2 startet jeder Container nur noch seine App."""

    def __init__(self, apps, default="ride"):
        self.apps, self.default = apps, default

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            await self.apps.get(app_of_host(_host(scope)), self.apps[self.default])(scope, receive, send)
        else:   # lifespan: die Apps haben keine eigenen Start-/Stopp-Handler (Threads starten beim Import von main)
            await self.apps[self.default](scope, receive, send)


def tourakel_host(request: Request):
    """Gibt es nur in Tourakel (Trennung Phase 1, 0.46.2): auf dem Ride-Host schlicht nicht vorhanden."""
    if not is_tourakel(request):
        raise HTTPException(404, "Nicht gefunden.")


def client_ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (request.client.host if request.client else "?")


def who(request: Request) -> str:
    """'user@ip': Benutzer aus der Anmeldung (Cookie oder Basic-Auth), IP aus X-Forwarded-For."""
    return f"{getattr(request.state, 'user', None) or '-'}@{client_ip(request)}"


def scope(me):
    """Admin-Bereich des Logins: "all" (Oberadmin), Gruppenliste oder None."""
    return auth.admin_scope(auth.users().get(me or "", {}))


def admin_user(request: Request, change=False):
    """Nur Admins per Anmelde-Cookie (sonst 404 – keine Auskunft), nur mit bestandener 2FA (sonst 403),
    aendernde Aufrufe zusaetzlich mit CSRF."""
    if not auth.is_admin(request.state.user) or request.state.via != "cookie":
        raise HTTPException(404, "Nicht gefunden.")
    if not twofa.mfa_ok(request, request.state.user):
        raise HTTPException(403, "Admin-Bereich nur mit zweitem Faktor – bitte /admin neu öffnen.")
    if change and not auth.csrf_ok(request):
        raise HTTPException(403, "Bitte die Seite neu laden und erneut versuchen.")
    return request.state.user


def may_moderate(request: Request, me):
    """Fremde Bewertungen loeschen / fremde Analysen abbrechen (Ticket #16): nur der Oberadmin, per Anmelde-Cookie
    mit bestandener 2FA – nicht Gruppen-Admins (auch nicht fuer Logins ausserhalb ihrer Gruppen), nicht per Basic-Auth."""
    return bool(me and auth.is_admin(me) and request.state.via == "cookie" and twofa.mfa_ok(request, me)
                and scope(me) == "all")


GEO_PER_MIN = 20   # Ortssuchen je Login und Minute (Nominatim erlaubt ohnehin nur 1/s fuer alle zusammen)
_geo_hits: dict = {}
_geo_hits_lock = threading.Lock()


def geo_throttled(user):
    now = time.time()
    with _geo_hits_lock:
        hits = [x for x in _geo_hits.get(user, []) if now - x < 60]
        if len(hits) >= GEO_PER_MIN:
            _geo_hits[user] = hits
            return True
        _geo_hits[user] = hits + [now]
        if len(_geo_hits) > 500:
            for k in [k for k, v in _geo_hits.items() if not v or now - v[-1] >= 60]:
                del _geo_hits[k]
        return False
