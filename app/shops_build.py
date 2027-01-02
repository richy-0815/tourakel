"""Baut den Laden-Datensatz (Deutschland) fuer „Einkaufen unterwegs“ (Tourakel).

Aufruf:  python shops_build.py <deutschland.osm.pbf> <shops-de.sqlite>
Nimmt shop=supermarket|bakery|butcher|farm (Knoten und Flaechen), Flaechen als Mittelpunkt.
Dazu Wellness (#154): Saunen, Thermen, Spas, Baeder (classify_wellness) sowie Camping- und
Stellplaetze mit Sauna oder direkt an einer Therme (#159, platz_wellness; Webseiten-Funde aus wellness_plaetze.json).
"""

import datetime
import json
import logging
import math
import os
import re
import sqlite3
import sys

import osmium
from shapely.affinity import scale
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.strtree import STRtree

log = logging.getLogger("shops_build")

# Marke/Name, ohne Gross-/Kleinschreibung, Praefix-Treffer
DISCOUNT_SHOPS = ("Aldi", "Aldi Nord", "Aldi Süd", "Lidl", "Netto", "Netto Marken-Discount", "Penny", "Norma")
_DIRECT = ("bakery", "butcher", "farm")
# Service unterwegs („Unterwegs entdecken“): shop=* -> eigene Art (Gruppe „service“ in shops.py)
SERVICE = {"car_repair": "repair", "truck_repair": "truck_repair", "caravan": "caravan", "gas": "gas", "laundry": "laundry"}
_DISCOUNT_LC = tuple(s.lower() for s in DISCOUNT_SHOPS)

SCHEMA = """
PRAGMA journal_mode=OFF;
PRAGMA synchronous=OFF;
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE shop(id INTEGER PRIMARY KEY, osm TEXT, lat REAL, lon REAL, kind TEXT, name TEXT, brand TEXT, hours TEXT, addr TEXT,
                  extra TEXT);
CREATE VIRTUAL TABLE shop_ix USING rtree(id, minlon, maxlon, minlat, maxlat);
"""


def classify(tags):
    """Ladenart (discount/supermarket/bakery/butcher/farm, seit 0.47.0 auch Service: repair/truck_repair/caravan/gas/
    laundry) oder None. Waschsalon nur zum Selberwaschen (keine reine Reinigung mit self_service=no)."""
    shop = tags.get("shop")
    if shop in _DIRECT:
        return shop
    if shop in SERVICE:
        return None if shop == "laundry" and tags.get("self_service") == "no" else SERVICE[shop]
    if shop != "supermarket":
        return None
    label = (tags.get("brand") or tags.get("name") or "").strip().lower()
    if label and label.startswith(_DISCOUNT_LC):
        return "discount"
    return "supermarket"


# ---------------------------------------------------------------- Wellness (#154)
# Reihenfolge = Rang beim Zusammenfassen: die Therme gewinnt gegen „Saunagarten der Therme“
WELLNESS = ("therme", "bath", "spa", "sauna")
_THERME = re.compile(r"therme\b|thermen\b|thermal|solebad\b|mineralbad\b", re.I)
_ADULT = re.compile(r"swinger|erotik|sauna[ -]?club|club[ -]?sauna|fkk.*club|club.*fkk", re.I)
_PRIVATE = {"private", "no", "members", "permit"}
_HOTEL = {"hotel", "motel", "guest_house", "hostel", "apartment", "chalet", "alpine_hut", "wilderness_hut"}
_OK_AMENITY = {None, "public_bath", "spa", "restaurant", "cafe", "whirlpool"}   # sonst: Bordell, Club, Kindergarten …
PLATZ = ("camp_site", "caravan_site")   # eigene Regeln: platz_wellness
SAUNA_M, THERME_M = 60, 300           # Sauna auf dem Gelaende bzw. Therme/Bad nebenan
WEB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wellness_plaetze.json")
_CONTACT = ("opening_hours", "website", "contact:website", "phone", "contact:phone")


def _adult(tags):
    age = tags.get("min_age", "")
    return bool(_ADULT.search(tags.get("name", "")) or (age.isdigit() and int(age) >= 18))


