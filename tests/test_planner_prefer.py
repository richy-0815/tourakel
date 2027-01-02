# ruff: noqa: F811 – die Fixtures aus test_planner_variants heissen in den Tests wie importiert
"""Route bevorzugen (0.70.0, Ticket #85 Stufe 3): vor dem Planen je Abschnitt die passende Strecke waehlen und mit
automatischen Zwischenpunkten festhalten. Attrappe und Punkte wie in test_planner_variants."""
import pytest

import planner
import sprit
import streckenwahl
from test_planner_variants import S, Z, flach, valhalla  # noqa: F401 – Fixtures


@pytest.fixture(autouse=True)
def frisch():
    streckenwahl.clear()


def test_standard_aendert_nichts(valhalla):
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="std")
    assert pts == [S, Z] and notes == [] and valhalla == []


def test_kuerzeste_setzt_automatische_zwischenpunkte_und_merkt_sie(valhalla):
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="short")
    auto = [p for p in pts if p.get("auto")]
    assert pts[0] == S and pts[-1] == Z and auto and all(p["auto"] == "short" and p["stop"] is False for p in auto)
    assert all(p["name"] == "Kürzeste (automatisch)" for p in auto)
    assert len(notes) == 1 and notes[0].startswith("Kürzeste für Start → Ziel")
    # gerade Linie (use_distance) ist kuerzer als der Bogen der Planung
    assert planner.plan(pts, "tourakel", "fast", {})["km"] < planner.plan([S, Z], "tourakel", "fast", {})["km"]
    n = len(valhalla)
    again, _ = planner.apply_prefer(pts, {}, "fast", prefer="short")   # alte auto-Punkte raus, gemerkte rein
    assert again == pts and len(valhalla) == n


def test_zurueck_auf_standard_entfernt_die_automatischen(valhalla):
    pts, _ = planner.apply_prefer([S, Z], {}, "fast", prefer="short")
    back, notes = planner.apply_prefer(pts, {}, "fast", prefer="std")
    assert back == [S, Z] and notes == []


def test_schnellste_nimmt_die_schnellere_alternative(valhalla, monkeypatch):
    """Ist die Alternative ueber Norden nachgebaut schneller als die Planung, wird sie genommen."""
    nachbau = planner._rebuild
    monkeypatch.setattr(planner, "_rebuild", lambda cand, *a: (lambda r: r and (r[0], r[1], 30, r[3]))(nachbau(cand, *a)))
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="fast")
    assert any(p.get("auto") == "fast" for p in pts) and notes[0].startswith("Schnellste für Start → Ziel: über A 2")


def test_schnellste_rechnet_nur_was_gewinnen_kann(valhalla, monkeypatch):
    """0.93.1: keine kürzeste Strecke, keine Gegenvariante ohne Autobahn, kein Hinweg, keine Höhen."""
    monkeypatch.setattr(sprit, "ascents", lambda shapes: pytest.fail("Höhen braucht „Schnellste“ nicht"))
    drei = [S, {"lat": 48.0, "lon": 10.5, "name": "Nacht", "stop": True}, Z]
    planner.apply_prefer(drei, {}, "fast", prefer="fast")
    opts = [c["costing_options"][c["costing"]] for c in valhalla]
    assert not any(o.get("use_distance") or o["use_highways"] == 0.0 for o in opts)
    assert not any(c.get("exclude_polygons") for c in valhalla)
    schnell = len(valhalla)
    planner._section_variants(drei, 1, 2, {}, "fast", None, None, rest=True, prefer="short")   # ebenfalls ohne Höhen
    valhalla.clear()
    monkeypatch.setattr(sprit, "ascents", lambda shapes: [0] * len(shapes))
    for a, b in ((0, 1), (1, 2)):
        planner._section_variants(drei, a, b, {}, "fast", None, None, rest=True)
    assert schnell < len(valhalla) / 2


def test_langsamere_alternativen_werden_nicht_nachgebaut(valhalla, monkeypatch):
    monkeypatch.setattr(planner, "PREFER_SLACK", -0.5)
    monkeypatch.setattr(planner, "_rebuild", lambda *a: pytest.fail("lohnt nicht"))
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="fast")
    assert pts == [S, Z] and "schon die schnellste" in notes[0]


def test_ist_die_planung_schon_passend_bleibt_alles(valhalla, monkeypatch):
    nur = [{"id": "aktuell", "label": "Aktuelle Planung", "km": 10, "minutes": 10, "liters": 1.0, "eur": 2, "apply": None, "tags": []}]
    monkeypatch.setattr(planner, "_section_variants", lambda *a, **k: nur)
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="short")
    assert pts == [S, Z] and notes == ["Start → Ziel: die Planung ist schon die kürzeste Strecke"]


def test_eigene_einstellung_je_abschnitt_geht_vor(valhalla):
    mid = {"lat": 48.0, "lon": 11.0, "name": "Mitte", "stop": True}
    heim = {**S, "name": "Heim", "prefer": "short"}   # nur der Rueckweg
    pts, notes = planner.apply_prefer([S, mid, heim], {}, "fast", prefer="std")
    k = pts.index(mid)
    assert pts[:k + 1] == [S, mid] and any(p.get("auto") for p in pts[k + 1:])
    assert len(notes) == 1 and "Mitte → Heim" in notes[0]
    assert planner.leg_prefers(pts, "std") == ["std"] + ["short"] * (len(pts) - 2)


