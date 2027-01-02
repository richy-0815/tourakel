"""1.0.0: Touraufträge der Schnittstelle – prüfen, Orte auflösen, im Hintergrund planen, Grenzen."""
import os
import re
import threading
import time

import pytest

import auth
import planner
import prefs
import quota
import tourauftrag
import trips
from test_admin import env  # noqa: F401 – Fixture

TOURAKEL_JS = os.path.join(os.path.dirname(__file__), "..", "app", "static-tourakel", "tourakel.js")
Z = {"ort": "Berlin"}
DREI = [{"ort": "Berlin"}, {"ort": "Tretenhofstraße 76, Seelbach", "name": "Schwarzwälder Hof", "nacht": True},
        {"lat": 43.846, "lon": 6.512, "name": "Castellane"}]


def hit(lat, lon, imp=0.5, name="Ort, Land", area=True):
    return {"name": name, "lat": lat, "lon": lon, "in_area": area, "importance": imp}


ORTE = {"Berlin": [hit(52.5, 13.4, 0.85, "Berlin, Deutschland")],
        "Tretenhofstraße 76, Seelbach": [hit(48.3, 7.94, 0.1, "76, Tretenhofstraße, Seelbach")],
        "Neustadt": [hit(49.35, 8.14, 0.45, "Neustadt A"), hit(47.9, 8.2, 0.40, "Neustadt B")]}


def fake_plan(points, app, mode="fast", vehicle=None, name=None, avoid_zones=None, nights=None, avoid=None, compare=False):
    n = sum(1 for p in points[1:-1] if p.get("stop")) + 1
    return {"km": 500.0 * n, "minutes": 300 * n, "stages": [{"km": 500.0, "min": 300}] * n, "too_long": False, "note": None,
            "avoid_note": None, "has_toll": True, "has_ferry": False, "night_hints": None, "gpx": "<gpx/>"}


@pytest.fixture
def ta(env, monkeypatch):  # noqa: F811
    tourauftrag.leeren()
    monkeypatch.setattr(planner, "geocode", lambda q: ORTE.get(q, []))
    monkeypatch.setattr(planner, "plan", fake_plan)
    monkeypatch.setattr(tourauftrag, "GEO_WARTEN_S", 0)
    yield tourauftrag
    tourauftrag.leeren()


def warte(user, aid):
    for _ in range(500):
        s = tourauftrag.stand(user, aid)
        if s["stand"] not in ("wartet", "rechnet"):
            return s
        time.sleep(0.01)
    raise AssertionError(f"Auftrag hängt: {s}")


def lauf(**body):
    return warte("olaf", tourauftrag.neu("olaf", {"ziele": DREI, **body}))


# ---------------------------------------------------------------- Prüfen
def test_standardmasse_wie_auf_der_seite():
    js = open(TOURAKEL_JS, encoding="utf-8").read().split("const DEFAULTS = {")[1].split("};")[0]
    for k in ("height", "width", "length", "weight", "axle", "vmax", "tank", "cons"):
        assert float(re.search(rf"\b{k}: ([\d.]+)", js).group(1)) == tourauftrag.STANDARD[k]


@pytest.mark.parametrize("body", [
    None, [], {}, {"ziele": None}, {"ziele": [{"ort": "Berlin"}]}, {"ziele": [Z] * 26},
    {"ziele": [Z, {"ort": "Rom", "lat": 1, "lon": 2}]}, {"ziele": [Z, {"lat": 95, "lon": 2}]}, {"ziele": [Z, {"lat": 45}]},
    {"ziele": [Z, {"lat": float("nan"), "lon": 2}]}, {"ziele": [Z, {"lat": 10**400, "lon": 2}]}, {"ziele": [Z, "Rom"]},
    {"ziele": [Z, {"ort": None}]}, {"ziele": [Z, {"ort": "x" * 121}]}, {"ziele": [Z, {"ort": "Rom", "nacht": 1}]},
    {"ziele": [Z, {"ort": "Rom", "nahct": True}]}, {"ziele": [Z, Z], "name": "x" * 81}, {"ziele": [Z, Z], "name": 5},
    {"ziele": [Z, Z], "tageslimit": {"stunden": True}}, {"ziele": [Z, Z], "tageslimit": {"stunden": 13}},
    {"ziele": [Z, Z], "tageslimit": {}}, {"ziele": [Z, Z], "tageslimit": [6]},
    {"ziele": [Z, Z], "nachtplatz": {"sterne_min": 5}}, {"ziele": [Z, Z], "tageslimit": {"km": 500}, "nachtplatz": {"sterne_min": 6}},
    {"ziele": [Z, Z], "meiden": {"maut": "nein"}}, {"ziele": [Z, Z], "speichern": "ja"},
    {"ziele": [Z, Z], "fahrzeug": "gibtsnicht"}, {"ziele": [Z, Z], "fahrzeug": ["Bus"]}, {"ziele": [Z, Z], "speichrn": True}])
