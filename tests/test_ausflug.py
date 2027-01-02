"""1.4.0: Ausfluege – Rad- und Wandertouren (ausflug.py, ausflug_web.py). Valhalla und Hoehen sind nachgestellt."""
import json
import math

import numpy as np
import pytest

import auth
import ausflug
import dem
import main
import planner
import trips
from test_api_trips import STOPS

RIDE, TOURAKEL = "https://rideanalyzer.petrick.top", "https://tourakel.de"
A, B = {"lat": 47.0, "lon": 11.0, "name": "Platz"}, {"lat": 47.01, "lon": 11.0, "name": "Gipfel"}
KM = 1.112


def _enc(pts):
    out, prev = "", [0, 0]
    for p in pts:
        for i in (0, 1):
            v = round(p[i] * 1e6)
            d, prev[i] = v - prev[i], v
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out += chr((0x20 | (d & 0x1F)) + 63)
                d >>= 5
            out += chr(d + 63)
    return out


class Valhalla:
    """Gerade Linie zwischen den Punkten, eine Kante je Abschnitt."""

    def __init__(self):
        self.req, self.kante, self.fehler, self.nur_stufe, self.versatz = [], {"use": "path", "surface": "compacted"}, None, None, 0.0

    def __call__(self, path, req, timeout):
        self.req.append((path, req))
        stufe = req["costing_options"][req["costing"]].get("max_hiking_difficulty")
        status, d = 200, {}
        if path == "route" and (self.fehler or (self.nur_stufe and stufe != self.nur_stufe)):
            status, d = 400, {"error_code": self.fehler or 442, "error": "x"}
        elif path == "route":
            loc = [(p["lat"] + self.versatz, p["lon"]) for p in req["locations"]]
            legs = [{"shape": _enc([a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), b]), "summary": {"length": KM, "time": 300}} for a, b in zip(loc, loc[1:])]
            d = {"trip": {"legs": legs, "summary": {"length": KM * len(legs), "time": 300 * len(legs)}}}
        elif self.kante is None:
            status = 400
        else:
            d = {"edges": [{"length": KM, "begin_shape_index": 0, "end_shape_index": 2, **self.kante}]}
        return type("R", (), {"status_code": status, "json": lambda s: d})()


@pytest.fixture
def va(monkeypatch):
    v = Valhalla()
    monkeypatch.setattr(planner, "_post", v)
    monkeypatch.setattr(dem, "sample", lambda la, lo: 500 + (np.asarray(la) - 47.0) * 30_000)   # 300 m auf 0,01 Grad
    return v


def _body(**k):
    return {"punkte": [A, B], "art": "fuss", "stufe": 1, "runde": False, **k}


# ---------------------------------------------------------------- Rechnen
def test_wanderung(va):
    r = ausflug.plan(_body())
    assert r["km"] == 1.1 and 280 <= r["hoch"] <= 300 and r["runter"] == 0 and r["hinweise"] == []
    assert r["minuten"] == ausflug.dauer("fuss", KM, 0, r["hoch"], 0)
    assert r["wege"]["schotter"] == round(KM, 2) and r["profil"][-1][0] == pytest.approx(1.11, abs=0.01)
    path, req = va.req[0]
    assert path == "route" and req["costing"] == "pedestrian" and req["costing_options"]["pedestrian"] == {"use_ferry": 0, "max_hiking_difficulty": 1}


@pytest.mark.parametrize("art,typ", [("rad", "Hybrid"), ("mtb", "Mountain")])
def test_rad_ohne_faehre(va, art, typ):
    ausflug.plan(_body(art=art))
    o = va.req[0][1]["costing_options"]["bicycle"]
    assert o["bicycle_type"] == typ and o["use_ferry"] == 0


def test_runde_schliesst_zum_start(va):
    r = ausflug.plan(_body(runde=True))
    assert len(va.req[0][1]["locations"]) == 3 and r["linie"][0] == r["linie"][-1] and r["runter"] > 250


