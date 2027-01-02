"""Oeffentliche Seiten des Tourakels: Hauptseite, Themenseiten, robots.txt und Sitemap – ohne Anmeldung lesbar.

Texte: app/seiten/<slug>.md (Kopf + Markdown, gleiche Bereinigung wie die FAQ), die Hauptseite in seiten/start.html.
Bilder und Film: static-tourakel/web/. Kein JavaScript, nichts von fremden Adressen.
Angemeldet am Kern ueber hooks.py (tourakel_ext.py); Spec: docs/superpowers/specs/2026-12-25-hauptseite-design.md
"""
import functools
import hashlib
import os
from html import escape

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

import namen
import faq
import web

HERE = os.path.dirname(os.path.abspath(__file__))
SEITEN = os.path.join(HERE, "seiten")
BILDER = os.path.join(HERE, "static-tourakel", "web")
BASE = namen.umgebung("PUBLIC_TOURAKEL", namen.TOURAKEL_URL).rstrip("/")
NAME = namen.TOURAKEL
# Nachweise fuer die Google Search Console (oeffentlich, kein Geheimnis): alte Adresse und tourakel.de (1.6.5). Beide stehen lassen,
# sonst geht der Zugriff auf die Property verloren.
GOOGLE = ("1WEpHZK8cRCL9isRMyJyJUlkWm2CydCKIZCXaoCFZCQ", "CjLGTZn39a0ypCKeDY0tbNVSlaXmr32_XZImRrbcmq0")
CSS = "/static-tourakel/hauptseite.css"
FONT = "/static/vendor/inter/inter-4.1-var-latin.woff2"
SLUGS = ("fahrzeug", "passt-es-durch", "tankplan", "maut-und-laenderregeln", "stellplaetze", "wetter", "steigungen",
         "umweltzonen", "navi")   # Reihenfolge in Menue und Sitemap
FELDER = ("titel", "kurz", "beschreibung", "frage", "antwort")
NO_CACHE = {"Cache-Control": "no-cache"}
LESEN = ["GET", "HEAD"]   # Suchmaschinen und Link-Pruefer fragen oft nur den Kopf ab

router = APIRouter(dependencies=[Depends(web.tourakel_host)])


# ---------------------------------------------------------------- Texte
@functools.lru_cache(maxsize=32)
def _load(slug, _mtime):
    with open(os.path.join(SEITEN, f"{slug}.md"), encoding="utf-8") as f:
        meta, body = faq.front_matter(f.read())
    missing = [k for k in FELDER if not (meta or {}).get(k)]
    if missing:
        raise ValueError(f"seiten/{slug}.md: im Kopf fehlt {', '.join(missing)}")
    html, _ = faq.render(body, slug, NAME)
    return {"slug": slug, "bild": "", "bild_alt": "", **meta, "html": html}


def pages():
    """Slug -> Themenseite, in der Reihenfolge von SLUGS."""
    return {s: _load(s, os.path.getmtime(os.path.join(SEITEN, f"{s}.md"))) for s in SLUGS}


def public_paths():
    """Alles, was dieses Modul ohne Anmeldung zeigt (Erweiterungspunkt app.public.tourakel)."""
    return _PATHS


ALT_NAVI = f"/{namen.ALT_NAVI}"   # Themenseite bis 1.0.x, leitet auf /navi um
LISTEN = ("/features", "/faq")   # Inhalt aus main.py, ohne Anmeldung im Rahmen dieser Seiten (wrap)
_PATHS = frozenset({CSS, FONT, "/robots.txt", "/sitemap.xml", *LISTEN, *(f"{p}.html" for p in LISTEN), *(f"/{s}" for s in SLUGS), ALT_NAVI,
                    *(f"/static-tourakel/web/{f}" for f in os.listdir(BILDER))})


# ---------------------------------------------------------------- Geruest
@functools.lru_cache(maxsize=1)
def _token():
    with open(os.path.join(HERE, "static-tourakel", "hauptseite.css"), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:10]


with open(os.path.join(HERE, "static-tourakel", "icon.svg"), encoding="utf-8") as _f:   # Kopfzeile; im Browser-Tab die einfachere tab.svg
    _LOGO = _f.read().strip().replace("<svg ", '<svg aria-hidden="true" ', 1)
_HEADER = f'''<header class="kopf"><div class="top w"><a class="logo" href="/">{_LOGO}{NAME}</a>
<nav aria-label="Hauptmenü"><a class="n" href="/features">Funktionen</a><a class="n" href="/faq">Häufige Fragen</a>
<a href="/login">Anmelden</a><a class="btn s" href="/registrieren">Registrieren</a></nav></div></header>'''