def test_ungueltig(ta, body):
    with pytest.raises(ta.AuftragError):
        ta.pruefen("olaf", body)


def test_unbekanntes_feld_wird_genannt(ta):
    with pytest.raises(ta.AuftragError, match="speichrn"):
        ta.pruefen("olaf", {"ziele": [Z, Z], "speichrn": True})


def test_fahrzeug(ta):
    veh, hinweis = ta.fahrzeug("olaf")
    assert veh["height"] == ta.STANDARD["height"] and "Standard" in hinweis
    assert ta.fahrzeug("olaf", "Standard")[0]["height"] == ta.STANDARD["height"]
    prefs.put("olaf", {"profiles": {"at": 1, "active": "Bus", "profiles": {"Bus": {"height": 3.1}, "Womo": {"height": 3.4}}}})
    veh, hinweis = ta.fahrzeug("olaf")
    assert veh["height"] == 3.1 and veh["length"] == ta.STANDARD["length"] and hinweis is None
    assert ta.fahrzeug("olaf", "Womo")[0]["height"] == 3.4


# ---------------------------------------------------------------- Orte
def _orte(monkeypatch, *hits):
    monkeypatch.setattr(planner, "geocode", lambda q: list(hits))
    return tourauftrag.aufloesen([{"ort": "X", "name": None, "naechte": 0}])


def test_berlin_ist_eindeutig(ta, monkeypatch):
    punkte, unklar = _orte(monkeypatch, hit(52.5, 13.4, 0.85), hit(54.0, 10.4, 0.35))
    assert unklar == [] and punkte[0]["lat"] == 52.5


def test_gleichrangige_orte_sind_mehrdeutig(ta, monkeypatch):
    _, unklar = _orte(monkeypatch, hit(49.35, 8.14, 0.45), hit(47.9, 8.2, 0.40))
    assert unklar[0]["grund"] == "mehrdeutig" and unklar[0]["ziel"] == 1 and len(unklar[0]["treffer"]) == 2
    assert set(unklar[0]["treffer"][0]) == {"name", "lat", "lon", "im_gebiet"}


def test_gebiet_um_den_ort_loest_keine_rueckfrage_aus(ta, monkeypatch):
    """1.0.1: gleichnamiger Landkreis zählt nicht, auch wenn er zuerst kommt; echte Namensvettern bleiben eine Frage."""
    kreis = {**hit(44.03, 6.52, 0.5), "gebiet": True}
    for treffer in ((hit(43.85, 6.51, 0.53), kreis), (kreis, hit(43.85, 6.51, 0.45))):
        punkte, unklar = _orte(monkeypatch, *treffer)
        assert unklar == [] and punkte[0]["lat"] == 43.85
    _, unklar = _orte(monkeypatch, hit(43.85, 6.51, 0.53), kreis, hit(48.0, 2.0, 0.5))
    assert [t["lat"] for t in unklar[0]["treffer"]] == [43.85, 48.0]


def test_nahe_treffer_sind_eindeutig(ta, monkeypatch):
    punkte, unklar = _orte(monkeypatch, hit(48.30, 7.94, 0.1), hit(48.31, 7.95, 0.1))
    assert unklar == [] and punkte[0]["lat"] == 48.30


