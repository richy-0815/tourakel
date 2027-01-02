"""Reisen fuer Tourakel Navi (seit v0.9): die Webseite schickt eine geplante Reise "ans Navi",
Der Server baut daraus ein Offline-Paket (package.py), die App laedt es.

Eine Reise beschreibt nur, WAS gefahren wird (Name, Fahrzeug, Ziele mit Uebernachtungen) –
wer sie anlegt (heute Webseite, spaeter App), ist egal.
Ablage: data/trips/<benutzer>/<id>.json
"""

import gzip
import json
import os
import re
import secrets
import shutil
import time

import namen
import quota
import streckenwahl
from planner import MAX_POINTS, _num

ID_RE = r"^[0-9a-f]{12}$"
MAX_NAME = 80
MODES = ("fast", "noway")
PREFERS = ("std", "fast", "short", "eco", "balanced")   # wie planner.PREFERS
MAX_PLAN = 200_000       # Bytes: kompletter Planer-Stand einer Tour (Punkte, Plaetze, Einstellungen)
MAX_NOTE = 4000
MAX_ANALYSIS = 40_000_000   # Bytes JSON (ungepackt) einer gespeicherten Analyse – gzip macht ~1/10 daraus
MAX_ROUTE = 5_000_000   # Bytes JSON einer gespeicherten Route (eine Reise mit 2500 km hat rund 600 KB)
KEEP_VERSIONS = 10   # wie im Web-Planer: Autobahn erlaubt / meiden

# wie planner._tourakel_costing (+ Tank/Verbrauch fuer die Reichweite in der App)
VEHICLE = {"height": (1.5, 5, 3.2), "width": (1, 4, 2.35), "length": (3, 25, 7.5), "weight": (1, 40, 3.5),
           "axle": (0.5, 12, 2.5), "vmax": (40, 130, 100), "tank": (20, 300, 90), "consumption": (5, 40, 12),
           "zgg": (1, 12, 3.5)}   # zul. Gesamtgewicht des Zugfahrzeugs (t) fuer die franzoesische Fahrzeugklasse


class TripError(ValueError):
    """Fehler mit Text fuer die Seite."""


def _dir(user):
    return os.path.join(os.environ.get("DATA_DIR", "/data"), "trips", user.strip().lower())


def _path(user, trip_id):
    if not isinstance(trip_id, str) or not re.match(ID_RE, trip_id):
        return None
    return os.path.join(_dir(user), trip_id + ".json")


def _vehicle(v):
    v = dict(v) if isinstance(v, dict) else {}
    if "consumption" not in v and "cons" in v:   # Webseite nennt den Verbrauch "cons"
        v["consumption"] = v["cons"]
    out = {k: _num(v.get(k), lo, hi, d) for k, (lo, hi, d) in VEHICLE.items()}
    out["trailer"] = bool(v.get("trailer"))
    out["tempo100"] = bool(v.get("tempo100"))   # DE: Gespann mit Tempo-100-Zulassung
    return out


PAUSES = ("auto", "2h20", "none")   # wie static-tourakel/aufenthalt.js PAUSE