def classify_wellness(tags):
    """therme | bath (Schwimmbad mit Sauna) | spa | sauna oder None.
    Draussen bleiben: Privates, Hotels und Ferienwohnungen, Fitness-/Boulderhallen, Clubs fuer Erwachsene, namenlose
    Saunen ohne jede Angabe (Gartenhaus) und Gaeste-Saunen ohne Kontakt (Raeume in Hotels und Baedern)."""
    access, tourism, leisure, amenity = (tags.get(k) for k in ("access", "tourism", "leisure", "amenity"))
    if access in _PRIVATE:
        return None
    has_sauna = leisure == "sauna" or tags.get("sauna", "no") not in ("no", "")
    if tourism in _HOTEL or tourism in PLATZ or amenity not in _OK_AMENITY or _adult(tags):
        return None
    name, bath = tags.get("name", ""), tags.get("bath:type", "")
    is_bath = amenity == "public_bath" or leisure == "water_park" or (leisure == "sports_centre" and "swimming" in tags.get("sport", ""))
    if "thermal" in bath or bath == "hot_spring" or ((is_bath or leisure == "sauna") and _THERME.search(name)):
        return "therme" if name else None
    if leisure == "spa" or amenity == "spa" or bath in ("spa", "hammam", "steam_bath"):
        return "spa" if name else None
    if is_bath:
        return "bath" if has_sauna and name else None
    if leisure == "sauna":
        contact = any(tags.get(k) for k in _CONTACT)
        return "sauna" if contact or (name and access != "customers") else None
    return None


def _merge_wellness(found):
    """Doppelte zusammenfassen: (osm, lat, lon, kind, tags)-Liste -> dieselbe ohne Ableger. Weg fallen Eintraege, die bis
    500 m neben einem besseren liegen und dessen Namen tragen, sowie Saunen ohne Kontaktdaten bis 250 m neben einem Bad
    oder Spa (einzelne Saunaraeume). Weiss nur der Ableger von der Sauna, uebernimmt der bessere das."""
    def rank(e):
        return WELLNESS.index(e[3]), -sum(1 for k in _CONTACT if e[4].get(k)), -len(e[4]), e[0]

    keep, grid = [], {}
    for e in sorted(found, key=rank):
        osm, lat, lon, kind, tg = e
        name = tg.get("name", "").casefold()
        cell = (int(lat * 100), int(lon * 100))   # ~1,1 km x 0,7 km: Nachbarzellen decken 500 m ab
        hit = None
        for q in (q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in grid.get((cell[0] + dx, cell[1] + dy), ())):
            d = math.hypot((lat - q[1]) * 110574.0, (lon - q[2]) * 111320.0 * math.cos(math.radians(lat)))
            other = q[4].get("name", "").casefold()
            same = min(len(name), len(other)) >= 5 and (name in other or other in name)
            room = kind == "sauna" and q[3] in ("therme", "bath", "spa") and not any(tg.get(k) for k in _CONTACT)
            if (same and d <= 500) or (room and d <= 250):
                hit = q
                break
        if hit:
            if tg.get("leisure") == "sauna" or tg.get("sauna", "no") != "no":
                hit[4]["sauna"] = "yes"
            continue
        e = (osm, lat, lon, kind, dict(tg))
        keep.append(e)
        grid.setdefault(cell, []).append(e)
    return keep


def is_platz(tags):
    return tags.get("tourism") in PLATZ and tags.get("access") not in _PRIVATE


def _metrisch(geom):
    """Laenge/Breite -> Meter (grob, fuer Abstaende bis einige 100 m in Deutschland genau genug)."""
    return scale(geom, 111320.0 * math.cos(math.radians(51.2)), 110574.0, origin=(0, 0))