def test_bekannter_ort_ausserhalb_wird_nicht_still_ersetzt(ta, monkeypatch):
    """„Prag“: die Stadt liegt ausserhalb des Planungsgebiets, ein gleichnamiger Weiler drin -> nachfragen."""
    _, unklar = _orte(monkeypatch, hit(50.08, 14.42, 0.85, area=False), hit(47.5, 14.0, 0.2))
    assert unklar[0]["grund"] == "mehrdeutig" and [t["im_gebiet"] for t in unklar[0]["treffer"]] == [False, True]


def test_unwichtiger_treffer_ausserhalb_stoert_nicht(ta, monkeypatch):
    punkte, unklar = _orte(monkeypatch, hit(48.3, 7.94, 0.7), hit(40.0, -80.0, 0.4, area=False))
    assert unklar == [] and punkte[0]["lat"] == 48.3


def test_adresse_ohne_namen_heisst_wie_eingegeben(ta):
    r = lauf(ziele=[Z, {"ort": "Tretenhofstraße 76, Seelbach"}], speichern=True)
    assert r["etappen"][0]["nach"] == "Tretenhofstraße 76" and r["name"] == "Berlin – Tretenhofstraße 76"
    assert r["ziele"][1]["gefunden"] == "76, Tretenhofstraße, Seelbach"   # zum Nachprüfen
    assert trips.get("olaf", r["tour"]["id"])["stops"][1]["name"] == "Tretenhofstraße 76, Seelbach"


def test_nicht_gefunden(ta, monkeypatch):
    _, unklar = _orte(monkeypatch)
    assert unklar == [{"ziel": 1, "ort": "X", "grund": "nicht gefunden", "treffer": []}]


# ---------------------------------------------------------------- Rechnen
def test_rueckfrage_plant_und_speichert_nicht(ta, monkeypatch):
    monkeypatch.setattr(planner, "plan", lambda *a, **kw: pytest.fail("geplant trotz Rückfrage"))
    r = lauf(ziele=[Z, {"ort": "Neustadt"}], speichern=True)
    assert r["stand"] == "rueckfrage" and [u["ziel"] for u in r["unklar"]] == [2] and trips.list_("olaf") == []


def test_fertig_und_gespeichert(ta):
    r = lauf(name="T", meiden={"maut": True}, speichern=True)
    t = trips.get("olaf", r["tour"]["id"])
    assert r["stand"] == "fertig" and r["tour"]["link"] == f"/?tour={t['id']}" and t["name"] == "T"
    assert t["plan"]["toll"] is True and t["plan"]["ferry"] is False and t["avoid"]["toll"] is True
    assert [p["name"] for p in t["plan"]["pts"]] == [z["name"] for z in r["ziele"]]
    assert [p["stop"] for p in t["plan"]["pts"]] == [False, True, False]
    assert [(e["von"], e["nach"]) for e in r["etappen"]] == [("Berlin", "Schwarzwälder Hof"), ("Schwarzwälder Hof", "Castellane")]
    assert (r["km"], r["minuten"], r["maut"], r["faehre"]) == (1000.0, 600, True, False)
    assert any("Standardmaße" in h for h in r["hinweise"]) and "gpx" not in r


def test_was_beim_planer_ankommt(ta, monkeypatch):
    seen = {}

    def plan(points, app, mode, vehicle, name, zones, nights, avoid):
        seen.update(points=points, app=app, mode=mode, nights=nights, avoid=avoid)
        return fake_plan(points, app)
    monkeypatch.setattr(planner, "plan", plan)
    ziele = [{**DREI[0], "nacht": True}, *DREI[1:]]
    r = lauf(ziele=ziele, tageslimit={"stunden": 6, "km": 500}, nachtplatz={"sterne_min": 5}, meiden={"autobahn": True, "faehren": True})
    assert r["stand"] == "fertig" and seen["app"] == "tourakel" and seen["mode"] == "noway"
    assert seen["nights"] == {"hours": 6, "km": 500, "stars": 5} and seen["avoid"] == {"toll": False, "ferry": True}
    assert [bool(p.get("stop")) for p in seen["points"]] == [False, True, False]   # Nacht am Start zählt nicht


