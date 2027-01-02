"""Wellness-Filter (#154): Einordnung, Zusammenfassen, Datensatz und Abfrage entlang der Route."""
import json
import os
import sqlite3

import numpy as np
import pytest
from shapely.geometry import Point

import shops
import shops_build as sb
import wellness

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "wellness.osm")


@pytest.mark.parametrize("tags,kind", [
    ({"leisure": "sauna", "name": "Sauna am See"}, "sauna"),
    ({"leisure": "sauna", "website": "https://s.de"}, "sauna"),
    ({"leisure": "sauna"}, None),                                              # Gartenhaus
    ({"leisure": "sauna", "name": "Biosauna", "access": "customers"}, None),    # Raum in einem Bad
    ({"leisure": "sauna", "name": "Liquidrom", "access": "customers", "opening_hours": "24/7"}, "sauna"),
    ({"leisure": "sauna", "name": "Sauna", "access": "private"}, None),
    ({"leisure": "water_park", "amenity": "public_bath", "bath:type": "thermal", "name": "Therme Erding"}, "therme"),
    ({"leisure": "water_park", "name": "Therme Bad Wörishofen"}, "therme"),
    ({"leisure": "sauna", "name": "Limes-Thermen"}, "therme"),
    ({"leisure": "water_park", "name": "Freibad Nord"}, None),
    ({"amenity": "public_bath", "bath:type": "lake", "name": "Seebad"}, None),
    ({"leisure": "water_park", "name": "Freibad Nord", "sauna": "yes"}, "bath"),
    ({"leisure": "sports_centre", "sport": "swimming", "name": "Hallenbad", "sauna": "yes"}, "bath"),
    ({"leisure": "sports_centre", "sport": "climbing", "name": "Boulderhalle", "sauna": "yes"}, None),
    ({"leisure": "fitness_centre", "name": "Fit", "sauna": "yes"}, None),
    ({"leisure": "spa", "name": "Day Spa"}, "spa"),
    ({"amenity": "public_bath", "bath:type": "hammam", "name": "Hammam"}, "spa"),
    ({"tourism": "hotel", "name": "Hotel", "sauna": "yes"}, None),
    ({"tourism": "camp_site", "name": "Camping", "sauna": "yes"}, None),
    ({"tourism": "camp_site", "name": "Camping"}, None),
    ({"amenity": "brothel", "name": "X", "sauna": "yes", "leisure": "sauna"}, None),
    ({"leisure": "sauna", "name": "Queens Saunaclub"}, None),
    ({"leisure": "sauna", "name": "City Sauna", "min_age": "18"}, None),
])
def test_classify_wellness(tags, kind):
    assert sb.classify_wellness(tags) == kind


def test_merge_ableger_und_raeume():
    th = ("w1", 51.0, 10.0, "therme", {"name": "Röder-Therme", "website": "https://r.de"})
    garten = ("n2", 51.001, 10.0, "sauna", {"name": "Saunagarten Röder-Therme", "leisure": "sauna", "phone": "1"})
    raum = ("n3", 51.0005, 10.0, "sauna", {"name": "Panorama", "leisure": "sauna"})
    nachbar = ("n4", 51.001, 10.001, "sauna", {"name": "Stadtsauna", "leisure": "sauna", "phone": "2"})
    weit = ("n5", 51.1, 10.0, "therme", {"name": "Röder-Therme"})
    got = {e[0]: e for e in sb._merge_wellness([raum, garten, th, nachbar, weit])}
    assert set(got) == {"w1", "n4", "n5"}
    assert got["w1"][4]["sauna"] == "yes" and "sauna" not in th[4]     # Ableger verraet die Sauna; Eingabe bleibt


def test_merge_ueber_zellgrenze():
    a = ("n1", 50.9999, 10.0, "spa", {"name": "Day Spa Mitte"})
    b = ("n2", 51.0001, 10.0, "spa", {"name": "Day Spa Mitte"})
    assert len(sb._merge_wellness([a, b])) == 1


def _platz(osm, lat, lon, **tags):
    return (osm, lat, lon, Point(lon, lat), {"tourism": "camp_site", "name": osm, **tags})


def _lauf(plaetze, saunen=(), wellness=(), funde=None, extra=()):
    return {e[0]: (e[3], e[5]) for e in sb.platz_wellness(plaetze, list(saunen), list(wellness), {"plaetze": funde or {}, "extra": list(extra)})}


THERME = ("w9", 51.0, 10.0, "therme", {"name": "Moor-Therme"})


def test_platz_quellen():
    got = _lauf([_platz("n1", 51.0, 10.0, sauna="yes"), _platz("n2", 51.1, 10.0), _platz("n3", 51.2, 10.0), _platz("n4", 51.3, 10.0),
                 _platz("n5", 51.4, 10.0), _platz("n6", 51.5, 10.0, sauna="no")],
                saunen=[(51.1003, 10.0), (51.4010, 10.0)], funde={"n3": ["yes", "https://a.de"], "n4": ["likely", "https://b.de"],
                                                                "n6": ["likely", "https://c.de"]})
    assert {k: (v[0], v[1]["sauna"], v[1]["src"]) for k, v in got.items()} == {
        "n1": ("camp", "yes", ["osm"]), "n2": ("camp", "yes", ["karte"]), "n3": ("camp", "yes", ["web"]), "n4": ("camp", "likely", ["web"])}
    assert got["n3"][1]["src_url"] == "https://a.de"      # n5: Sauna 110 m weg, n6: OSM sagt ausdruecklich nein


