"""Schnittstelle fuer eigene Programme (seit 1.0.0, nur Tourakel): /api/v1/…

Duenne HTTP-Schicht mit festen Feldnamen, unabhaengig von den Endpunkten der Webseite. Angemeldet wird hier nur per
Schluessel (apikeys.py, geprueft in main.headers) – weder Cookie noch Basic-Auth gelten."""

import asyncio
import datetime as dt
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

import namen
import hooks
import planner
import prefs
import tourauftrag
import tourjson
import trips
import web

MAX_BYTES = 64 * 1024   # 25 Ziele brauchen keine 10 KB
router = APIRouter(prefix="/api/v1", dependencies=[Depends(web.tourakel_host)])
seiten = APIRouter(dependencies=[Depends(web.tourakel_host)])


@router.get("/fahrzeuge")
def fahrzeuge(request: Request):
    """Eigene Fahrzeugprofile; ohne Profil leer (dann plant die Schnittstelle mit Standardmassen)."""
    pr = prefs.get(request.state.user).get("profiles") or {}
    return {"aktiv": pr.get("active"),
            "fahrzeuge": [{"name": n, "hoehe": p.get("height"), "breite": p.get("width"), "laenge": p.get("length"),
                           "gewicht": p.get("weight"), "anhaenger": bool(p.get("trailer"))}
                          for n, p in (pr.get("profiles") or {}).items()]}


@router.get("/orte")
async def orte(request: Request, q: str = ""):
    """Ort oder Adresse suchen – dieselbe Suche und Bremse wie im Planer."""
    if web.geo_throttled(request.state.user):
        raise HTTPException(429, "Sehr viele Suchen in kurzer Zeit – bitte einen Moment warten.", headers={"Retry-After": "60"})
    try:
        res = await asyncio.to_thread(planner.geocode, q)
    except planner.GeoBusy as e:
        raise HTTPException(429, str(e), headers={"Retry-After": "5"}) from None
    except planner.PlanError:
        raise HTTPException(424, "Die Ortssuche ist gerade nicht erreichbar – bitte später nochmal.") from None
    return [{"name": h["name"], "lat": h["lat"], "lon": h["lon"], "im_gebiet": h["in_area"]} for h in res]


async def lesen(request):
    """Auftrag aus der Anfrage – auch fuer „JSON öffnen“ im Planer (tourakel_routes)."""
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Der Auftrag ist zu groß (höchstens 64 KB).")
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Der Auftrag ist kein gültiges JSON.") from None
    try:
        json.dumps(body, ensure_ascii=False).encode()
    except UnicodeEncodeError:   # halbe Zeichen wie \ud800 lassen sich weder speichern noch ausgeben
        raise HTTPException(422, "Der Auftrag enthält ungültige Zeichen.") from None
    return body


@router.post("/touren", status_code=202)
async def tour_planen(request: Request):
    """Planung in Auftrag geben (tourauftrag.py); das Ergebnis holt das Programm unter „link“ ab."""
    body = await lesen(request)
    try:
        aid = tourauftrag.neu(request.state.user, body)
    except tourauftrag.AuftragError as e:
        raise HTTPException(422, str(e)) from None
    except tourauftrag.Voll as e:
        return JSONResponse({"detail": str(e)}, status_code=429, headers={"Retry-After": str(e.retry)})
    web.access.info("%s Schnittstelle: Auftrag %s mit %d Zielen", web.who(request), aid, len(body["ziele"]))
    return {"auftrag": aid, "stand": "wartet", "link": f"/api/v1/auftraege/{aid}"}


@router.get("/auftraege/{aid}")
def auftrag(aid: str, request: Request):
    j = tourauftrag.stand(request.state.user, aid)
    if not j:
        raise HTTPException(404, "Diesen Auftrag gibt es nicht (mehr). Ergebnisse halten eine Stunde.")
    return j


@router.get("/touren")
def touren(request: Request):
    """Eigene gespeicherte Touren."""
    return [{"id": t["id"], "name": t["name"], "geaendert": t["updated"],
             "etappen": sum(1 for s in t["stops"][1:-1] if s.get("stop")) + 1, "link": f"/?tour={t['id']}"}
            for t in trips.list_(request.state.user)]


@router.get("/touren/{tid}")
def tour(tid: str, request: Request):
    """Gespeicherte Tour im Format des Auftrags (tourjson.py) – aendern, neu planen oder im Planer oeffnen."""
    t = trips.get(request.state.user, tid)
    if not t:
        raise HTTPException(404, "Diese Tour gibt es nicht.")
    try:
        return tourjson.aus_tour(request.state.user, t)
    except tourauftrag.AuftragError as e:
        raise HTTPException(422, str(e)) from None


