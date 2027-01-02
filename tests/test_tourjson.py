"""1.2.0: Tour als JSON sichern und öffnen – ein Format mit der Schnittstelle."""
import datetime as dt
import json

import pytest

import apikeys
import planner
import prefs
import tourauftrag
import tourjson
import trips
import web
from test_admin import ORIGIN, env, login  # noqa: F401 – Fixture
from test_api_v1 import bearer
from test_tourauftrag import ta, warte  # noqa: F401 – Fixture

TAG = (dt.date.today() + dt.timedelta(days=100)).isoformat()
ENDE = (dt.date.today() + dt.timedelta(days=110)).isoformat()


def stand(**kw):
    return {"v": 1, "mode": "fast", "nights": "6", "toll": True, "ferry": False, "countries": [{"cc": "CH", "name": "Schweiz"}],
            "start": TAG, "end": ENDE, "budget": {"personen": 2}, "pts": [
                {"lat": 52.5, "lon": 13.4, "name": "31, Ahornweg, Berlin, Deutschland"},
                {"lat": 51.0, "lon": 12.0, "name": "Pause, mit Blick", "custom": True, "stay": 45, "mode": "noway"},
                {"lat": 50.5, "lon": 11.5, "auto": "short"},
                {"lat": 48.3, "lon": 7.94, "name": "Schwarzwälder Hof, Seelbach", "stop": True, "nights": 3, "charge": "30 EUR", "mode": "fast"},
                {"lat": 43.846, "lon": 6.512}], **kw}


def test_export_aufbau():
    a = tourjson.als_auftrag("Sommer", stand(), "Womo")
    assert a == {"name": "Sommer", "start": TAG, "ende": ENDE, "fahrzeug": "Womo", "ziele": [
        {"name": "Ahornweg 31", "lat": 52.5, "lon": 13.4},
        {"name": "Pause, mit Blick", "lat": 51.0, "lon": 12.0, "aufenthalt": 45, "autobahn": False},
        {"name": "Schwarzwälder Hof", "lat": 48.3, "lon": 7.94, "naechte": 3},
        {"name": "Punkt 4", "lat": 43.846, "lon": 6.512}],
        "tageslimit": {"stunden": 6, "km": 600}, "meiden": {"maut": True, "faehren": False, "autobahn": False, "laender": ["CH"]}}


def test_rundreise_aendert_nichts(ta):  # noqa: F811
    a = tourjson.als_auftrag("Sommer", stand(), "Womo")
    r = tourjson.oeffnen("olaf", json.loads(json.dumps(a)))
    assert r["stand"] == "fertig" and r["name"] == "Sommer" and r["fahrzeug"] == "Womo" and r["hinweise"] == []
    assert tourjson.als_auftrag(r["name"], r["planer"], r["fahrzeug"]) == a
    assert trips.list_("olaf") == []   # Öffnen speichert nichts


@pytest.mark.parametrize("st", [None, [], {}, {"pts": None}, {"pts": []}, {"pts": [{"lat": 1, "lon": 2}]}, {"pts": ["a", "b"]},
                                {"pts": [{"lat": float("nan"), "lon": 1}, {"lat": 1, "lon": 1}]}, {"pts": [{"lat": 1}, {"lat": 1, "lon": 1}]}])
def test_export_unbrauchbarer_stand(st):
    with pytest.raises(tourauftrag.AuftragError):
        tourjson.als_auftrag("x", st)


def test_export_ist_immer_ein_gueltiger_auftrag(ta):  # noqa: F811
    """Krumme Werte im Planer-Stand dürfen keine Datei ergeben, die sich nicht wieder öffnen lässt."""
    pts = [{"lat": 1, "lon": 2, "stop": True, "nights": 5, "mode": "noway"}, {"lat": 1, "lon": 2, "stop": True, "nights": 0, "stay": 20, "name": "x" * 300},
           {"lat": 1, "lon": 2, "stay": 9999, "nights": True, "mode": 7}, {"lat": 1, "lon": 2, "name": " , "}]
    a = tourjson.als_auftrag(" " * 5 + "n" * 200, {"pts": pts, "nights": "0", "start": "quatsch", "end": ENDE, "mode": "noway", "countries": ["XX", None]})
    tourauftrag.pruefen("olaf", a)
    assert "tageslimit" not in a and "start" not in a and "ende" not in a and a["ziele"][1]["naechte"] == 1