def platz_wellness(plaetze, saunen, wellness, web):
    """Camping- und Stellplaetze mit Sauna (camp) oder bis THERME_M neben Therme/Bad mit Sauna (platz).
    plaetze: [(osm, lat, lon, Geometrie, tags)], saunen: [(lat, lon)] aller nicht privaten Saunen, wellness: Ergebnis von
    _merge_wellness, web: Inhalt von wellness_plaetze.json. -> [(osm, lat, lon, kind, tags, zusatz)]; zusatz: sauna
    yes|likely|"", src [osm|karte|web], src_url, near {name, m}, art camp|stell."""
    funde = web.get("plaetze", {})
    plaetze = list(plaetze)
    da = {p[0] for p in plaetze}
    for e in web.get("extra", []):
        if e["osm"] not in da:   # inzwischen richtig in OSM eingetragen: dann gilt OSM
            plaetze.append((e["osm"], e["lat"], e["lon"], Point(e["lon"], e["lat"]), e["tags"]))
        funde = {**funde, e["osm"]: [e["sauna"], e["url"]]}
    s_geo = [_metrisch(Point(lon, lat)) for lat, lon in saunen]
    baeder = [w for w in wellness if w[3] in ("therme", "bath")]
    b_geo = [_metrisch(Point(w[2], w[1])) for w in baeder]
    s_tree, b_tree = STRtree(s_geo), STRtree(b_geo)
    roh = []
    for osm, lat, lon, geom, tg in plaetze:
        g = _metrisch(geom)
        angabe, treffer = tg.get("sauna", ""), funde.get(osm)
        src = [n for n, da_ in (("osm", angabe not in ("", "no")), ("karte", len(s_tree.query(g, "dwithin", SAUNA_M)) > 0),
                                ("web", bool(treffer))) if da_]
        sauna = "yes" if "osm" in src or (treffer and treffer[0] == "yes") or ("karte" in src and angabe != "no") else \
            "likely" if treffer and angabe != "no" else ""
        nah = sorted((round(b_geo[i].distance(g)), baeder[i][4].get("name", "")) for i in b_tree.query(g, "dwithin", THERME_M))
        if nah and "osm" not in src and not (treffer and treffer[0] == "yes"):
            sauna = ""   # Sauna gehoert dann zur Therme bzw. zum Bad nebenan
        if not sauna and not nah:
            continue
        z = {"art": "camp" if tg["tourism"] == "camp_site" else "stell", "sauna": sauna}
        if sauna:
            z["src"] = src
        if sauna and treffer:
            z["src_url"] = treffer[1]
        if nah:
            z["near"] = {"m": nah[0][0], "name": nah[0][1]}
        roh.append((osm, lat, lon, "camp" if sauna else "platz", tg, z))
    # Doppelt eingetragene Plaetze (Punkt und Flaeche, mehrere Teilflaechen): der besser belegte bleibt
    keep, grid = [], {}
    for e in sorted(roh, key=lambda e: (("yes", "likely", "").index(e[5]["sauna"]), not e[4].get("name"), -len(e[4]), e[0])):
        name, art, cell = e[4].get("name", "").casefold(), e[5]["art"], (int(e[1] * 100), int(e[2] * 100))
        p, hit = _metrisch(Point(e[2], e[1])), None
        for q in (q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in grid.get((cell[0] + dx, cell[1] + dy), ())):
            d, other = p.distance(_metrisch(Point(q[2], q[1]))), q[4].get("name", "").casefold()
            if q[5]["art"] == art and (d <= 60 or (d <= 400 and (not name or name == other))):
                hit = q
                break
        if hit:
            if "near" in e[5]:
                hit[5].setdefault("near", e[5]["near"])
            continue
        keep.append(e)
        grid.setdefault(cell, []).append(e)
    return keep


def wellness_extra(tg):
    """Kontakt wie bei Laeden, dazu sauna: yes | no | likely (Therme ohne Angabe)."""
    v = tg.get("sauna")
    sauna = "yes" if tg.get("leisure") == "sauna" or v not in (None, "no", "") else "no" if v == "no" else "likely"
    d = json.loads(extra(tg) or "{}")
    d["sauna"] = sauna
    if tg.get("access") == "customers":
        d["guests"] = True
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def _addr(tags):
    street = " ".join(p for p in (tags.get("addr:street"), tags.get("addr:housenumber")) if p)
    town = " ".join(p for p in (tags.get("addr:postcode"), tags.get("addr:city")) if p)
    return ", ".join(p for p in (street, town) if p)


def extra(tg):
    """Detail-Karte (0.54.0, #31): Kontakt, Beschreibung, Betreiber und Leistungen (service:vehicle:*=yes) als JSON –
    nur gesetzte Felder, damit der Datensatz klein bleibt."""
    sv = sorted(k.split(":", 2)[2] for k, v in tg.items() if k.startswith("service:vehicle:") and v in ("yes", "designated"))
    d = {"phone": tg.get("phone") or tg.get("contact:phone") or "", "website": tg.get("website") or tg.get("contact:website") or "",
         "email": tg.get("email") or tg.get("contact:email") or "", "description": (tg.get("description:de") or tg.get("description") or "")[:500],
         "operator": tg.get("operator", ""), "services": sv,
         "gas_exchange": tg.get("shop") == "gas" or tg.get("service:gas") == "yes" or tg.get("gas:exchange") == "yes",
         "self_service": tg.get("self_service") == "yes"}
    d = {k: v for k, v in d.items() if v}
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")) if d else None


def _insert(db, seq, osm, lat, lon, kind, tg, ext=None):
    db.execute("INSERT INTO shop VALUES (?,?,?,?,?,?,?,?,?,?)",
               (seq, osm, lat, lon, kind, tg.get("name", ""), tg.get("brand", ""), tg.get("opening_hours", ""), _addr(tg), ext or extra(tg)))
    db.execute("INSERT INTO shop_ix VALUES (?,?,?,?,?)", (seq, lon, lon, lat, lat))