# ---------------------------------------------------------------- Anleitung (mit normaler Anmeldung)
BEISPIEL = """{
  "name": "Sommer in der Provence",
  "start": "@@START@@",
  "ende": "@@ENDE@@",
  "ziele": [
    {"ort": "Freiburg im Breisgau"},
    {"ort": "Annecy", "naechte": 2},
    {"lat": 43.846, "lon": 6.512, "name": "Castellane"}
  ],
  "tageslimit": {"stunden": 6, "km": 500},
  "nachtplatz": {"sterne_min": 4},
  "meiden": {"maut": false, "faehren": false, "autobahn": false},
  "speichern": false
}"""

PROMPT = """Du hilfst mir, aus meiner Reisebeschreibung einen Auftrag für den Routenplaner Tourakel (Wohnmobil und Gespann) zu machen.

Frag mich zuerst nur nach dem, was davon in meiner Beschreibung fehlt, alles in einer Nachricht:
- Wo geht es los, wo endet die Reise?
- Wann geht es los? Wenn ihr es schon wisst: Wann müsst ihr spätestens am letzten Ziel sein?
- An welchen Zielen übernachten wir und wie viele Nächte?
- Wie lange wollen wir am Tag höchstens fahren (Stunden oder Kilometer)?
- Sollen wir Maut, Fähren oder Autobahnen meiden?
Mehr fragst du nicht, auch nicht nach genauen Adressen.
Unklare Orte übernimmst du so, wie ich sie nenne: Tourakel meldet sich, wenn er einen Ort nicht eindeutig findet.

Fehlt nichts oder habe ich geantwortet, gib einen einzigen JSON-Block aus, ohne Kommentare darin. Aufbau:
{
  "name": "Sommer in der Provence",
  "start": "@@START@@",
  "ende": "@@ENDE@@",
  "ziele": [
    {"ort": "Freiburg im Breisgau"},
    {"ort": "Camping Les Grangettes, Noville, Schweiz", "naechte": 2},
    {"ort": "Castellane, Frankreich"}
  ],
  "tageslimit": {"stunden": 6, "km": 500},
  "nachtplatz": {"sterne_min": 4},
  "meiden": {"maut": false, "faehren": false, "autobahn": false},
  "speichern": false
}

Regeln:
- Nur diese Felder und die in den Regeln genannten, keine anderen.
- name: kurzer Name der Reise, höchstens 80 Zeichen.
- ziele: 2 bis 25, in Fahrtreihenfolge. Das erste ist der Start, das letzte das Ende.
- ort: entweder "Name, Ort, Land" oder "Straße Nummer, Postleitzahl Ort, Land", höchstens 120 Zeichen. Nie Name und Straße zusammen, das findet die
  Suche nicht. Nenne ich beides, nimm den Namen und lass die Straße weg. Erfinde keine Adressen.
- Koordinaten nur, wenn ich sie dir gebe. Dann "lat" und "lon" statt "ort", dazu gern "name".
- start: Tag der Abfahrt als JJJJ-MM-TT, nicht in der Vergangenheit. Heute ist der @@HEUTE@@. Nenne ich kein Jahr, nimm das nächste passende.
  Weiß ich den Tag noch nicht, lass start weg.
- ende: Tag, an dem wir spätestens am letzten Ziel sein wollen, als JJJJ-MM-TT. Nur zusammen mit start und nie davor. Nenne ich keinen, lass ende weg.
  Verteil freie Tage nicht selbst: Tourakel sagt mir, wie viele übrig sind.
- naechte: 1 bis 30, bei jedem Zwischenziel mit Übernachtung. Nicht beim Start und nicht beim letzten Ziel.
- ankunft: nur, wenn ich an einem Zwischenziel mit naechte an einem festen Tag ankommen muss, zum Beispiel wegen einer Buchung. Tag als JJJJ-MM-TT,
  nicht vor start. naechte sind dann die Nächte bis zur Weiterfahrt: 30.05. bis 04.06. sind 5.
- aufenthalt: Pause in Minuten, 1 bis 1440, nur an Zwischenzielen ohne Übernachtung und nur, wenn ich eine nenne.
- autobahn an einem Ziel: false plant nur den Weg bis dorthin ohne Autobahn, true mit. Nur, wenn ich das für einen Abschnitt möchte.
- meiden: Soll es nicht durch ein Land gehen, ergänze "laender" mit Kürzeln, zum Beispiel ["CH"].
- tageslimit: stunden 2 bis 12, km 100 bis 1200. Eins von beiden reicht. Ohne Wunsch weglassen.
- nachtplatz: wenn ich Sterne nenne (1 bis 5), auch bei einem Wunsch ohne festen Ort. Geht nur zusammen mit tageslimit. Ohne Sterne weglassen.
- Wünsche ohne festen Ort („unterwegs ein schöner Platz“) sind kein Ziel. Lass sie weg und nenn sie mir kurz unter dem JSON.
- Gebe ich dir ein fertiges JSON, änderst du nur, was ich nenne. Alles andere bleibt Zeichen für Zeichen stehen, auch "fahrzeug", "lat" und "lon".
- speichern bleibt false, außer ich will die Tour gleich speichern.

Meine Reise:
"""   # fuer den Chatbot der Nutzer; tests/test_api_v1.py prueft Beispiel und Grenzen gegen tourauftrag

