"""Analyse zur Tour speichern (0.28.1): ablegen, laden, Kennzeichen in der Liste, mit der Tour loeschen, nur eigene."""
from test_api_trips import STOPS, basic, client  # noqa: F401  (Fixture client)

H = "0123456789abcdef0123456789abcdef"
RES = {"trip": True, "stages": [{"stats": {"km": 12.5}, "segments": []}], "missing": []}


def _tour(client):  # noqa: F811 – Fixture (Import oben)
    r = client.post("/api/tours", json={"name": "Test", "stops": STOPS, "plan": {"v": 1, "pts": STOPS}}, headers=basic("richy"))
    assert r.status_code == 200, r.text
    return r.json()["trip"]["id"]


def test_save_load_list_delete(client):  # noqa: F811 – Fixture (Import oben)
    tid = _tour(client)
    r = client.get(f"/api/trips/{tid}/analysis", headers=basic("richy"))   # eigene Tour ohne Analyse: null statt 404
    assert r.status_code == 200 and r.json() is None
    r = client.put(f"/api/trips/{tid}/analysis", json={"gpx_hash": H, "result": RES}, headers=basic("richy"))
    assert r.status_code == 200 and r.json()["saved"]
    a = client.get(f"/api/trips/{tid}/analysis", headers=basic("richy")).json()
    assert a["gpx_hash"] == H and a["result"] == RES and a["saved"]
    lst = client.get("/api/trips", headers=basic("richy")).json()
    assert len(lst) == 1 and lst[0]["analysis"]                 # Analyse-Datei zaehlt nicht als eigene Tour
    assert client.delete(f"/api/trips/{tid}", headers=basic("richy")).status_code == 204
    assert client.get(f"/api/trips/{tid}/analysis", headers=basic("richy")).status_code == 404


ROUTE = {"gpx": "<gpx/>", "km": 12.5, "maps": 1000}


def test_route_speichern_laden_kopieren_loeschen(client, monkeypatch):  # noqa: F811 – Fixture (Import oben)
    import streckenwahl
    import trips
    tid, url = _tour(client), "/api/trips/{}/route"
    r = client.get(url.format(tid), headers=basic("richy"))
    assert r.status_code == 200 and r.json() is None
    monkeypatch.setattr(streckenwahl, "karte", lambda: 1000)
    assert client.put(url.format(tid), json={"key": H, "plan": ROUTE}, headers=basic("richy")).status_code == 200
    a = client.get(url.format(tid), headers=basic("richy")).json()
    assert a["key"] == H and a["plan"] == ROUTE and a["saved"] and a["newer_maps"] is False
    monkeypatch.setattr(streckenwahl, "karte", lambda: 2000)
    assert client.get(url.format(tid), headers=basic("richy")).json()["newer_maps"] is True
    assert len(client.get("/api/trips", headers=basic("richy")).json()) == 1   # Route zaehlt nicht als eigene Tour
    neu = trips.copy("richy", tid)["id"]
    assert client.get(url.format(neu), headers=basic("richy")).json()["plan"] == ROUTE
    pfad = trips._rpath("richy", tid)
    assert client.delete(f"/api/trips/{tid}", headers=basic("richy")).status_code == 204
    assert not trips.os.path.exists(pfad)
    with open(trips._rpath("richy", neu), "wb") as f:
        f.write(b"kaputt")
    assert client.get(url.format(neu), headers=basic("richy")).json() is None


def test_route_nur_eigene_und_gueltig(client):  # noqa: F811 – Fixture (Import oben)
    url = f"/api/trips/{_tour(client)}/route"
    assert client.put(url, json={"key": H, "plan": ROUTE}, headers=basic("olaf")).status_code == 404
    assert client.get(url, headers=basic("olaf")).status_code == 404
    for falsch in ({"key": "kaputt", "plan": ROUTE}, {"key": H, "plan": {}}, {"key": H, "plan": []}):
        assert client.put(url, json=falsch, headers=basic("richy")).status_code == 422


def test_only_own_and_valid(client):  # noqa: F811 – Fixture (Import oben)
    tid = _tour(client)
    assert client.put(f"/api/trips/{tid}/analysis", json={"gpx_hash": H, "result": RES}, headers=basic("olaf")).status_code == 404
    assert client.get(f"/api/trips/{tid}/analysis", headers=basic("olaf")).status_code == 404
    assert client.put(f"/api/trips/{tid}/analysis", json={"gpx_hash": "kaputt", "result": RES}, headers=basic("richy")).status_code == 422
    assert client.put(f"/api/trips/{tid}/analysis", json={"gpx_hash": H, "result": []}, headers=basic("richy")).status_code == 422
