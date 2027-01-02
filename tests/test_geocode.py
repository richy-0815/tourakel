"""Ortssuche (seit v0.10.1): ganz Europa finden, Planungsgebiet bevorzugt, Treffer ausserhalb gekennzeichnet."""
import planner


class FakeResp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def _hit(name, lat, lon, cc):
    return {"display_name": name, "lat": str(lat), "lon": str(lon), "address": {"country_code": cc}}


def test_finds_poland_marks_outside(monkeypatch):
    seen = {}

    def fake_get(url, params=None, **kw):
        seen.update(params)
        return FakeResp([_hit("Castellane, France", 43.85, 6.51, "fr"), _hit("Kołobrzeg, Polska", 54.18, 15.58, "pl")])

    monkeypatch.setattr(planner.httpx, "get", fake_get)
    planner._geo_cache.clear()
    res = planner.geocode("Kolberg Hafen")
    assert [r["in_area"] for r in res] == [True, False]
    assert res[1]["name"].startswith("Kołobrzeg")
    assert "countrycodes" not in seen               # nicht mehr auf das Planungsgebiet beschraenkt
    assert seen.get("viewbox") and seen.get("bounded") in (None, 0, "0")   # Gebiet nur bevorzugt
    assert seen.get("addressdetails") in (1, "1")


def test_wichtigkeit_der_treffer(monkeypatch):
    hits = [{**_hit("Berlin", 52.5, 13.4, "de"), "importance": 0.85}, _hit("Berlin", 54.0, 10.4, "de")]
    monkeypatch.setattr(planner.httpx, "get", lambda *a, **kw: FakeResp(hits))
    planner._geo_cache.clear()
    assert [r["importance"] for r in planner.geocode("Berlin Wichtigkeit")] == [0.85, 0.0]


def test_bremse_liegt_in_web():
    import main
    import web
    assert main._geo_hits is web._geo_hits and main._geo_throttled is web.geo_throttled


def _amt(name, lat, lon, art, rang, kasten, imp=0.5, cc="fr"):
    return {**_hit(name, lat, lon, cc), "addresstype": art, "place_rank": rang, "importance": imp, "boundingbox": [str(x) for x in kasten]}


def _gebiete(monkeypatch, q, *hits):
    monkeypatch.setattr(planner.httpx, "get", lambda *a, **kw: FakeResp(list(hits)))
    planner._geo_last[0] = 0.0
    return [h["gebiet"] for h in planner.geocode(q)]


CASTELLANE = _amt("Castellane, Alpes-de-Haute-Provence, 04120, Frankreich", 43.846, 6.513, "town", 16, (43.75, 43.93, 6.42, 6.60), 0.532)
KREIS = _amt("Castellane, Alpes-de-Haute-Provence, Frankreich", 44.029, 6.524, "municipality", 14, (43.66, 44.40, 6.20, 6.95), 0.498)


def test_gebiet_um_den_gleichnamigen_ort_ist_markiert(monkeypatch):
    """1.0.1: „Castellane, Frankreich“ liefert Stadt und Arrondissement – egal in welcher Reihenfolge."""
    assert _gebiete(monkeypatch, "Castellane eins", CASTELLANE, KREIS) == [False, True]
    assert _gebiete(monkeypatch, "Castellane zwei", KREIS, CASTELLANE) == [True, False]


def test_echte_namensvettern_sind_kein_gebiet(monkeypatch):
    fern = _amt("Castellane, Anderswo, Frankreich", 48.0, 2.0, "municipality", 14, (47.9, 48.1, 1.9, 2.1))
    anders = {**KREIS, "display_name": "Verdon, Alpes-de-Haute-Provence, Frankreich"}
    stadt = _amt("Neustadt, Hessen", 50.88, 9.09, "city", 12, (50.7, 51.0, 9.0, 9.2))
    viertel = _amt("Neustadt, Neustadt, Hessen", 50.88, 9.09, "suburb", 19, (50.87, 50.89, 9.08, 9.10))
    assert _gebiete(monkeypatch, "C fern", CASTELLANE, fern) == [False, False]
    assert _gebiete(monkeypatch, "C anders", CASTELLANE, anders) == [False, False]
    assert _gebiete(monkeypatch, "N viertel", stadt, viertel) == [False, False]
    assert _gebiete(monkeypatch, "Nur Gebiet", KREIS) == [False]