VIDEO_STAND = 6   # bei einem neuen Film hochzaehlen, sonst zeigt der Browser den alten

_ANLEITUNG = """<section class="card"><h3>So geht es los</h3>
<ol>
<li>Unter <a href="/konto">Mein Konto</a> → 🔌 Schnittstelle/API einen Schlüssel anlegen.</li>
<li>Den Schlüssel bei jedem Aufruf mitschicken: <code>Authorization: Bearer tourakel_…</code></li>
<li>Ziele als Auftrag schicken, kurz warten, Ergebnis abholen.</li>
</ol>
<p>Haltet euren Schlüssel geheim und löscht ihn, wenn ihr ihn nicht mehr braucht. Er gilt nur für diese Schnittstelle, nicht für euer Konto.</p></section>

<section class="card" id="video"><h3>In 3 Minuten erklärt</h3>
<p>Vom Schlüssel bis zur fertigen Tour auf der Karte, Schritt für Schritt.
Alles Wichtige steht im Bild, es geht also auch ohne Ton.</p>
<video class="ks-video" controls playsinline preload="none" width="1280" height="720" poster="/static-tourakel/schnittstelle.jpg?v=@@STAND@@"
src="/static-tourakel/schnittstelle.mp4?v=@@STAND@@" aria-label="Video: Tour über die Schnittstelle planen, mit Musik und ohne Sprecher"></video></section>

<section class="card" id="prompt"><h3>Auftrag von einem Chatbot schreiben lassen</h3>
<p>Ihr habt eure Reise nur als Notiz? Ein Chatbot eurer Wahl macht daraus einen fertigen Auftrag:</p>
<ol>
<li>Prompt kopieren, in den Chatbot einfügen und darunter eure Reise beschreiben.</li>
<li>Das JSON aus der Antwort als <code>tour.json</code> speichern und wie unten beschrieben abschicken. Es wird erst einmal nur gerechnet.</li>
<li>Passt die Tour? Dann <code>"speichern": true</code> setzen und noch einmal abschicken. Sie liegt danach unter „Meine Touren“.</li>
</ol>
<p><button type="button" class="primary small" id="ks-prompt-copy">Prompt kopieren</button> <span id="ks-prompt-msg" role="status"></span></p>
<details><summary>Prompt ansehen</summary><pre class="ks-code ks-prompt" id="ks-prompt">@@PROMPT@@</pre></details>
<p>Was ihr dort eingebt, geht an den Anbieter des Chatbots, nicht an uns. Gebt nie euren Schlüssel ein und als Start lieber den Ort statt eurer Adresse.
Chatbots machen Fehler: Seht euch die Ziele an, bevor ihr losfahrt.</p></section>

<section class="card"><h3>Tourakel befragen</h3>
<p>Schreibt den Auftrag in die Datei <code>tour.json</code>:</p>
<pre class="ks-code"><code>@@BEISPIEL@@</code></pre>
<p>Legt euren Schlüssel im Terminal in <code>TOURAKEL_KEY</code> ab: Befehl eingeben, Schlüssel einfügen, Enter drücken.
Man sieht dabei nichts, das ist richtig so.</p>
<pre class="ks-code"><code>read -rs TOURAKEL_KEY &amp;&amp; export TOURAKEL_KEY</code></pre>
<p>Dann den Auftrag abschicken:</p>
<pre class="ks-code"><code>curl -H "Authorization: Bearer $TOURAKEL_KEY" -H "Content-Type: application/json" \\
  --data @tour.json @@BASIS@@/api/v1/touren</code></pre>
<p>Die Antwort nennt die Nummer des Auftrags. Fragt damit alle paar Sekunden nach, bis er fertig ist:</p>
<pre class="ks-code"><code>curl -H "Authorization: Bearer $TOURAKEL_KEY" @@BASIS@@/api/v1/auftraege/NUMMER</code></pre>
<ul>
<li><b>ziele</b>: 2 bis 25, je Ziel entweder <code>ort</code> oder <code>lat</code> und <code>lon</code>.
Schreibt den Ort als „Name, Ort, Land“ oder als „Straße Nummer, Postleitzahl Ort, Land“. Beides zusammen findet die Suche oft nicht.
Mit <code>"naechte": 2</code> endet dort die Etappe, und ihr bleibt zwei Nächte (1 bis 30). <code>"nacht": true</code> heißt eine Nacht.</li>
<li><b>ankunft</b> je Ziel: fester Termin als JJJJ-MM-TT, zum Beispiel ein gebuchter Platz. Nur an Zwischenzielen mit <code>naechte</code>.
Mit <code>start</code> steht bei der Etappe dann <code>frei_davor</code> (so viele Tage sind bis dahin frei) oder <code>zu_spaet</code>.</li>
<li><b>start</b>: Tag der Abfahrt als JJJJ-MM-TT. Damit bekommt jede Etappe ihr Datum. Gerechnet wird ein Fahrtag je Etappe.</li>
<li><b>ende</b>: Tag, an dem ihr spätestens am letzten Ziel sein wollt. Geht nur mit <code>start</code>. Zurück kommt <code>freie_tage</code>:
so viele Tage könnt ihr noch verplanen. Ist die Zahl negativ, fehlen Tage.</li>
<li><b>aufenthalt</b> je Ziel: Pause in Minuten (1 bis 1440), nur an Zwischenzielen ohne Nacht.</li>
<li><b>autobahn</b> je Ziel: <code>false</code> plant den Weg bis dorthin ohne Autobahn, <code>true</code> mit. Fehlt es, gilt <code>meiden</code>.</li>
<li><b>meiden</b>: Maut, Fähren und Autobahn mit <code>true</code>, dazu ganze Länder als Kürzel: <code>"laender": ["CH"]</code>.</li>
<li><b>fahrzeug</b>: Name eures Profils. Fehlt er, nehmen wir das aktive.</li>
<li><b>tageslimit</b>: 2 bis 12 Stunden, 100 bis 1200 km. Für längere Etappen schlagen wir Nachtplätze vor, eingebaut werden sie nicht.
Dabei soll kein Fahrtag unter 300 km übrig bleiben, wenn Strecke und Tageslimit das hergeben.</li>
<li><b>nachtplatz</b>: nur Plätze ab so vielen Sternen. Die Sterne stammen aus OpenStreetMap und fehlen bei vielen Plätzen.</li>
<li><b>speichern</b>: legt eine neue Tour unter „Meine Touren“ an. Vorhandene Touren ändern wir nie.</li>
</ul>
<p>Beim Öffnen plant der Routenplaner die Tour mit dem Fahrzeugprofil, das dort gerade aktiv ist. Engstellen und Steigungen prüft ihr dort.</p></section>

<section class="card" id="json"><h3>Fertige Tour als JSON holen und ändern</h3>
<p>Eine gespeicherte Tour bekommt ihr im selben Format zurück, in dem ihr einen Auftrag schickt. Die ID steht in der Liste eurer Touren:</p>
<pre class="ks-code"><code>curl -H "Authorization: Bearer $TOURAKEL_KEY" @@BASIS@@/api/v1/touren/ID &gt; tour.json</code></pre>
<p>Ohne Schlüssel geht es auch: im Routenplaner unter <b>⋯</b> → <b>Als JSON sichern</b>. Ändert die Datei selbst oder lasst einen Chatbot ran, der den
Prompt von oben kennt. Danach schickt ihr sie wieder ab oder öffnet sie im Planer mit <b>⋯</b> → <b>JSON öffnen</b>.</p>
<p>In der Datei stehen Namen und Koordinaten eurer Ziele, also vielleicht auch euer Zuhause. Seht nach, bevor ihr sie weitergebt.
Notiz, Fahrzeugmaße, Reisebudget, gemiedene Umweltzonen und „Route bevorzugen“ stehen nicht drin.</p></section>

<section class="card"><h3>Was Tourakel antwortet</h3>
<p>Wie weit der Auftrag ist, steht unter <code>stand</code>:</p>
<ul>
<li><code>wartet</code>, <code>rechnet</code>: bitte später noch einmal fragen.</li>
<li><code>fertig</code>: Kilometer, Fahrzeit, Etappen (mit <code>start</code> auch <code>datum</code> und <code>weiter</code>),
mit <code>ende</code> die freien Tage,
Maut und Fähre, Hinweise, Nachtplätze und mit „speichern“ der Link zur Tour.</li>
<li><code>rueckfrage</code>: Ein Ort ist unklar. Unter <code>unklar</code> stehen die Treffer, <code>im_gebiet</code> sagt, ob wir dort planen können.
Geplant und gespeichert ist noch nichts.
Schickt den Auftrag noch einmal, für diesen Ort mit <code>lat</code> und <code>lon</code>.</li>
<li><code>fehler</code>: Der Grund steht unter <code>fehler</code>.</li>
</ul></section>

<section class="card"><h3>Alle Aufrufe</h3>
<ul>
<li><code>POST /api/v1/touren</code>: Tour planen</li>
<li><code>GET /api/v1/auftraege/NUMMER</code>: Stand und Ergebnis, eine Stunde lang</li>
<li><code>GET /api/v1/touren</code>: eure gespeicherten Touren</li>
<li><code>GET /api/v1/touren/ID</code>: eine gespeicherte Tour als JSON</li>
<li><code>GET /api/v1/orte?q=Annecy</code>: Ort oder Adresse suchen</li>
<li><code>GET /api/v1/fahrzeuge</code>: eure Fahrzeugprofile</li>
</ul></section>

<section class="card"><h3>Grenzen und Fehler</h3>
<p>Je Konto @@STUNDE@@ Aufträge in der Stunde und @@TAG@@ am Tag, höchstens @@OFFEN@@ gleichzeitig. Dazu @@SUCHEN@@ Ortssuchen in der Minute.</p>
<ul>
<li><code>400</code>, <code>413</code>, <code>422</code>: Am Auftrag stimmt etwas nicht. Was, steht unter <code>detail</code>.</li>
<li><code>401</code>: Der Schlüssel fehlt oder gilt nicht mehr.</li>
<li><code>404</code>: Diesen Auftrag oder diese Tour gibt es nicht (mehr).</li>
<li><code>424</code>: Die Ortssuche ist gerade nicht erreichbar.</li>
<li><code>429</code>: Zu viele Aufrufe. <code>Retry-After</code> sagt, wie viele Sekunden ihr warten sollt.</li>
</ul></section>"""