def test_dauer():
    assert ausflug.dauer("fuss", 4, 999, 0, 0) == 60
    assert ausflug.dauer("fuss", 4, 999, 600, 0) == 150          # 2 h hinauf + halbe Stunde Weg
    assert ausflug.dauer("rad", 20, 80, 500, 500) == 110


def test_hoehenmeter_ohne_rauschen():
    assert ausflug.hoehenmeter([100, 103, 100, 104, 101]) == (0, 0)
    assert ausflug.hoehenmeter([100, 110, 120, 90]) == (20, 30)


@pytest.mark.parametrize("art,stufe,sac,rot", [("rad", 1, 2, True), ("rad", 1, 1, False), ("fuss", 1, 2, True), ("fuss", 3, 3, False)])
def test_schwere_wege(va, art, stufe, sac, rot):
    va.kante = {"use": "path", "surface": "path", "sac_scale": sac}
    r = ausflug.plan(_body(art=art, stufe=stufe))
    assert bool(r["schwer"]) == rot and any("rot" in h for h in r["hinweise"]) == rot


def test_hinweise_faehre_treppe_luecke_und_neben_dem_weg(va):
    va.kante = {"use": "ferry"}
    r = ausflug.plan(_body())
    assert "Fähre" in r["hinweise"][0] and r["wege"]["faehre"] > 1
    va.kante = {"use": "steps", "surface": "paved"}
    assert any("Treppen" in h for h in ausflug.plan(_body(art="rad"))["hinweise"])
    va.kante = None
    assert any("fehlen Angaben zum Weg" in h for h in ausflug.plan(_body())["hinweise"])
    va.kante, va.versatz = {"use": "path"}, 0.005
    h = [x for x in ausflug.plan(_body(runde=True, punkte=[A, {**B, "name": ""}]))["hinweise"] if "neben dem nächsten" in x]
    assert len(h) == 2 and h[0].startswith("„Platz“") and h[1].startswith("„Punkt 2“")   # Start nur einmal


def test_ohne_hoehendaten_bleibt_die_route(va, monkeypatch):
    def kaputt(la, lo):
        raise OSError("keine Kachel")
    monkeypatch.setattr(dem, "sample", kaputt)
    r = ausflug.plan(_body())
    assert r["km"] == 1.1 and r["hoch"] is None and r["profil"] == [] and "Höhendaten fehlen" in r["hinweise"][-1]


def test_leichterer_weg_gilt_auch_fuer_mittel(va):
    va.nur_stufe = 1
    assert ausflug.plan(_body(stufe=3))["km"] == 1.1
    va.nur_stufe = 3
    with pytest.raises(ausflug.AusflugError, match="„anspruchsvoll“ schon"):
        ausflug.plan(_body(stufe=1))


def test_kein_weg_und_valhalla_weg(va, monkeypatch):
    va.fehler = 171
    with pytest.raises(ausflug.AusflugError, match="Planungsgebiet"):
        ausflug.plan(_body(art="rad"))

    def weg(*a):
        import httpx
        raise httpx.ConnectError("x")
    monkeypatch.setattr(planner, "_post", weg)
    with pytest.raises(ausflug.AusflugError, match="nicht erreichbar"):
        ausflug.plan(_body())


@pytest.mark.parametrize("body", [
    None, [], {}, _body(art="auto"), _body(art=["rad"]), _body(punkte=[A]), _body(punkte=[A, 1]), _body(punkte=[A, {"lat": "x", "lon": 1}]),
    _body(punkte=[A, {"lat": math.nan, "lon": 1}]), _body(punkte=[A, {"lat": 95, "lon": 1}]), _body(punkte=[A, {"lat": True, "lon": 1}]),
    _body(punkte=[A] * 16), _body(punkte=[A, A]), _body(punkte=[A, {"lat": 48, "lon": 11}])])
def test_unsinn_wird_abgelehnt(va, body):
    with pytest.raises(ausflug.AusflugError):
        ausflug.plan(body)
    assert not va.req                                            # vor der Anfrage an den Routenplaner