def test_nachtplaetze_und_sterne_hinweis(ta, monkeypatch):
    opt = {"name": "Platz", "lat": 1.0, "lon": 2.0, "kind": "camp_site", "off_km": 1.2, "fits": "ok", "flags": {"stars": "5"}}
    items = [{"stage": 1, "day": 1, "at_km": 480.0, "options": [opt]}, {"stage": 2, "day": 1, "at_km": 490.0, "options": []}]
    monkeypatch.setattr(planner, "plan", lambda *a, **kw: {**fake_plan(*a, **kw), "night_hints": {"items": items}})
    r = lauf(tageslimit={"km": 500}, nachtplatz={"sterne_min": 4})
    assert r["nachtplaetze"][0] == {"etappe": 1, "tag": 1, "nach_km": 480.0, "vorschlaege": [
        {"name": "Platz", "lat": 1.0, "lon": 2.0, "art": "Campingplatz", "sterne": 5, "umweg_km": 1.2, "passt": "ja"}]}
    assert any("Etappe 2" in h and "4 Sternen" in h for h in r["hinweise"]) and not any("Etappe 1" in h for h in r["hinweise"])


def test_ohne_speichern_keine_tour(ta):
    r = lauf()
    assert r["stand"] == "fertig" and "tour" not in r and trips.list_("olaf") == []


def test_volles_konto_liefert_ergebnis(ta, monkeypatch):
    monkeypatch.setattr(quota, "TRIPS", 0)
    r = lauf(speichern=True)
    assert r["stand"] == "fertig" and "tour" not in r and any("Touren" in h for h in r["hinweise"])


def test_zu_lange_etappe_gibt_hinweis(ta, monkeypatch):
    monkeypatch.setattr(planner, "plan", lambda *a, **kw: {**fake_plan(*a, **kw), "too_long": True,
                                                            "stages": [{"km": 1100.0, "min": 700}, {"km": 5.0, "min": 9}]})
    hinweise = lauf()["hinweise"]
    assert any("Etappe 1" in h and "1000 km" in h for h in hinweise) and not any("Etappe 2 ist" in h for h in hinweise)


# ---------------------------------------------------------------- Störungen
def test_ortssuche_ausgelastet(ta, monkeypatch):
    n = []

    def geo(q):
        n.append(q)
        if len(n) <= 2:
            raise planner.GeoBusy("voll")
        return ORTE[q]
    monkeypatch.setattr(planner, "geocode", geo)
    assert lauf()["stand"] == "fertig"


def test_ortssuche_dauerhaft_ausgelastet_oder_weg(ta, monkeypatch):
    def geo(q):
        raise exc
    monkeypatch.setattr(planner, "geocode", geo)
    exc = planner.GeoBusy("ausgelastet")
    r = lauf()
    assert r["stand"] == "fehler" and "Ortssuche" in r["fehler"]
    exc = planner.PlanError("Die Ortssuche ist gerade nicht erreichbar – Punkt bitte auf der Karte setzen.")
    r = lauf()
    assert r["stand"] == "fehler" and "Ortssuche" in r["fehler"] and "Karte" not in r["fehler"]


def test_absturz_haelt_die_schlange_nicht_auf(ta, monkeypatch):
    def kaputt(*a, **kw):
        raise RuntimeError("geheimes Detail")
    monkeypatch.setattr(planner, "plan", kaputt)
    r = lauf()
    assert r["stand"] == "fehler" and "geheimes" not in str(r)
    monkeypatch.setattr(planner, "plan", fake_plan)
    assert lauf()["stand"] == "fertig"


def test_konto_waehrenddessen_gesperrt(ta, monkeypatch):
    def plan(*a, **kw):
        data = auth.read_disk()
        data["olaf"]["locked"] = True
        auth.save_users(data)
        return fake_plan(*a, **kw)
    monkeypatch.setattr(planner, "plan", plan)
    assert lauf(speichern=True)["stand"] == "fehler" and trips.list_("olaf") == []


def test_fremder_auftrag(ta):
    aid = ta.neu("olaf", {"ziele": DREI})
    assert ta.stand("bofh", aid) is None and ta.stand("olaf", "gibtsnicht") is None
    warte("olaf", aid)


