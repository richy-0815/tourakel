"""Ausfluege: Rad- und Wandertouren (nur Tourakel, seit 1.4.0) – eigene Touren, auf Wunsch mit einer Womo-Reise verknuepft.

Gerechnet wird mit demselben Valhalla und denselben Kacheln wie die Womo-Route (bicycle/pedestrian), Hoehen aus dem.py.
Ablage: data/ausfluege/<benutzer>/<id>.json – Punkte und Einstellungen; die Route entsteht beim Oeffnen neu."""

import json
import logging
import math
import os
import re
import secrets
import threading
import time
from xml.sax.saxutils import escape

import httpx
import numpy as np

import analyze
import dem
import osmdb
import planner
import poi
import trips

log = logging.getLogger("ausflug")

ARTEN = {"rad": "Tourenrad", "mtb": "Mountainbike", "fuss": "zu Fuß"}
STUFEN = {1: "leicht", 2: "mittel", 3: "anspruchsvoll"}   # Wanderskala T1 bis T3 (OSM sac_scale)
MAX_POINTS = 15
MAX_KM = {"rad": 300, "mtb": 200, "fuss": 60}   # Luftlinie ueber alle Punkte
MAX_PRO_LOGIN = 50
MAX_NAME = 80
NEBEN_WEG_M = 150
STEP_M = 50                       # Abstand der Hoehenpunkte
GLATT = 5                         # gleitender Mittelwert ueber so viele Hoehenpunkte (250 m) gegen das 90-m-Raster
SCHWELLE_M = 5                    # kleinere Huegel zaehlen nicht als Hoehenmeter
PROFIL_MAX = 300
ID_RE = r"^[0-9a-f]{12}$"
STRASSE = {"road", "ramp", "turn_channel"}
FEST, SCHOTTER = {"paved_smooth", "paved", "paved_rough"}, {"compacted", "gravel"}
# Orte auf der Karte: Gruppe der Seite -> Gruppe aus analyze.POI_KIND
ORTE = {"sehen": ("sight", "pause"), "essen": ("food",), "wasser": ("camp",), "platz": ("camp",)}
ORTE_MAX = 150                    # je Gruppe und Ausschnitt
ORTE_GRAD = (0.7, 1.2)            # groesster Ausschnitt (Breite, Laenge)
OHNE_NAMEN = {"Aussichtspunkt", "Aussichtsturm", "Picknickplatz", "Trinkwasser", "Frischwasser", "Badestelle", "Wasserfall", "Campingplatz",
              "Wohnmobil-Stellplatz"}   # auch namenlos ein Ziel; ein namenloser Gipfel oder ein namenloses Restaurant nicht
_lock = threading.Lock()


class AusflugError(ValueError):
    """Fehler mit Text fuer die Seite."""