def test_gpx_maskiert():
    x = ausflug.gpx("A & <b>\x00", [(47.0, 11.0)])
    assert "A &amp; &lt;b&gt;</name>" in x and "\x00" not in x
    from xml.dom.minidom import parseString
    parseString(x)


# ---------------------------------------------------------------- Orte auf der Karte
class Orte:
    def __init__(self, pois):
        self.pois = pois

    def pois_in(self, *box):
        return self.pois


POIS = [("node/1", 47.0, 11.0, {"natural": "peak", "name": "Berg", "ele": "2100"}), ("node/2", 47.0, 11.0, {"natural": "peak"}),
        ("node/3", 47.0, 11.0, {"tourism": "viewpoint"}), ("node/4", 47.0, 11.0, {"amenity": "restaurant", "name": "Alm", "opening_hours": "Mo-Su"}),
        ("node/5", 47.0, 11.0, {"amenity": "drinking_water"}), ("node/6", 47.0, 11.0, {"amenity": "drinking_water", "access": "private"}),
        ("node/7", 47.0, 11.0, {"tourism": "camp_site", "name": "Platz"}), ("node/8", 47.0, 11.0, {"amenity": "fuel", "name": "T"})]
BOX = "46.9,10.9,47.1,11.1"


@pytest.mark.parametrize("gruppen,ids", [("sehen", {"node/1", "node/3"}), ("essen", {"node/4"}), ("wasser", {"node/5"}), ("platz", {"node/7"}),
                                         ("", set()), ("quatsch", set())])
def test_orte_je_gruppe(monkeypatch, gruppen, ids):
    monkeypatch.setattr(ausflug.osmdb, "get", lambda: Orte(POIS))
    assert {o["osm"] for o in ausflug.orte(BOX, gruppen)["orte"]} == ids


def test_orte_obergrenze_wichtiges_zuerst(monkeypatch):
    monkeypatch.setattr(ausflug.osmdb, "get", lambda: Orte([*POIS, ("node/9", 47.05, 11.05, {"historic": "castle", "name": "Burg", "wikidata": "Q1"})]))
    monkeypatch.setattr(ausflug, "ORTE_MAX", 1)
    r = ausflug.orte(BOX, "sehen,essen")
    assert [o["name"] for o in sorted(r["orte"], key=lambda o: o["osm"])] == ["Alm", "Burg"] and r["mehr"]


@pytest.mark.parametrize("box", ["", "1,2,3", "a,b,c,d", "nan,1,2,2", "47,11,46,12", "40,5,50,15"])
def test_orte_ausschnitt_geprueft(monkeypatch, box):
    monkeypatch.setattr(ausflug.osmdb, "get", lambda: Orte(POIS))
    with pytest.raises(ausflug.AusflugError):
        ausflug.orte(box, "sehen")


# ---------------------------------------------------------------- Endpunkte
@pytest.fixture
def client(data_dir, monkeypatch):
    from fastapi.testclient import TestClient
    pw = auth.hash_pw("geheim12345")
    (data_dir / "users.json").write_text(json.dumps({"users": {n: {"hash": pw, "apps": ["ride", "tourakel"]} for n in ("mia", "tom")}}))
    monkeypatch.setattr(auth, "USERS_FILE", str(data_dir / "users.json"))
    monkeypatch.setattr(auth, "KEY_FILE", str(data_dir / "session.key"))
    auth._users["mtime"] = None
    auth._fails.clear()

    def auf(name=None, host=TOURAKEL):
        c = TestClient(main.app, base_url=host, headers={"origin": host, "user-agent": "Mozilla/5.0"})
        if name:
            assert c.post("/login", data={"user": name, "password": "geheim12345"}, follow_redirects=False).status_code == 303
            c.headers["X-RA-CSRF"] = c.cookies.get("ra_csrf") or ""
        return c
    return auf