# ---------------------------------------------------------------- Grenzen
def test_hoechstens_zwei_offene(ta, monkeypatch):
    frei = threading.Event()
    monkeypatch.setattr(planner, "plan", lambda *a, **kw: frei.wait(5) and fake_plan(*a, **kw))
    ids = [ta.neu("olaf", {"ziele": DREI}) for _ in range(2)]
    with pytest.raises(ta.Voll) as e:
        ta.neu("olaf", {"ziele": DREI})
    assert e.value.retry > 0
    other = ta.neu("bofh", {"ziele": DREI})
    frei.set()
    assert {warte("olaf", i)["stand"] for i in ids} == {"fertig"} and warte("bofh", other)["stand"] == "fertig"


def test_je_stunde_und_tag(ta, monkeypatch):
    uhr = [1_000_000.0]
    monkeypatch.setattr(ta, "jetzt", lambda: uhr[0])
    for n in range(50):
        if n and n % 10 == 0:
            with pytest.raises(ta.Voll) as e:
                ta.neu("olaf", {"ziele": DREI})
            assert 0 < e.value.retry <= 3600
            uhr[0] += 3601
        lauf()
    uhr[0] += 3601
    with pytest.raises(ta.Voll) as e:
        ta.neu("olaf", {"ziele": DREI})
    assert 3600 < e.value.retry <= 86400
    uhr[0] += 86400
    assert lauf()["stand"] == "fertig"


def test_ungueltige_zaehlen_nicht(ta):
    for _ in range(12):
        with pytest.raises(ta.AuftragError):
            ta.neu("olaf", {"ziele": []})
    assert lauf()["stand"] == "fertig"


def test_ergebnis_nach_einer_stunde_weg(ta, monkeypatch):
    aid = ta.neu("olaf", {"ziele": DREI})
    warte("olaf", aid)
    monkeypatch.setattr(ta, "jetzt", lambda: time.time() + 3601)
    assert ta.stand("olaf", aid) is None


# ---------------------------------------------------------------- Befunde aus der Prüfung des Branches
def test_konto_geloescht_hinterlaesst_keinen_verbrauch(ta, monkeypatch):
    def plan(*a, **kw):
        data = auth.read_disk()
        del data["olaf"]
        auth.save_users(data)
        return fake_plan(*a, **kw)
    gezaehlt = []
    monkeypatch.setattr(planner, "plan", plan)
    monkeypatch.setattr(ta.usage, "add", lambda *a, **kw: gezaehlt.append(a))
    monkeypatch.setattr(ta.events, "log", lambda *a, **kw: gezaehlt.append(a))
    assert lauf()["stand"] == "fehler" and gezaehlt == []


def test_ergebnis_verschwindet_auch_ohne_weitere_aufrufe(ta, monkeypatch):
    aid = ta.neu("olaf", {"ziele": DREI})
    warte("olaf", aid)
    monkeypatch.setattr(ta, "AUFRAEUMEN_S", 0.01)
    ta._schlange.put(None)   # wartender Thread liest die kurze Pause neu ein
    time.sleep(0.05)
    assert aid in ta._auftraege
    monkeypatch.setattr(ta, "jetzt", lambda: time.time() + 3601)
    time.sleep(0.2)
    assert aid not in ta._auftraege


@pytest.mark.parametrize("hints, limit, text", [
    (None, {"nachtplatz": {"sterne_min": 4}}, "nicht geklappt"),
    ({"items": [{"stage": 1, "day": 1, "at_km": 9.0, "options": [], "data": False}]}, {"nachtplatz": {"sterne_min": 4}}, "keine Daten"),
    ({"items": [{"stage": 1, "day": 1, "at_km": 9.0, "options": [], "data": True}]}, {}, "keinen passenden Platz")])
def test_hinweis_warum_keine_nachtplaetze(ta, monkeypatch, hints, limit, text):
    monkeypatch.setattr(planner, "plan", lambda *a, **kw: {**fake_plan(*a, **kw), "night_hints": hints})
    h = [x for x in lauf(tageslimit={"km": 500}, **limit)["hinweise"] if "lätze" in x or "Platz" in x]
    assert len(h) == 1 and text in h[0]