def _source_date(src):
    """Stand der Quelldaten: Zeitstempel aus dem pbf-Header (pyosmium), sonst Datum der Datei."""
    try:
        ts = osmium.io.Reader(src).header().get("osmosis_replication_timestamp")
        if ts:
            return ts[:10]
    except Exception:  # noqa: BLE001 – Header nicht lesbar: auf Dateidatum zurueckfallen
        pass
    return datetime.datetime.fromtimestamp(os.path.getmtime(src), datetime.timezone.utc).date().isoformat()


def build(src, dst):
    """Baut dst aus der OSM-Datei src (pbf/xml); schreibt erst dst.tmp, dann atomar. Gibt die Anzahl zurueck."""
    tmp = dst + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    seq = 0
    fp = (osmium.FileProcessor(src)
          .with_locations(os.environ.get("OSM_INDEX", "flex_mem"))
          .with_areas(osmium.filter.KeyFilter("shop", "sauna", "leisure", "amenity", "tourism")))
    wellness, plaetze, saunen = [], [], []   # erst sammeln, am Ende zusammenfassen
    for o in fp:
        if o.is_node():
            if not o.tags or not o.location.valid():
                continue
            tg = dict(o.tags)
            kind = classify(tg)
            if is_platz(tg):
                plaetze.append((f"n{o.id}", o.location.lat, o.location.lon, Point(o.location.lon, o.location.lat), tg))
            elif tg.get("leisure") == "sauna" and tg.get("access") not in _PRIVATE:
                saunen.append((o.location.lat, o.location.lon))
            if kind:
                seq += 1
                _insert(db, seq, f"n{o.id}", o.location.lat, o.location.lon, kind, tg)
            elif (wkind := classify_wellness(tg)):
                wellness.append((f"n{o.id}", o.location.lat, o.location.lon, wkind, tg))
        elif o.is_area():
            tg = dict(o.tags)
            kind = classify(tg)
            wkind = None if kind else classify_wellness(tg)
            platz, sauna = is_platz(tg), tg.get("leisure") == "sauna" and tg.get("access") not in _PRIVATE
            if not (kind or wkind or platz or sauna):
                continue
            try:
                parts = []
                for outer in o.outer_rings():
                    shell = [(n.lon, n.lat) for n in outer]
                    holes = [[(n.lon, n.lat) for n in inner] for inner in o.inner_rings(outer)]
                    parts.append(Polygon(shell, holes))
                geom = parts[0] if len(parts) == 1 else MultiPolygon(parts)
            except Exception:  # noqa: BLE001 – kaputte Geometrie ueberspringen, Bau laeuft weiter
                continue
            if geom.is_empty:
                continue
            c = geom.centroid
            if not geom.contains(c):   # L-foermige Gebaeude: Punkt sicher innen
                c = geom.representative_point()
            osm = f"{'w' if o.from_way() else 'r'}{o.orig_id()}"
            if platz:
                plaetze.append((osm, c.y, c.x, geom, tg))
            if sauna:
                saunen.append((c.y, c.x))
            if wkind:
                wellness.append((osm, c.y, c.x, wkind, tg))
            if not kind:
                continue
            seq += 1
            _insert(db, seq, osm, c.y, c.x, kind, tg)
    n_shops, wellness = seq, _merge_wellness(wellness)
    for osm, lat, lon, kind, tg in wellness:
        seq += 1
        _insert(db, seq, osm, lat, lon, kind, tg, wellness_extra(tg))
    with open(WEB_FILE, encoding="utf-8") as f:
        web = json.load(f)
    platz = platz_wellness(plaetze, saunen, wellness, web)
    for osm, lat, lon, kind, tg, zusatz in platz:
        seq += 1
        _insert(db, seq, osm, lat, lon, kind, tg, json.dumps({**json.loads(extra(tg) or "{}"), **zusatz}, ensure_ascii=False,
                                                             separators=(",", ":")))
    built = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    db.executemany("INSERT INTO meta VALUES (?,?)",
                   [("built", built), ("count", str(n_shops)), ("wellness", str(len(wellness) + len(platz))),
                    ("plaetze", str(len(platz))), ("plaetze_stand", web["stand"]), ("source_date", _source_date(src))])
    db.commit()
    db.close()
    os.replace(tmp, dst)
    log.info("%d Laeden, %d Wellness-Orte, davon %d Plaetze -> %s", n_shops, len(wellness) + len(platz), len(platz), dst)
    return n_shops


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if len(sys.argv) != 3:
        sys.exit("Aufruf: shops_build.py <quelle.osm.pbf> <shops-de.sqlite>")
    print(json.dumps({"count": build(sys.argv[1], sys.argv[2])}))