def _stops(stops):
    if not isinstance(stops, list) or not 2 <= len(stops) <= MAX_POINTS:
        raise TripError(f"Eine Reise braucht 2 bis {MAX_POINTS} Ziele.")
    out = []
    for s in stops:
        try:
            lat, lon = float(s["lat"]), float(s["lon"])
        except (KeyError, TypeError, ValueError):
            raise TripError("Ungültiges Ziel.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise TripError("Ungültige Koordinate.")
        st = {"lat": lat, "lon": lon, "name": str(s.get("name") or f"Punkt {len(out) + 1}")[:120], "stop": bool(s.get("stop"))}
        if s.get("mode") in MODES:   # Einstellung fuer den Abschnitt bis hierher
            st["mode"] = s["mode"]
        if s.get("prefer") in PREFERS:   # Route bevorzugen fuer den Abschnitt bis hierher (0.70.0)
            st["prefer"] = s["prefer"]
        if s.get("auto") in PREFERS and not st["stop"]:   # von „Route bevorzugen“ gesetzter Zwischenpunkt
            st["auto"] = s["auto"]
        stay = s.get("stay")   # Aufenthalt in Minuten
        if isinstance(stay, (int, float)) and not isinstance(stay, bool) and 0 < stay <= 1440 and not st["stop"]:
            st["stay"] = int(round(stay))
        out.append(st)
    return out


def planner_avoid(a):
    import planner
    return planner.avoid_flags(a)


def save(user, data):
    """Anlegen oder (mit vorhandener id) aktualisieren -> gespeicherte Reise."""
    name = str(data.get("name") or "Reise").strip()
    if len(name) > MAX_NAME:
        raise TripError(f"Name zu lang (max. {MAX_NAME} Zeichen).")
    stops = _stops(data.get("stops"))
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    old = get(user, data.get("id")) if data.get("id") else None
    if not old:   # vorhandene Touren lassen sich auch bei vollem Konto aendern
        most = quota.limits(user)["trips"]
        if _count(user) >= most:
            raise TripError(f"Schon {most} Touren gespeichert – bitte erst alte löschen.")
        _check_room(user, 1)
    trip = {"id": old["id"] if old else secrets.token_hex(6), "name": name,
            "created": old["created"] if old else now, "updated": now,
            "vehicle": _vehicle(data.get("vehicle")), "stops": stops,
            "mode": data.get("mode") if data.get("mode") in MODES else "fast",
            "prefer": data.get("prefer") if data.get("prefer") in PREFERS else "std",
            "avoid": planner_avoid(data.get("avoid"))}   # Maut/Faehren meiden – auch fuers Reisepaket
    # „Meine Touren“: kompletter Planer-Stand + Notiz; fehlt er beim Speichern, bleibt der alte
    plan = data["plan"] if "plan" in data else (old or {}).get("plan")
    if plan is not None:
        if not isinstance(plan, dict) or len(json.dumps(plan, ensure_ascii=False)) > MAX_PLAN:
            raise TripError("Tour zu groß zum Speichern.")
        trip["plan"] = plan
    # Fahrpausen der Reise – fuers Navi; fehlt das Feld, bleibt der alte Wert
    if "pause" in data:
        trip["pause"] = data["pause"] if data["pause"] in PAUSES else "auto"
    elif (old or {}).get("pause"):
        trip["pause"] = old["pause"]
    note = data["note"] if "note" in data else (old or {}).get("note")
    if note:
        trip["note"] = str(note)[:MAX_NOTE]
    if old:
        _keep_version(user, old)
    os.makedirs(_dir(user), exist_ok=True)
    path = _path(user, trip["id"])
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(trip, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    return trip


def _vdir(user, trip_id):
    return os.path.join(_dir(user), trip_id + ".versions")


def _keep_version(user, old):
    """Vorigen Stand aufheben (die letzten KEEP_VERSIONS je Tour)."""
    d = _vdir(user, old["id"])
    os.makedirs(d, exist_ok=True)
    stamp = re.sub(r"[^0-9T]", "", old.get("updated", "")) or str(int(time.time()))
    with open(os.path.join(d, stamp + ".json"), "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False)
    for name in sorted(os.listdir(d))[:-KEEP_VERSIONS]:
        os.remove(os.path.join(d, name))


def versions(user, trip_id):
    """Fruehere Staende einer Tour, neueste zuerst: [{v, updated, name, stops}]."""
    if not _path(user, trip_id):
        return []
    d = _vdir(user, trip_id)
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d), reverse=True):
        with open(os.path.join(d, name), encoding="utf-8") as f:
            t = json.load(f)
        out.append({"v": name[:-5], "updated": t.get("updated"), "name": t.get("name"), "stops": len(t.get("stops", []))})
    return out


def restore(user, trip_id, v):
    """Frueheren Stand zurueckholen – der aktuelle wird dabei selbst zur Version."""
    if not re.match(r"^[0-9T]{6,20}$", v or "") or not get(user, trip_id):
        return None
    path = os.path.join(_vdir(user, trip_id), v + ".json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        t = json.load(f)
    return save(user, {**t, "id": trip_id})


def copy(user, trip_id):
    t = get(user, trip_id)
    if not t:
        return None
    if os.path.isfile(_rpath(user, trip_id)):
        _check_room(user, os.path.getsize(_rpath(user, trip_id)))
    new = save(user, {**{k: v for k, v in t.items() if k != "id"}, "name": f"Kopie von {t['name']}"[:MAX_NAME]})
    if os.path.isfile(_rpath(user, trip_id)):   # gleiche Punkte, gleiche Route
        shutil.copyfile(_rpath(user, trip_id), _rpath(user, new["id"]))
    return new


def get(user, trip_id):
    path = _path(user, trip_id)
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _count(user):
    d = _dir(user)
    if not os.path.isdir(d):
        return 0
    return sum(1 for f in os.listdir(d) if f.endswith(".json") and re.match(ID_RE, f[:-5]))


def _du(path):
    total = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not d.endswith(".tmp")]   # Paket im Bau zaehlt erst, wenn es fertig ist
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def trip_bytes(user):
    """Platz fuer Touren, Versionen, Routen und Analysen eines Logins."""
    return _du(_dir(user))


def used_bytes(user):
    """Gesamter Platz eines Logins: Touren und fertige Navi-Pakete."""
    return trip_bytes(user) + _du(os.path.join(os.environ.get("DATA_DIR", "/data"), "packages", user.strip().lower()))


def usage(user):
    """Stand der Quota fuer die Anzeige."""
    q = quota.limits(user)
    return {"bytes": used_bytes(user), "trips": _count(user), "max_bytes": q["mb"] * 1_000_000, "max_trips": q["trips"]}


def _check_room(user, new, old=0):
    """Passen new Bytes noch ins Konto (old = Groesse der Datei, die ersetzt wird)? Kleiner werden darf sie immer."""
    if new > old and used_bytes(user) - old + new > quota.limits(user)["mb"] * 1_000_000:
        raise TripError("Dein Speicherplatz ist voll – bitte alte Navi-Pakete oder Touren löschen.")


def _store_gz(user, path, raw):
    """Gepackt ablegen, wenn der Platz reicht – geprueft wird die wirkliche Groesse, vor dem Schreiben."""
    data = gzip.compress(raw, compresslevel=6)
    _check_room(user, len(data), os.path.getsize(path) if os.path.exists(path) else 0)
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)