def test_oeffnen_orte_und_hinweise(ta):  # noqa: F811
    r = tourjson.oeffnen("olaf", {"ziele": [{"ort": "Berlin"}, {"lat": 48, "lon": 8, "name": "A, B"}], "start": "2020-05-01", "ende": "2020-05-09",
                                  "fahrzeug": "Gibt es hier nicht", "tageslimit": {"km": 450}, "nachtplatz": {"sterne_min": 4}})
    p = r["planer"]
    assert "start" not in p and "end" not in p and p["nights"] == "4" and r["fahrzeug"] == "Gibt es hier nicht"
    assert [(x["name"], x.get("custom")) for x in p["pts"]] == [("Berlin", None), ("A, B", True)] and "gefunden" not in p["pts"][0]
    assert len(r["hinweise"]) == 3 and "Vergangenheit" in r["hinweise"][0] and "4 h / 400 km" in r["hinweise"][1]


def test_oeffnen_unklarer_ort(ta):  # noqa: F811
    r = tourjson.oeffnen("olaf", {"ziele": [{"ort": "Berlin"}, {"ort": "Neustadt"}]})
    assert r["stand"] == "rueckfrage" and r["unklar"][0]["ziel"] == 2 and "planer" not in r


@pytest.mark.parametrize("ziel", [{"aufenthalt": 0}, {"aufenthalt": 1441}, {"aufenthalt": True}, {"aufenthalt": 30, "naechte": 1}, {"autobahn": "nein"}])
def test_neue_felder_streng(ta, ziel):  # noqa: F811
    with pytest.raises(tourauftrag.AuftragError, match="Ziel 2"):
        ta.pruefen("olaf", {"ziele": [{"ort": "A1"}, {"ort": "B1", **ziel}, {"ort": "C1"}]})


@pytest.mark.parametrize("v", ["CH", [1], ["XX"], [["CH"]], {"CH": True}])
def test_laender_streng(ta, v):  # noqa: F811
    with pytest.raises(tourauftrag.AuftragError, match="laender"):
        ta.pruefen("olaf", {"ziele": [{"ort": "A1"}, {"ort": "B1"}], "meiden": {"laender": v}})


def test_am_rand_nur_hinweis(ta):  # noqa: F811
    a = ta.pruefen("olaf", {"ziele": [{"ort": "A1", "autobahn": False}, {"ort": "B1", "aufenthalt": 30, "autobahn": False}]})
    assert "mode" not in a["ziele"][0] and a["ziele"][1]["mode"] == "noway" and any("Aufenthalt" in h for h in a["hinweise"])


@pytest.fixture
def v1(env, ta):  # noqa: F811
    env.headers.update(bearer(apikeys.create("olaf", "a")["key"]))
    return env


def test_auftrag_speichern_und_wieder_holen(v1, monkeypatch):
    """Schicken, speichern, holen: Der Planer bekommt alle neuen Felder, und die Datei gleicht dem Auftrag."""
    prefs.put("olaf", {"profiles": {"active": "Klein", "profiles": {"Klein": {"height": 2.5}, "Womo": {"height": 3.1}}, "at": 1}})
    import test_tourauftrag as t
    gesehen = {}
    monkeypatch.setattr(planner, "plan", lambda pts, app, mode, veh, name, zones, nights, avoid: gesehen.update(pts=pts, avoid=avoid) or t.fake_plan(pts, app))
    a = tourjson.als_auftrag("Sommer", stand(), "Womo")
    e = warte("olaf", tourauftrag.neu("olaf", {**a, "speichern": True}))
    assert e["stand"] == "fertig", e
    assert gesehen["pts"][1]["stay"] == 45 and gesehen["pts"][1]["mode"] == "noway" and gesehen["avoid"]["countries"] == ["CH"]
    r = v1.get(f"/api/v1/touren/{e['tour']['id']}")
    b = r.json()
    assert r.status_code == 200 and b.pop("ziele")[1] == {**a["ziele"][1], "name": "Pause"}   # Namen kuerzt die Schnittstelle vor dem Komma
    a.pop("ziele")
    assert b == a