def _mit_datum(text):
    """Beispiele mit einem Startdatum, das nie in der Vergangenheit liegt; der Chatbot kennt das heutige Datum oft nicht."""
    heute = dt.date.today()
    return text.replace("@@START@@", (heute + dt.timedelta(days=120)).isoformat()).replace(
        "@@ENDE@@", (heute + dt.timedelta(days=130)).isoformat()).replace("@@HEUTE@@", heute.isoformat())


@seiten.get("/schnittstelle")
def anleitung(request: Request):
    from html import escape
    host = web._host(request.scope)
    if not re.fullmatch(r"[A-Za-z0-9.:-]{1,200}", host):
        host = "…"
    schema = "http" if host.split(":")[0].endswith("localhost") else "https"   # QA und Entwicklung laufen ohne TLS
    body = _ANLEITUNG
    for k, v in (("BEISPIEL", escape(_mit_datum(BEISPIEL))), ("PROMPT", escape(_mit_datum(PROMPT))), ("BASIS", f"{schema}://{host}"),
                 ("STUNDE", tourauftrag.JE_STUNDE), ("TAG", tourauftrag.JE_TAG),
                 ("OFFEN", tourauftrag.OFFEN_JE_KONTO), ("SUCHEN", web.GEO_PER_MIN), ("STAND", VIDEO_STAND)):
        body = body.replace(f"@@{k}@@", str(v))
    page = hooks.one("core.page")(True, "Schnittstelle/API",
                                  "Schickt Tourakel eure Ziele, und ihr wisst vorher, was kommt: Etappen, Fahrzeiten, Maut und Nachtplätze.", body,
                                  ("static-tourakel/schnittstelle.js",), title=f"Schnittstelle/API | {namen.TOURAKEL}")
    return HTMLResponse(page, headers={"Cache-Control": "no-cache", "X-Robots-Tag": "noindex"})