def shell(request: Request, *, title, description, path, body, cls=""):
    """Ganzes HTML-Dokument mit Kopf und Fuss. body ist fertiges HTML aus diesem Modul bzw. aus seiten/."""
    e = escape
    st = request.app.state
    url = BASE + path
    return f'''<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(url)}">{"".join(f"""
<meta name="google-site-verification" content="{g}">""" for g in GOOGLE) if path == "/" else ""}
<meta property="og:type" content="website">
<meta property="og:site_name" content="{NAME}">
<meta property="og:locale" content="de_DE">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(BASE)}/static-tourakel/web/vorschau.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/static-tourakel/tab.svg?v=1" type="image/svg+xml">
<link rel="stylesheet" href="{CSS}?v={_token()}">
</head>
<body class="{e(cls)}">
<a class="skip" href="#inhalt">Zum Inhalt</a>
{_HEADER}
<main id="inhalt">
{body}
</main>
<footer class="foot"><div class="w"><p><a href="/features">Funktionen</a> <a href="/faq">Häufige Fragen</a>
<a href="/info.html">Über das Projekt</a>
<a href="https://github.com/richy-0815/tourakel" rel="noopener">Quellcode (AGPL)</a> <a href="/nutzungsbedingungen">Nutzungsbedingungen</a>
<a href="/datenschutz">Datenschutz</a> <a href="/impressum">Impressum</a></p>
<p>{NAME} v{e(st.version)} · Stand {e(st.stamp)} · Kartendaten ©
<a href="https://www.openstreetmap.org/copyright" rel="noopener">OpenStreetMap-Mitwirkende</a> (ODbL)</p></div></footer>
</body>
</html>'''


def _themenseite(request, p):
    e = escape
    bild = (f'<img class="shot" src="/static-tourakel/web/{e(p["bild"])}" alt="{e(p["bild_alt"])}">' if p["bild"] else "")
    mehr = "".join(f'<li><a href="/{q["slug"]}">{e(q["kurz"])}</a></li>' for q in pages().values() if q["slug"] != p["slug"])
    return shell(request, title=p["titel"], description=p["beschreibung"], path=f'/{p["slug"]}', body=f'''<div class="w">
<nav class="crumb" aria-label="Pfad"><a href="/">Startseite</a> / {e(p["kurz"])}</nav>
<div class="t-grid"><article><h1>{e(p["frage"])}</h1><p class="lead">{e(p["antwort"])}</p>{bild}
{p["html"]}</article>
<aside><div class="box"><h2>Eure Tour prüfen</h2><p>Fahrzeug eintragen, Route planen oder hochladen.</p>
<a class="btn inv" href="/registrieren">Kostenlos registrieren</a><p class="hint">Jeder Zugang wird von Hand freigeschaltet.</p></div>
<nav class="mehr" aria-labelledby="mehr"><h2 id="mehr">Weitere Themen</h2><ul>{mehr}</ul></nav></aside></div></div>''')


def _route(slug):
    @router.api_route(f"/{slug}", methods=LESEN, name=f"seite-{slug}")
    def page(request: Request):
        return HTMLResponse(_themenseite(request, pages()[slug]), headers=NO_CACHE)


for _s in SLUGS:
    _route(_s)


@router.api_route(ALT_NAVI, methods=LESEN)
def alte_navi_seite():
    return RedirectResponse("/navi", status_code=namen.UMZUG_STATUS)


# ---------------------------------------------------------------- Hauptseite und Listen (aufgerufen aus main.py)
@functools.lru_cache(maxsize=1)
def _start():
    with open(os.path.join(SEITEN, "start.html"), encoding="utf-8") as f, open(os.path.join(SEITEN, "tor.svg"), encoding="utf-8") as g:
        return f.read().replace("{{tor}}", g.read())


def landing(request: Request):
    """Hauptseite fuer Besucher ohne Anmeldung (Erweiterungspunkt app.landing.tourakel)."""
    return shell(request, title=f"{namen.TOURAKEL} – Wohnmobil-Route prüfen, bevor es eng wird", path="/", body=_start(), cls="start",
                 description=f"Passt euer Womo oder Gespann überall durch? {namen.TOURAKEL} prüft eure Tour vor der Fahrt: Durchfahrtshöhen, "
                             "Steigungen, Tankplan, Maut und Stellplätze.")


def wrap(request: Request, title, description, path, intro, body):
    """Funktionen, FAQ, Projekt, Impressum, Datenschutz im oeffentlichen Rahmen (app.public_page.tourakel); intro/body: fertiges HTML."""
    return shell(request, title=f"{title} – {NAME}", description=description, path=path,
                 body=f'<div class="w liste"><h1>{escape(title)}</h1>'
                      f'{f"""<p class="lead">{intro}</p>""" if intro else ""}{body}</div>')


# ---------------------------------------------------------------- Suchmaschinen
@router.api_route("/robots.txt", methods=LESEN)
def robots():
    return Response(f"User-agent: *\nDisallow: /api/\n\nSitemap: {BASE}/sitemap.xml\n", media_type="text/plain")


@router.api_route("/sitemap.xml", methods=LESEN)
def sitemap():
    """Nur Seiten, die ohne Anmeldung aufgehen – Tourenkatalog und Wellness-Karte gehoeren nicht hinein."""
    rows = "".join(f"<url><loc>{escape(BASE + p)}</loc></url>\n" for p in ("/", *(f"/{s}" for s in SLUGS), *LISTEN, "/info.html"))
    return Response(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n',
                    media_type="application/xml")