def test_fremde_und_unbekannte_tour_404(v1):
    t = trips.save("bofh", {"name": "G", "stops": [{"lat": 1, "lon": 2}, {"lat": 3, "lon": 4}]})
    for tid in (t["id"], "0" * 12, "x", "..%2f..%2fusers"):
        assert v1.get(f"/api/v1/touren/{tid}").status_code == 404


def test_alte_reise_ohne_planer_stand(v1):
    t = trips.save("olaf", {"name": "Alt", "mode": "noway", "avoid": {"ferry": True}, "note": "geheim",
                            "stops": [{"lat": 1, "lon": 2, "name": "A"}, {"lat": 3, "lon": 4, "name": "B", "stop": True}, {"lat": 5, "lon": 6, "name": "C"}]})
    r = v1.get(f"/api/v1/touren/{t['id']}")
    assert r.json()["meiden"] == {"maut": False, "faehren": True, "autobahn": True} and r.json()["ziele"][1]["naechte"] == 1
    assert "geheim" not in r.text and "fahrzeug" not in r.json()


def test_webseite(env, ta, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web, "_geo_hits", {})   # Suchbremse: andere Tests haben für „olaf“ schon gesucht
    assert env.post("/api/tour-json", json={}, headers=ORIGIN).status_code in (401, 403)
    h = login(env, "olaf")
    r = env.post("/api/tour-json", json={"name": "S", "fahrzeug": "Womo", "planer": stand()}, headers=h)
    assert r.status_code == 200 and r.json()["fahrzeug"] == "Womo"
    o = env.post("/api/tour-json/oeffnen", content=b"\xef\xbb\xbf" + r.content, headers=h)   # Windows-Editoren setzen ein BOM davor
    assert o.status_code == 200 and o.json()["planer"]["pts"][1]["stay"] == 45
    for pfad in ("/api/tour-json", "/api/tour-json/oeffnen"):
        assert env.post(pfad, content=b"{kaputt", headers=h).status_code == 400
        assert env.post(pfad, content=b" " * 65_537, headers=h).status_code == 413
        assert env.post(pfad, json=[1], headers=h).status_code in (400, 422)
        assert env.post(pfad, json={}, headers=h).status_code == 422
    monkeypatch.setattr(planner, "geocode", lambda q: (_ for _ in ()).throw(planner.PlanError("weg")))
    assert env.post("/api/tour-json/oeffnen", json={"ziele": [{"ort": "Rom"}, {"ort": "Bern"}]}, headers=h).status_code == 424
    import tourakel_routes
    assert not tourakel_routes._oeffnet
    tourakel_routes._oeffnet.add("olaf")
    assert env.post("/api/tour-json/oeffnen", content=r.content, headers=h).status_code == 429
    tourakel_routes._oeffnet.clear()


def test_fester_termin_hin_und_zurueck(ta):  # noqa: F811
    st = stand()
    st["pts"][3]["fix"] = ENDE
    a = tourjson.als_auftrag("Sommer", st)
    assert a["ziele"][2]["ankunft"] == ENDE
    assert tourjson.oeffnen("olaf", json.loads(json.dumps(a)))["planer"]["pts"][2]["fix"] == ENDE
    st["pts"][3]["fix"] = "2020-05-30"   # vor dem Start: nicht mitgeben
    assert "ankunft" not in tourjson.als_auftrag("Sommer", st)["ziele"][2]


def test_alter_fester_termin_faellt_beim_oeffnen_weg(ta):  # noqa: F811
    a = tourjson.als_auftrag("Sommer", stand(start=None))
    a["ziele"][2]["ankunft"] = "2020-05-30"
    assert "fix" not in tourjson.oeffnen("olaf", a)["planer"]["pts"][2]