# ---------------------------------------------------------------- Startdatum und Naechte
def _tag(n):
    import datetime as dt
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


@pytest.mark.parametrize("body", [
    {"start": "14.05.2027"}, {"start": "2027-02-30"}, {"start": 20270514}, {"start": _tag(-1)}, {"start": _tag(1200)}, {"start": "20270514"},
    {"ziele": [Z, {"ort": "Seelbach", "naechte": 0}, Z]}, {"ziele": [Z, {"ort": "Seelbach", "naechte": 31}, Z]},
    {"ziele": [Z, {"ort": "Seelbach", "naechte": 1.5}, Z]}, {"ziele": [Z, {"ort": "Seelbach", "naechte": True}, Z]},
    {"ziele": [Z, {"ort": "Seelbach", "naechte": 2, "nacht": False}, Z]}])
def test_start_und_naechte_ungueltig(ta, body):
    with pytest.raises(ta.AuftragError):
        ta.pruefen("olaf", {"ziele": DREI, **body})


@pytest.mark.parametrize("body", [{"ende": _tag(9)}, {"start": _tag(9), "ende": _tag(8)}, {"start": _tag(9), "ende": "bald"}])
def test_ende_ungueltig(ta, body):
    with pytest.raises(ta.AuftragError, match="ende"):
        ta.pruefen("olaf", {"ziele": DREI, **body})


@pytest.mark.parametrize(("ende", "frei", "text"), [
    (14, 3, "3 Tage sind noch frei. Länger bleiben könnt ihr in Seelbach (1 Nacht)."), (12, 1, "1 Tag ist noch frei."),
    (11, 0, None), (10, -1, "Es fehlt 1 Tag")])
def test_freie_tage_bis_zum_ende(ta, ende, frei, text):
    r = lauf(ziele=[Z, {**DREI[1], "name": "Seelbach", "nacht": True}, DREI[2]], start=_tag(10), ende=_tag(ende), speichern=True)
    assert (r["ende"], r["freie_tage"]) == (_tag(ende), frei)
    treffer = [h for h in r["hinweise"] if "frei" in h or "fehl" in h]
    assert (text in treffer[0]) if text else not treffer
    assert trips.get("olaf", r["tour"]["id"])["plan"]["end"] == _tag(ende)


def test_freie_tage_ohne_zwischennacht(ta):
    r = lauf(ziele=[Z, DREI[2]], start=_tag(10), ende=_tag(12))
    assert r["freie_tage"] == 2 and any("Zwischenziel" in h for h in r["hinweise"])


def test_hinweis_auf_kurze_fahrtage(ta, monkeypatch):
    kurz = lambda *a, **k: {**fake_plan(*a, **k), "stages": [{"km": 500.0, "min": 300}, {"km": 180.4, "min": 120}]}   # noqa: E731
    monkeypatch.setattr(planner, "plan", kurz)
    assert "Fahrtage unter 300 km: Etappe 2 (180 km). Prüft, ob das so gewollt ist." in lauf()["hinweise"]


def test_start_darf_heute_sein(ta):
    assert ta.pruefen("olaf", {"ziele": DREI, "start": _tag(0)})["start"] == _tag(0)


def test_kalender_und_gespeicherte_naechte(ta):
    ziele = [Z, {**DREI[1], "nacht": True, "naechte": 3}, {"lat": 46.4, "lon": 6.9, "name": "See", "nacht": True}, DREI[2]]
    r = lauf(ziele=ziele, start=_tag(10), speichern=True)
    assert [(e["datum"], e["naechte"], e.get("weiter")) for e in r["etappen"]] == [
        (_tag(10), 3, _tag(13)), (_tag(13), 1, _tag(14)), (_tag(14), 0, None)]
    assert (r["start"], r["ankunft"]) == (_tag(10), _tag(14))
    plan = trips.get("olaf", r["tour"]["id"])["plan"]
    assert plan["start"] == _tag(10) and [p.get("nights") for p in plan["pts"]] == [None, 3, 1, None]