def test_platz_an_therme():
    got = _lauf([_platz("n1", 51.002, 10.0, tourism="caravan_site"), _platz("n2", 51.004, 10.0), _platz("n3", 51.001, 10.0)],
                saunen=[(51.002, 10.0)], wellness=[THERME], funde={"n3": ["yes", "https://a.de"]})
    assert set(got) == {"n1", "n3"}
    assert got["n1"] == ("platz", {"art": "stell", "sauna": "", "near": {"m": 221, "name": "Moor-Therme"}})   # Sauna der Therme
    assert got["n3"][0] == "camp" and got["n3"][1]["near"]["m"] == 111                                       # eigene Sauna laut Website


def test_platz_doppelt_und_extra():
    x = {"osm": "w7", "lat": 52.0, "lon": 13.0, "sauna": "yes", "url": "https://x.de", "tags": {"tourism": "camp_site", "name": "Falsch in OSM"}}
    got = _lauf([_platz("n1", 51.0, 10.0, name="Camp A"), _platz("w1", 51.002, 10.0, name="Camp A", sauna="yes")],
                funde={"n1": ["likely", "https://a.de"]}, extra=[x])
    assert set(got) == {"w1", "w7"} and got["w7"][1]["src_url"] == "https://x.de"
    assert set(_lauf([_platz("w7", 52.0, 13.0)], extra=[x])) == {"w7"}       # inzwischen in OSM: nicht doppelt


def test_privater_platz_faellt_raus():
    assert not sb.is_platz({"tourism": "camp_site", "access": "private"}) and sb.is_platz({"tourism": "caravan_site"})


def test_fundliste_ist_gueltig():
    with open(sb.WEB_FILE, encoding="utf-8") as f:
        d = json.load(f)
    assert len(d["plaetze"]) > 100 and d["stand"]
    assert all(k[0] in "nwr" and k[1:].isdigit() and v[0] in ("yes", "likely") and v[1].startswith("http") for k, v in d["plaetze"].items())
    assert all(sb.is_platz(e["tags"]) and e["url"].startswith("http") for e in d["extra"])


def test_extra_sauna_angabe():
    s = [json.loads(sb.wellness_extra(t))["sauna"] for t in ({"name": "Therme"}, {"sauna": "yes"}, {"sauna": "no"}, {"leisure": "sauna"})]
    assert s == ["likely", "yes", "no", "yes"]


@pytest.fixture
def db(tmp_path, monkeypatch):
    os.makedirs(tmp_path / "shops")
    dst = str(tmp_path / "shops" / "shops-de.sqlite")
    assert sb.build(FIX, dst) == 1                      # nur der Laden zaehlt als Laden
    monkeypatch.setattr(shops, "DATA_DIR", str(tmp_path))
    return dst


LAT, LON = np.array([51.0, 51.0]), np.array([9.9, 10.2])


def test_route_pois(db):
    notes = []
    got = wellness.route_pois(LAT, LON, notes)
    assert notes == []
    assert [(p["name"], p["label"], p["flags"]["sauna"]) for p in got] == [
        ("Stadtsauna", "Sauna", "yes"), ("Testtherme", "Therme", "likely"), ("Stellplatz Testtherme", "Platz an Therme/Bad", "")]
    assert got[2]["flags"]["near"]["name"] == "Testtherme" and got[2]["flags"]["art"] == "stell"
    assert {p["group"] for p in got} == {"wellness"} and got[0]["osm"] == "node/1"
    assert 4000 < got[0]["off"] < 5000 and got[0]["flags"]["hours"] == "Mo-Su 10:00-22:00"
    assert got[1]["osm"] == "way/100"                   # Flaeche als Mittelpunkt


def test_laeden_ohne_wellness(db):
    assert [p["name"] for p in shops.route_pois(LAT, LON, [])] == ["Lidl"]


def test_alter_datensatz_gibt_hinweis(db):
    c = sqlite3.connect(db)
    c.execute("DELETE FROM meta WHERE key='wellness'")
    c.commit()
    c.close()
    notes = []
    assert wellness.route_pois(LAT, LON, notes) == []
    assert [(n["t"], n["label"]) for n in notes] == [("wellness", wellness.MISSING_HINT)]


def test_ausserhalb_deutschlands_still(db):
    notes = []
    assert wellness.route_pois(np.array([43.0, 43.0]), np.array([1.0, 1.1]), notes) == [] and notes == []


# ---------------------------------------------------------------- Wellness-Karte (/wellness, #158)
def test_alle_ohne_route(db):
    d = wellness.alle()
    assert {p["name"] for p in d["orte"]} >= {"Stadtsauna", "Testtherme", "Stellplatz Testtherme"} and "stand" in d
    assert {p["flags"]["kind"] for p in d["orte"]} <= set(shops.WELLNESS_KINDS)        # keine Laeden
    route = wellness.route_pois(LAT, LON, [])
    eins = {p["osm"]: p for p in d["orte"]}
    for p in route:                                                                   # dieselben Angaben wie im Reiter
        assert eins[p["osm"]] == {k: v for k, v in p.items() if k not in ("km", "off")}


def test_karte_ohne_datensatz(tmp_path, monkeypatch):
    import wellness_web
    monkeypatch.setattr(shops, "DATA_DIR", str(tmp_path))
    assert wellness.alle() is None
    with pytest.raises(wellness_web.HTTPException) as err:
        wellness_web.api_wellness()
    assert err.value.status_code == 503


def test_karte_liefert_die_orte(db):
    import wellness_web
    r = wellness_web.api_wellness()
    assert len(json.loads(r.body)["orte"]) == len(wellness.alle()["orte"]) and r.headers["cache-control"].startswith("private")
