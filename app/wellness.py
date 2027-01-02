"""Wellness entlang einer Route (Tourakel, #154): Saunen, Thermen, Spas, Baeder, Plaetze mit Sauna oder an einer Therme.

Steckt im selben Deutschland-Datensatz wie die Laeden (shops.py, gebaut von shops_build.py), aber als eigene Gruppe und
mit groesserem Umkreis: fuer eine Therme faehrt man auch ein Stueck, und so ist die Gegend um das Etappenziel dabei.
"""

import logging

import poi
import shops

log = logging.getLogger("wellness")

MAX_M = 10000
LABEL = {"therme": "Therme", "bath": "Schwimmbad mit Sauna", "spa": "Spa & Wellness", "sauna": "Sauna", "camp": "Platz mit Sauna",
         "platz": "Platz an Therme/Bad"}
MISSING_HINT = "Wellness-Daten fehlen"


def route_pois(plat, plon, notes):
    """Gruppe wellness bis 10 km neben der Route, nach km. Ohne Deutschland-Bezug oder ganz ohne Datensatz leer – den
    Hinweis dazu gibt shops.route_pois schon. Datensatz von vor #154 oder Lesefehler: eigener Hinweis."""
    line = list(zip(plat.tolist(), plon.tolist()))
    db = shops.get() if shops.touches_germany(line) else None
    if db is None:
        return []

    def hint(label):
        notes.append({"km": 0.0, "lat": round(line[0][0], 5), "lon": round(line[0][1], 5), "t": "wellness",
                      "label": label, "text": "Die Wellness-Daten sind gerade nicht verfügbar."})
        notes.sort(key=lambda n: n["km"])
        return []

    try:
        if "wellness" not in db.meta:
            return hint(MISSING_HINT)
        found = db.near(line, MAX_M, shops.WELLNESS_KINDS)
    except Exception:
        log.warning("Wellness-Daten nicht lesbar", exc_info=True)
        return hint(shops.MISSING_HINT)   # voruebergehend: resultcache hebt solche Ergebnisse nicht auf
    return [{"km": s["km"], "off": s["off"], **_poi(s)} for s in found]


def _poi(s):
    return {"lat": s["lat"], "lon": s["lon"], "group": "wellness", "label": LABEL[s["kind"]], "name": s["name"] or LABEL[s["kind"]],
            "flags": {"kind": s["kind"], "hours": s["hours"], "addr": s["addr"], **s["extra"]}, "osm": poi.osm_ref(s["osm"])}


def alle():
    """Alle Orte fuer die Wellness-Karte (#158): {stand, orte} oder None, wenn der Datensatz fehlt, zu alt oder nicht lesbar ist."""
    db = shops.get()
    if db is None or "wellness" not in db.meta:
        return None
    try:
        orte = [_poi(s) for s in db.alle(shops.WELLNESS_KINDS)]
    except Exception:
        log.warning("Wellness-Daten nicht lesbar", exc_info=True)
        return None
    return {"stand": db.meta.get("source_date") or db.meta.get("built"), "orte": orte}