def test_ohne_start_kein_datum(ta):
    r = lauf(speichern=True)
    assert "start" not in r and "datum" not in r["etappen"][0] and r["etappen"][0]["naechte"] == 1
    assert "start" not in trips.get("olaf", r["tour"]["id"])["plan"]


def test_naechte_am_start_und_am_letzten_ziel_zaehlen_nicht(ta):
    r = lauf(ziele=[Z, DREI[1], {**DREI[2], "naechte": 4}], start=_tag(3))
    assert r["etappen"][-1]["naechte"] == 0 and any("letzten Ziel" in h for h in r["hinweise"])
    assert not any("letzten Ziel" in h for h in lauf()["hinweise"])


def test_zu_lange_etappe_zaehlt_im_kalender_als_ein_tag(ta, monkeypatch):
    hints = {"items": [{"stage": 1, "day": 1, "at_km": 400, "options": [], "data": True}]}
    monkeypatch.setattr(planner, "plan", lambda *a, **k: {**fake_plan(*a, **k), "night_hints": hints})
    assert any("Etappe 1" in h and "ein Tag" in h for h in lauf(tageslimit={"km": 400}, start=_tag(3))["hinweise"])
    assert not any("ein Tag" in h for h in lauf(tageslimit={"km": 400})["hinweise"])


# ---- 1.5.0: fester Termin („ankunft“)
def _fest(tag, naechte=5):
    return {"lat": 43.76, "lon": 6.26, "name": "Verdon", "naechte": naechte, "ankunft": _tag(tag)}


def test_fester_termin_zeigt_freie_tage_davor(ta):
    r = lauf(ziele=[Z, {**DREI[1], "name": "Seelbach"}, _fest(23), DREI[2]], start=_tag(10), ende=_tag(30), speichern=True)
    assert [(e["datum"], e.get("fest"), e.get("frei_davor"), e.get("weiter")) for e in r["etappen"]] == [
        (_tag(10), None, None, _tag(11)), (_tag(23), _tag(23), 12, _tag(28)), (_tag(28), None, None, None)]
    assert r["ankunft"] == _tag(28) and r["freie_tage"] == 2
    assert any(h.startswith("12 Tage sind noch frei bis zum festen Termin in Verdon") for h in r["hinweise"])
    assert any("nach dem letzten festen Termin" in h and "Seelbach" not in h for h in r["hinweise"])
    assert [z.get("ankunft") for z in r["ziele"]] == [None, None, _tag(23), None]
    assert [p.get("fix") for p in trips.get("olaf", r["tour"]["id"])["plan"]["pts"]] == [None, None, _tag(23), None]


def test_fester_termin_zu_spaet(ta):
    r = lauf(ziele=[Z, {**DREI[1], "naechte": 4}, _fest(12), DREI[2]], start=_tag(10))
    e = r["etappen"][1]
    assert (e["datum"], e["zu_spaet"], "frei_davor" in e) == (_tag(14), 2, False)
    assert any("2 Tage zu spät in Verdon" in h for h in r["hinweise"])


def test_fester_termin_und_fehlende_zwischennacht(ta, monkeypatch):
    hints = {"items": [{"stage": 1, "day": 1, "at_km": 400, "options": [], "data": True}]}
    monkeypatch.setattr(planner, "plan", lambda *a, **k: {**fake_plan(*a, **k), "night_hints": hints})
    r = lauf(ziele=[Z, _fest(13), DREI[2]], start=_tag(10), tageslimit={"km": 400})
    assert any("3 Tage sind noch frei" in h and "geht davon noch 1 Tag ab" in h for h in r["hinweise"])


@pytest.mark.parametrize(("ziel", "text"), [
    ({**DREI[2], "ankunft": _tag(12)}, "naechte"), (_fest(9), "vor dem Start"), ({**_fest(12), "ankunft": "bald"}, "ankunft")])
def test_fester_termin_ungueltig(ta, ziel, text):
    with pytest.raises(ta.AuftragError, match=text):
        ta.pruefen("olaf", {"ziele": [Z, ziel, DREI[2]], "start": _tag(10)})