def test_nur_mit_anmeldung_und_nur_im_tourakel(client):
    c = client()
    assert c.get("/ausflug", follow_redirects=False).headers["location"] == "/login?next=/ausflug"
    assert c.get("/api/ausflug/orte").status_code == 401
    assert c.get("/api/ausfluege").status_code == 401 and c.post("/api/ausflug/plan", json=_body()).status_code == 401
    r = client("mia", RIDE)
    assert r.get("/ausflug").status_code == 404 and r.get("/api/ausfluege").status_code == 404
    assert 'id="au-map"' in client("mia").get("/ausflug").text


def test_plan_endpunkt(client, va):
    c = client("mia")
    r = c.post("/api/ausflug/plan", json=_body(name="Runde"))
    assert r.status_code == 200 and "<name>Runde</name>" in r.json()["gpx"]
    assert c.post("/api/ausflug/plan", json=_body(art="auto")).status_code == 422
    assert c.post("/api/ausflug/plan", json=[1]).status_code == 400


def test_speichern_verknuepfen_loeschen(client):
    c = client("mia")
    t = trips.save("mia", {"name": "Müritz-Reise", "stops": STOPS})
    a = c.post("/api/ausfluege", json=_body(name=" Runde ", tour=t["id"], km=12.34, minuten=100, hoch="viel")).json()
    assert a["name"] == "Runde" and a["tour_name"] == "Müritz-Reise" and a["km"] == 12.3 and a["hoch"] is None
    assert [x["id"] for x in c.get(f"/api/ausfluege?tour={t['id']}").json()] == [a["id"]]
    assert c.get("/api/ausfluege?tour=000000000000").json() == []
    b = c.post("/api/ausfluege", json=_body(id=a["id"], name="Neu", tour=t["id"])).json()
    assert b["id"] == a["id"] and len(c.get("/api/ausfluege").json()) == 1
    assert trips.usage("mia")["trips"] == 1                       # zaehlt nicht zu den Touren
    trips.delete("mia", t["id"])
    assert c.get(f"/api/ausfluege/{a['id']}").json()["tour"] is None   # Ausflug bleibt
    assert c.post("/api/ausfluege", json=_body(name="x", tour=t["id"])).status_code == 422
    assert c.delete(f"/api/ausfluege/{a['id']}").status_code == 204 and c.get("/api/ausfluege").json() == []


def test_fremde_ausfluege_unsichtbar(client):
    a = client("mia").post("/api/ausfluege", json=_body(name="geheim")).json()
    t = trips.save("mia", {"name": "R", "stops": STOPS})
    c = client("tom")
    assert c.get("/api/ausfluege").json() == [] and c.get(f"/api/ausfluege/{a['id']}").status_code == 404
    assert c.delete(f"/api/ausfluege/{a['id']}").status_code == 404
    assert c.post("/api/ausfluege", json=_body(id=a["id"])).status_code == 422
    assert c.post("/api/ausfluege", json=_body(tour=t["id"])).status_code == 422
    assert c.get("/api/ausfluege/..%2F..%2Fusers").status_code == 404
    assert ausflug.get("mia", a["id"])["name"] == "geheim"


def test_obergrenze(data_dir, monkeypatch):
    monkeypatch.setattr(ausflug, "MAX_PRO_LOGIN", 1)
    a = ausflug.save("mia", _body())
    with pytest.raises(ausflug.AusflugError, match="Löscht erst"):
        ausflug.save("mia", _body())
    assert ausflug.save("mia", _body(id=a["id"], name="geht"))["name"] == "geht"


def test_geloeschter_login_und_meine_daten(data_dir):
    import purge
    import tourakel_ext
    ausflug.save("mia", _body(name="Runde"))
    assert tourakel_ext._export("mia")["ausfluege"][0]["name"] == "Runde"
    tourakel_ext._purge("mia", lambda name, fn: fn())
    assert ausflug.list_("mia") == [] and not (data_dir / "ausfluege" / "mia").exists()
    assert purge