# ---------------------------------------------------------------- Eingaben
def _text(v):
    """Eine Zeile ohne Steuerzeichen (die machen das GPX ungueltig)."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f\ufffe\uffff]", " ", str(v or "")).split())


def _zahl(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:   # nan faellt hier auch raus
        raise AusflugError("Ungültiger Punkt.")
    return float(v)


def eingabe(body):
    """Punkte und Einstellungen pruefen -> dict mit punkte, art, stufe, runde."""
    if not isinstance(body, dict) or not isinstance(body.get("punkte"), list):
        raise AusflugError("Ungültige Anfrage.")
    art = body.get("art")
    if not isinstance(art, str) or art not in ARTEN:
        raise AusflugError("Bitte Rad oder zu Fuß wählen.")
    stufe = body.get("stufe")
    stufe = stufe if type(stufe) is int and stufe in STUFEN else 1
    if len(body["punkte"]) > MAX_POINTS:
        raise AusflugError(f"Höchstens {MAX_POINTS} Punkte.")
    pts = []
    for p in body["punkte"]:
        if not isinstance(p, dict):
            raise AusflugError("Ungültiger Punkt.")
        pts.append({"lat": _zahl(p.get("lat"), -90, 90), "lon": _zahl(p.get("lon"), -180, 180), "name": _text(p.get("name"))[:120]})
    if len(pts) < 2:
        raise AusflugError("Setzt mindestens Start und Ziel.")
    return {"punkte": pts, "art": art, "stufe": stufe, "runde": body.get("runde") is True}


def _meter(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * k) * 111_195


# ---------------------------------------------------------------- Valhalla
def _costing(art, stufe):
    if art == "fuss":
        return "pedestrian", {"use_ferry": 0, "max_hiking_difficulty": stufe}
    if art == "mtb":
        return "bicycle", {"bicycle_type": "Mountain", "use_roads": 0.1, "use_ferry": 0}
    return "bicycle", {"bicycle_type": "Hybrid", "use_roads": 0.2, "use_ferry": 0}


def _frage(path, req):
    try:
        r = planner._post(path, req, 60)
        return r.status_code, r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Valhalla %s: %s", path, e)
        raise AusflugError("Der Routenplaner ist gerade nicht erreichbar.") from e


def _route(coords, art, stufe):
    costing, opts = _costing(art, stufe)
    return _frage("route", {"locations": [{"lat": a, "lon": b} for a, b in coords], "costing": costing, "costing_options": {costing: opts},
                            "units": "kilometers", "directions_type": "none"})


def _keine_route(coords, e, data):
    code = data.get("error_code")
    log.info("Ausflug ohne Route: %s %s", code, data.get("error"))
    if code in (170, 171, 442, 443):
        if e["art"] == "fuss":
            for s in range(e["stufe"] + 1, max(STUFEN) + 1):
                if _route(coords, "fuss", s)[0] == 200:
                    return f"Mit „{STUFEN[e['stufe']]}“ finden wir keinen Weg, mit „{STUFEN[s]}“ schon. Stellt die Schwierigkeit um."
        return f"Keine Route gefunden. Liegen alle Punkte an einem Weg im Planungsgebiet ({planner.AREA})?"
    if code == 154:
        return "Die Tour ist zu lang. Setzt die Punkte näher zusammen."
    return "Keine Route gefunden. Verschiebt die Punkte ein Stück und versucht es noch einmal."


def _kanten(shape, art, stufe):
    """Wegstuecke eines Abschnitts (Belag, Art, Wanderskala). None: nicht zu ermitteln – die Route gilt trotzdem."""
    costing, opts = _costing(art, stufe)
    names = ("use", "length", "surface", "sac_scale", "begin_shape_index", "end_shape_index")
    try:
        status, d = _frage("trace_attributes", {"encoded_polyline": shape, "costing": costing, "costing_options": {costing: opts},
                                                "shape_match": "edge_walk", "units": "kilometers",
                                                "filters": {"attributes": [f"edge.{n}" for n in names], "action": "include"}})
    except AusflugError:
        return None
    return d.get("edges") if status == 200 else None


# ---------------------------------------------------------------- Hoehen und Zeit
def _hoehen(linie):
    """-> (Profil [[km, m], …], hoch, runter, hoechster Punkt) oder None, wenn die Hoehendaten fehlen."""
    lat, lon = np.array([p[0] for p in linie]), np.array([p[1] for p in linie])
    k = np.cos(np.radians((lat[1:] + lat[:-1]) / 2))
    s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(lat), np.diff(lon) * k) * 111_195)])
    if s[-1] <= 0:
        return None
    x = np.linspace(0, s[-1], max(2, int(s[-1] // STEP_M) + 1))
    try:
        z = np.asarray(dem.sample(np.interp(x, s, lat), np.interp(x, s, lon)), float)
    except Exception:   # Kachel nicht ladbar oder kaputt: Route ohne Hoehen ist besser als keine
        log.warning("Ausflug ohne Hoehen", exc_info=True)
        return None
    if len(z) >= GLATT:
        rand = GLATT // 2
        z = np.convolve(np.pad(z, rand, mode="edge"), np.ones(GLATT) / GLATT, mode="valid")
    hoch, runter = hoehenmeter(z.tolist())
    step = max(1, math.ceil(len(z) / PROFIL_MAX))
    idx = sorted({*range(0, len(z), step), len(z) - 1, int(np.argmax(z))})
    return [[round(float(x[i]) / 1000, 2), round(float(z[i]))] for i in idx], hoch, runter, round(float(z.max()))


def hoehenmeter(z):
    """Auf- und Abstieg; Schwankungen unter SCHWELLE_M zaehlen nicht."""
    hoch = runter = 0.0
    fest = z[0]
    for v in z[1:]:
        if v - fest >= SCHWELLE_M:
            hoch += v - fest
            fest = v
        elif fest - v >= SCHWELLE_M:
            runter += fest - v
            fest = v
    return round(hoch), round(runter)


def dauer(art, km, valhalla_min, hoch, runter):
    """Minuten ohne Pausen: groesserer Wert aus waagerecht/senkrecht plus halber kleinerer (wie DIN 33466)."""
    if art == "fuss":
        weg, berg = km / 4 * 60, (hoch / 300 + runter / 500) * 60
    else:
        weg, berg = valhalla_min, hoch / 500 * 60
    return round(max(weg, berg) + min(weg, berg) / 2)


# ---------------------------------------------------------------- Planen
def _km(x):
    return f"{x:.1f}".replace(".", ",") + " km" if x >= 0.95 else f"{max(10, round(x * 100) * 10)} m"


def _hinweise(e, wege, unklar):
    fuss, out = e["art"] == "fuss", []
    if wege["faehre"] > 0:
        out.append(f"Ein Teil der Strecke ({_km(wege['faehre'])}) ist eine Fähre. "
                   + ("Die Überfahrt steckt nicht in der Dauer." if fuss else "Prüft, ob Räder mitdürfen."))
    if wege["schwer"] > 0.02:
        out.append(f"{_km(wege['schwer'])} sind schwieriger als „{STUFEN[e['stufe']]}“ (auf der Karte rot)." if fuss else
                   f"{_km(wege['schwer'])} führen über Bergwanderwege (auf der Karte rot). "
                   "Rechnet mit Schieben oder Tragen, manche Wege sind für Räder gesperrt.")
    if wege["treppe"] > 0 and not fuss:
        out.append("Unterwegs gibt es Treppen, dort müsst ihr schieben oder tragen.")
    if unklar:
        out.append("Für einen Teil der Strecke fehlen Angaben zum Weg. Schwierige Stellen können dort unerkannt sein.")
    return out


def plan(body):
    e = eingabe(body)
    pts = [*e["punkte"], e["punkte"][0]] if e["runde"] else e["punkte"]
    coords = [(p["lat"], p["lon"]) for p in pts]
    luft = sum(_meter(a, b) for a, b in zip(coords, coords[1:])) / 1000
    if luft > MAX_KM[e["art"]]:
        raise AusflugError(f"Das sind schon in Luftlinie {round(luft)} km. Bei „{ARTEN[e['art']]}“ gehen höchstens {MAX_KM[e['art']]} km.")
    if luft < 0.02:
        raise AusflugError("Start und Ziel liegen am selben Ort. Setzt einen weiteren Punkt.")
    # Valhalla nimmt je Stufe andere Wege als Startpunkt und findet mit „mittel“ manchmal nichts, mit „leicht“ schon.
    # Ein leichterer Weg passt immer zum Wunsch, deshalb der Reihe nach abwaerts (Rad: nur ein Versuch).
    for stufe in range(e["stufe"], 0, -1) if e["art"] == "fuss" else (e["stufe"],):
        status, d = _route(coords, e["art"], stufe)
        if stufe == e["stufe"]:
            data = d
        if status == 200:
            data = d
            break
    if status != 200:
        raise AusflugError(_keine_route(coords, e, data))
    trip = data["trip"]
    linie, schwer, neben = [], [], []
    wege = dict.fromkeys(("fest", "schotter", "natur", "strasse", "faehre", "schwer", "treppe"), 0.0)
    grenze = e["stufe"] + 1 if e["art"] == "fuss" else 2
    unklar = False
    for n, leg in enumerate(trip["legs"]):
        shape = [(round(a, 6), round(b, 6)) for a, b in planner._decode(leg["shape"])]
        for p, q in ((pts[n], shape[0]), (pts[n + 1], shape[-1])):
            m = _meter((p["lat"], p["lon"]), q)
            if m > NEBEN_WEG_M and p not in [x[0] for x in neben]:
                neben.append((p, m, p["name"] or f"Punkt {pts.index(p) + 1}"))
        linie += shape[1:] if linie else shape
        kanten = _kanten(leg["shape"], e["art"], stufe) if leg["summary"]["length"] > 0 else []
        if kanten is None:
            unklar = True
            continue
        for k in kanten:
            km = float(k.get("length") or 0)
            if k.get("use") == "ferry":
                wege["faehre"] += km
                continue
            sf = k.get("surface")
            wege["fest" if sf in FEST else "schotter" if sf in SCHOTTER else "natur"] += km
            if k.get("use") in STRASSE:
                wege["strasse"] += km
            if k.get("use") == "steps":
                wege["treppe"] += km
            if (k.get("sac_scale") or 0) >= grenze:
                wege["schwer"] += km
                a, b = k.get("begin_shape_index"), k.get("end_shape_index")
                if isinstance(a, int) and isinstance(b, int) and b > a:
                    schwer.append(shape[a:b + 1])
    km = trip["summary"]["length"]
    h = _hoehen(linie)
    hinweise = _hinweise(e, wege, unklar)
    hinweise += [f"„{nm}“ liegt {_km(m / 1000)} neben dem nächsten passenden Weg." for _, m, nm in neben]
    if h:
        profil, hoch, runter, top = h
    else:
        profil, hoch, runter, top = [], None, None, None
        hinweise.append("Die Höhendaten fehlen gerade. Die Dauer gilt deshalb nur für flaches Gelände.")
    minuten = dauer(e["art"], max(km - wege["faehre"], 0), trip["summary"]["time"] / 60, hoch or 0, runter or 0)
    return {"km": round(km, 1), "minuten": minuten, "hoch": hoch, "runter": runter, "hoechster": top, "profil": profil,
            "linie": linie, "schwer": schwer, "wege": {k: round(v, 2) for k, v in wege.items()}, "hinweise": hinweise}


def gpx(name, linie):
    """GPX 1.1 aus der gezeigten Linie (ein Track)."""
    name = _text(name) or "Ausflug"
    pts = "".join(f'<trkpt lat="{a:.6f}" lon="{b:.6f}"/>' for a, b in linie)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Tourakel" xmlns="http://www.topografix.com/GPX/1/1">'
            f"<metadata><name>{escape(name)}</name></metadata><trk><name>{escape(name)}</name><trkseg>{pts}</trkseg></trk></gpx>\n")


# ---------------------------------------------------------------- Orte im Kartenausschnitt
def _ort_gruppe(label, group):
    if group == "camp":
        return {"Trinkwasser": "wasser", "Frischwasser": "wasser", "Campingplatz": "platz", "Wohnmobil-Stellplatz": "platz"}.get(label)
    return next((g for g, src in ORTE.items() if group in src), None)


def orte(box, gruppen):
    """box "lat0,lon0,lat1,lon1" (Sued, West, Nord, Ost), gruppen "sehen,essen" -> {"orte": [...], "mehr": bool}."""
    try:
        la0, lo0, la1, lo1 = (float(x) for x in str(box).split(","))
    except ValueError:
        raise AusflugError("Ungültiger Kartenausschnitt.") from None
    if not (-90 <= la0 < la1 <= 90 and -180 <= lo0 < lo1 <= 180):   # nan faellt hier auch raus
        raise AusflugError("Ungültiger Kartenausschnitt.")
    if la1 - la0 > ORTE_GRAD[0] or lo1 - lo0 > ORTE_GRAD[1]:
        raise AusflugError("Zoomt weiter hinein, um Orte zu sehen.")
    wahl = {g for g in str(gruppen).split(",") if g in ORTE}
    db = osmdb.get()
    if db is None:
        raise AusflugError("Die Orte sind gerade nicht verfügbar.")
    mitte, je = ((la0 + la1) / 2, (lo0 + lo1) / 2), {g: [] for g in wahl}
    for osm, la, lo, tg in db.pois_in(la0, lo0, la1, lo1) if wahl else ():
        spec = next((s for (k, v), s in analyze.POI_KIND.items() if tg.get(k) == v), None)
        g = _ort_gruppe(spec[0], spec[2]) if spec else None
        name = _text(tg.get("name"))[:120]
        if g not in wahl or not (name or spec[0] in OHNE_NAMEN) or tg.get("access") in ("private", "no"):
            continue
        wert = spec[1] + (1.5 if tg.get("wikidata") or tg.get("wikipedia") else 0) + (0.5 if name else 0)
        je[g].append((-wert if g == "sehen" else 0, _meter(mitte, (la, lo)),
                      {"osm": osm, "lat": round(la, 6), "lon": round(lo, 6), "name": name, "label": spec[0], "gruppe": g,
                       "flags": poi.poi_flags(tg, spec[2]) or {}, "ele": _text(tg.get("ele"))[:10]}))
    out = []
    for liste in je.values():
        out += [o for _, _, o in sorted(liste, key=lambda x: x[:2])[:ORTE_MAX]]
    return {"orte": out, "mehr": any(len(x) > ORTE_MAX for x in je.values())}


# ---------------------------------------------------------------- Ablage
def _dir(user):
    return os.path.join(os.environ.get("DATA_DIR", "/data"), "ausfluege", user.strip().lower())


def _path(user, aid):
    return os.path.join(_dir(user), aid + ".json") if isinstance(aid, str) and re.match(ID_RE, aid) and len(aid) == 12 else None


def get(user, aid):
    path = _path(user, aid)
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def list_(user, tour=None):
    """Eigene Ausfluege, neueste zuerst; tour: nur die zu dieser Reise."""
    d = _dir(user)
    if not os.path.isdir(d):
        return []
    alle = [get(user, f[:-5]) for f in os.listdir(d) if f.endswith(".json")]
    return sorted((a for a in alle if a and (tour is None or a.get("tour") == tour)), key=lambda a: a["updated"], reverse=True)


def _wert(v, hi):
    return round(v, 1) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= hi else None


def save(user, body):
    """Anlegen oder (mit vorhandener id) aendern."""
    e = eingabe(body)
    name = _text(body.get("name")) or "Ausflug"
    if len(name) > MAX_NAME:
        raise AusflugError(f"Name zu lang (höchstens {MAX_NAME} Zeichen).")
    tour = body.get("tour") or None
    if tour is not None and not trips.get(user, tour):
        raise AusflugError("Diese Reise gibt es nicht mehr. Wählt eine andere oder keine.")
    with _lock:   # Zaehlen und Schreiben zusammen, sonst reisst ein Doppelklick die Grenze
        old = get(user, body.get("id")) if body.get("id") else None
        if body.get("id") and not old:
            raise AusflugError("Diesen Ausflug gibt es nicht mehr. Speichert ihn als neuen.")
        if not old and len(list_(user)) >= MAX_PRO_LOGIN:
            raise AusflugError(f"Schon {MAX_PRO_LOGIN} Ausflüge gespeichert. Löscht erst einen alten.")
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        a = {"id": old["id"] if old else secrets.token_hex(6), "name": name, "created": old["created"] if old else now, "updated": now,
             **e, "tour": tour, "km": _wert(body.get("km"), 2000), "minuten": _wert(body.get("minuten"), 100_000), "hoch": _wert(body.get("hoch"), 100_000)}
        os.makedirs(_dir(user), exist_ok=True)
        path = _path(user, a["id"])
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(a, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)
    return a


def delete(user, aid):
    path = _path(user, aid)
    if not path or not os.path.isfile(path):
        return False
    os.remove(path)
    return True