def list_(user):
    d = _dir(user)
    if not os.path.isdir(d):
        return []
    out = [get(user, f[:-5]) for f in os.listdir(d) if f.endswith(".json")]
    return sorted((t for t in out if t), key=lambda t: t["updated"], reverse=True)


def _apath(user, trip_id):
    """Gespeicherte Analyse einer Tour (0.28.1): <id>.analysis.gz – endet nicht auf .json, list_ sieht sie nicht."""
    p = _path(user, trip_id)
    return p[:-5] + ".analysis.gz" if p else None


def save_analysis(user, trip_id, gpx_hash, result):
    """Letzte Analyse zur Tour ablegen (ersetzt die vorige). gpx_hash sagt, zu welcher geplanten Route sie gehoert."""
    if not get(user, trip_id):
        return None
    if not isinstance(gpx_hash, str) or not re.match(r"^[0-9a-f]{16,64}$", gpx_hash) or not isinstance(result, dict):
        raise TripError("Ungültige Analyse.")
    raw = json.dumps({"gpx_hash": gpx_hash, "saved": time.strftime("%Y-%m-%dT%H:%M:%S"), "result": result},
                     ensure_ascii=False).encode()
    if len(raw) > MAX_ANALYSIS:
        raise TripError("Analyse zu groß zum Speichern.")
    _store_gz(user, _apath(user, trip_id), raw)
    return analysis_info(user, trip_id)


def load_analysis(user, trip_id):
    path = _apath(user, trip_id)
    if not path or not os.path.isfile(path):
        return None
    with gzip.open(path, "rb") as f:
        d = json.loads(f.read())
    namen.neu_ergebnis(d.get("result") if isinstance(d, dict) else None)
    return d


def analysis_info(user, trip_id):
    """Nur ob/wann es eine gibt (fuer die Tourenliste), ohne das grosse JSON zu lesen."""
    path = _apath(user, trip_id)
    if not path or not os.path.isfile(path):
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))


def _rpath(user, trip_id):
    """Gespeicherte Route einer Tour (0.93.0): <id>.route.gz"""
    p = _path(user, trip_id)
    return p[:-5] + ".route.gz" if p else None


def save_route(user, trip_id, key, plan):
    """Geplante Route (Antwort von /api/plan) zur Tour ablegen, ersetzt die vorige. key sagt, fuer welche Punkte und
    Einstellungen sie gilt; ob er noch passt, prueft die Seite beim Oeffnen. -> Zeitpunkt oder None (Tour unbekannt)."""
    if not get(user, trip_id):
        return None
    if not isinstance(key, str) or not re.match(r"^[0-9a-f]{16,64}$", key) or not isinstance(plan, dict) or not isinstance(plan.get("gpx"), str):
        raise TripError("Ungültige Route.")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    raw = json.dumps({"key": key, "saved": now, "plan": plan}, ensure_ascii=False).encode()
    if len(raw) > MAX_ROUTE:
        raise TripError("Route zu groß zum Speichern.")
    _store_gz(user, _rpath(user, trip_id), raw)
    return now


def load_route(user, trip_id):
    """{key, saved, plan, newer_maps} oder None. newer_maps: seit der Planung gibt es neue Strassenkarten."""
    path = _rpath(user, trip_id)
    if not path or not os.path.isfile(path):
        return None
    try:
        with gzip.open(path, "rb") as f:
            r = json.loads(f.read())
        old = r["plan"].get("maps")
    except (OSError, EOFError, ValueError, KeyError, AttributeError):   # beschaedigt: dann eben neu planen
        return None
    now = streckenwahl.karte()
    return {**r, "newer_maps": bool(old and now and now > old)}


def delete(user, trip_id):
    path = _path(user, trip_id)
    if not path or not os.path.isfile(path):
        return False
    os.remove(path)
    for extra in (_apath(user, trip_id), _rpath(user, trip_id)):
        if os.path.isfile(extra):
            os.remove(extra)
    d = _vdir(user, trip_id)
    if os.path.isdir(d):
        for name in os.listdir(d):
            os.remove(os.path.join(d, name))
        os.rmdir(d)
    return True