def test_spritsparend_ohne_hoehendaten_plant_wie_standard(valhalla, monkeypatch):

    def kaputt(shapes, step_km=0.25):
        raise OSError("keine Kachel")
    monkeypatch.setattr(sprit, "ascents", kaputt)
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="eco")
    assert pts == [S, Z] and "ließ sich nicht bestimmen" in notes[0]


def test_waehlt_nie_eine_variante_die_die_autobahn_umstellt():
    vs = [{"apply": None, "km": 10, "minutes": 10, "liters": 5.0, "eur": 9},
          {"apply": {"section": [0, 1], "mode": "noway"}, "km": 8, "minutes": 20, "liters": 3.0, "eur": 6},
          {"apply": {"section": [0, 1], "order": [{"lat": 1, "lon": 1, "heading": 0}]}, "km": 9, "minutes": 12, "liters": 4.6, "eur": 8}]
    assert planner._pick(vs, "short") is vs[2] and planner._pick(vs, "eco") is vs[2] and planner._pick(vs, "fast") is vs[0]


def test_tourakel_costing_kuerzeste_fuer_die_apps():
    assert planner._tourakel_costing({}, False, None, "short")[1]["use_distance"] == 1.0
    assert "use_distance" not in planner._tourakel_costing({}, False)[1]


def test_tourakel_costing_benachteiligt_schnelle_strassen_nicht():
    """1.1.2: mit Tempo 100 ging es statt ueber den Berliner Ring durch die Stadt (Valhallas speed_penalty_factor)."""
    for veh, art in (({"weight": 5.5, "trailer": True, "vmax": 100}, "truck"), ({"weight": 3.2, "vmax": 80}, "auto")):
        costing, o = planner._tourakel_costing(veh, False)
        assert costing == art and o["top_speed"] == veh["vmax"]   # Fahrzeit rechnet weiter mit dem echten Tempo
        assert o["speed_penalty_factor"] == 0.0 and o["use_highways"] == 0.5
    assert planner._tourakel_costing({}, True)[1]["use_highways"] == 0.0   # „ohne Autobahn“ bleibt


def test_punkt_mit_namensvorschlag_bleibt(valhalla):
    """1.1.2: ein per Kartenklick gesetzter Punkt („bei Nauen“) trug auto=True vom Namensvorschlag und flog raus."""
    via = {"lat": 48.1, "lon": 10.5, "name": "bei Nauen", "auto": True}
    nacht = {"lat": 48.1, "lon": 10.7, "name": "bei Werder", "auto": True, "stop": True}
    pts = [S, via, nacht, Z]
    for prefer in ("std", None):
        got, notes = planner.apply_prefer(pts, {}, "fast", prefer=prefer)
        assert [p["lat"] for p in got] == [p["lat"] for p in pts] and notes == []
    got, _ = planner.apply_prefer([S, via, {"lat": 48.0, "lon": 10.6, "auto": "short"}, Z], {}, "fast")
    assert [p.get("name") for p in got] == [S.get("name"), "bei Nauen", Z.get("name")]   # nur der gesetzte fliegt raus


def test_api_plan_gibt_punkte_und_hinweise_zurueck(monkeypatch, valhalla):
    from fastapi.testclient import TestClient
    import main
    monkeypatch.setattr(main.auth, "basic_user", lambda hdr, app: "olaf")
    h = {"user-agent": "okhttp/5", "authorization": "Basic eDp5"}
    tourakel = TestClient(main.app, base_url="https://tourakel.de")
    r = tourakel.post("/api/plan", json={"points": [S, Z], "vehicle": {}, "prefer": "short"}, headers=h).json()
    assert any(p.get("auto") == "short" for p in r["points"]) and r["prefer_notes"]
    r = tourakel.post("/api/plan", json={"points": [S, Z], "vehicle": {}}, headers=h).json()
    assert "points" not in r and "prefer_notes" not in r


def test_navi_route_kuerzeste(monkeypatch, valhalla):
    from fastapi.testclient import TestClient
    import main
    post = planner.httpx.post

    def mit_inhalt(*a, **k):   # die Navi-Route reicht Valhallas Antwort roh durch
        r = post(*a, **k)
        r.content = b"{}"
        return r
    monkeypatch.setattr(planner.httpx, "post", mit_inhalt)
    monkeypatch.setattr(main.auth, "basic_user", lambda hdr, app: "olaf")
    h = {"user-agent": "okhttp/5", "authorization": "Basic eDp5"}
    tourakel = TestClient(main.app, base_url="https://tourakel.de")
    body = {"locations": [{"lat": S["lat"], "lon": S["lon"]}, {"lat": Z["lat"], "lon": Z["lon"]}]}
    assert tourakel.post("/api/nav/route?pref=short", json=body, headers=h).status_code == 200
    assert valhalla[-1]["costing_options"][valhalla[-1]["costing"]]["use_distance"] == 1.0
    tourakel.post("/api/nav/route", json=body, headers=h)
    assert "use_distance" not in valhalla[-1]["costing_options"][valhalla[-1]["costing"]]


def test_werte_ueberall_gleich():
    """planner, trips und plantext.js muessen dieselben Werte kennen (Speichern, Paket, Seite)."""
    import json
    import pathlib
    import re

    import trips
    assert trips.PREFERS == planner.PREFERS and set(planner.PREFER_LABEL) == set(planner.PREFER_SUPERLATIV) == set(planner.PREFERS[1:])
    js = pathlib.Path(__file__).parents[1].joinpath("app/static/plantext.js").read_text()
    assert json.loads(re.search(r"const PREFERS = (\[[^\]]*\]);", js).group(1)) == list(planner.PREFERS)
