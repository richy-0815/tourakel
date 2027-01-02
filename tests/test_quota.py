"""0.99.0: Speicher-Quota je Konto (nur Tourakel)."""
import json
import os
import queue

import pytest

import auth
import package
import quota
import trips
from test_admin import ORIGIN, basic, env, login  # noqa: F401 – env ist die Fixture
from test_api_trips import STOPS

RIDE = "https://rideanalyzer.petrick.top"
KEY = "a" * 32


@pytest.fixture
def small(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(quota, "TRIPS", 2)
    monkeypatch.setattr(quota, "MB", 1)
    return env


def _fill(user, size):
    os.makedirs(trips._dir(user), exist_ok=True)
    with open(os.path.join(trips._dir(user), "fuell.bin"), "wb") as f:
        f.write(b"x" * size)


def _new(user="olaf", name="T"):
    return trips.save(user, {"name": name, "stops": STOPS})


def test_standard():
    assert (quota.MB, quota.TRIPS) == (50, 15)


def test_usage_und_limits(env):  # noqa: F811
    _new()
    u = trips.usage("olaf")
    assert u["trips"] == 1 and u["bytes"] > 0 and u["max_bytes"] == 50_000_000 and u["max_trips"] == 15


def test_voll_neu_gesperrt_aendern_und_loeschen_gehen(small):
    t = _new()
    _fill("olaf", 1_000_000)
    with pytest.raises(trips.TripError, match="voll"):
        _new()
    trips.save("olaf", {"id": t["id"], "name": "neu benannt", "stops": STOPS})
    assert trips.get("olaf", t["id"])["name"] == "neu benannt"
    assert trips.delete("olaf", t["id"])


def test_route_und_analyse_gegen_echte_groesse(small):
    t = _new()
    _fill("olaf", 900_000)
    # 1 MB Text, gepackt winzig: passt – frueher grob geschaetzt und abgelehnt
    assert trips.save_route("olaf", t["id"], KEY, {"gpx": "x" * 1_000_000})
    assert trips.save_analysis("olaf", t["id"], KEY, {"x": "y" * 1_000_000})
    _fill("olaf", 1_000_000)
    noise = os.urandom(40_000).hex()
    with pytest.raises(trips.TripError, match="voll"):
        trips.save_route("olaf", t["id"], KEY, {"gpx": noise})
    with pytest.raises(trips.TripError, match="voll"):
        trips.save_analysis("olaf", t["id"], KEY, {"x": noise})
    assert trips.load_route("olaf", t["id"])["plan"]["gpx"][:3] == "xxx"      # alter Stand bleibt
    assert trips.save_route("olaf", t["id"], KEY, {"gpx": "kurz"})            # kleiner als vorher geht auch bei voll


def test_navi_pakete_zaehlen_mit(small):
    t = _new()
    d = os.path.join(os.environ["DATA_DIR"], "packages", "olaf", t["id"])
    for sub, size in (("20261228", 600_000), ("20261229.tmp", 900_000)):   # .tmp = noch im Bau, zaehlt nicht
        os.makedirs(os.path.join(d, sub))
        with open(os.path.join(d, sub, "karte.pmtiles"), "wb") as f:
            f.write(b"x" * size)
    assert 600_000 < trips.usage("olaf")["bytes"] < 700_000
    _fill("olaf", 500_000)
    with pytest.raises(trips.TripError, match="Navi-Pakete"):
        _new()


def test_navi_paket_erst_nach_freischaltung(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(package, "_q", queue.Queue())   # nichts wirklich bauen
    monkeypatch.setattr(package, "_worker", object())
    monkeypatch.setattr(package, "_pending", set())
    r = env.post("/api/trips", headers=basic("olaf"), json={"name": "T", "stops": STOPS}).json()   # Tour ist trotzdem gespeichert
    tid = r["trip"]["id"]
    assert "freigeschaltet" in r["hint"] and r["package"]["state"] == "none"
    again = env.post(f"/api/trips/{tid}/package", headers=basic("olaf"))
    assert again.status_code == 403 and "Rückmeldung" in again.json()["detail"]
    h = login(env)
    assert env.put("/api/admin/quota/olaf", headers=h, json={"mb": 5000, "trips": None}).status_code == 200
    env.cookies.clear()   # sonst zaehlt die Admin-Anmeldung
    r = env.post(f"/api/trips/{tid}/package", headers=basic("olaf"))
    assert r.status_code == 200 and r.json()["package"]["state"] == "queued"


def test_kopie_bei_vollem_konto_422(small):
    t = _new()
    _new()
    r = small.post(f"/api/trips/{t['id']}/copy", headers=basic("olaf"))
    assert r.status_code == 422 and "2 Touren" in r.json()["detail"]
    assert trips.usage("olaf")["trips"] == 2


def test_kopie_zaehlt_route_mit(small):
    t = _new()
    trips.save_route("olaf", t["id"], KEY, {"gpx": os.urandom(60_000).hex()})
    _fill("olaf", 930_000)
    with pytest.raises(trips.TripError, match="voll"):
        trips.copy("olaf", t["id"])
    assert trips.usage("olaf")["trips"] == 1


def test_oberadmin_setzt_und_loescht_abweichung(env):  # noqa: F811
    h = login(env)
    r = env.put("/api/admin/quota/olaf", headers=h, json={"mb": 2000, "trips": None})
    assert r.status_code == 200, r.text
    assert quota.limits("olaf") == {"mb": 2000, "trips": 15} and quota.own("olaf") == {"mb": 2000}
    q = env.get("/api/admin/quota", headers=h).json()
    assert q["default"] == {"mb": 50, "trips": 15}
    assert q["users"]["olaf"]["max_bytes"] == 2_000_000_000 and q["users"]["olaf"]["own"] == {"mb": 2000}
    assert any(e["target"] == "olaf" and "Speicher" in e["what"] for e in env.get("/api/admin/log", headers=h).json())
    # andere Aenderungen am Login lassen die Quota stehen
    assert env.patch("/api/admin/users/olaf", headers=h, json={"mail": "o@example.org"}).status_code == 200
    assert quota.own("olaf") == {"mb": 2000}
    assert env.put("/api/admin/quota/olaf", headers=h, json={"mb": None, "trips": None}).status_code == 200
    assert quota.own("olaf") == {} and "quota" not in auth.read_disk()["olaf"]


@pytest.mark.parametrize("body", [{"mb": 0, "trips": None}, {"mb": -5, "trips": None}, {"mb": "viel", "trips": None}, {"mb": True, "trips": None},
                                  {"mb": 1e9, "trips": None}, {"mb": None, "trips": 0}, {"mb": 50.5, "trips": 5}, {"mb": 50}, []])
def test_unsinnige_werte_422(env, body):  # noqa: F811
    h = login(env)
    assert env.put("/api/admin/quota/olaf", headers=h, json=body).status_code == 422
    assert quota.own("olaf") == {}


def test_unbekannter_login_404_ohne_csrf_403(env):  # noqa: F811
    h = login(env)
    ok = {"mb": 50, "trips": 5}
    assert env.put("/api/admin/quota/gibtsnicht", headers=h, json=ok).status_code == 404
    assert env.put("/api/admin/quota/olaf", headers=ORIGIN, json=ok).status_code == 403


def test_normaler_nutzer_nur_eigener_stand(env):  # noqa: F811
    h = login(env, "olaf")
    assert env.get("/api/admin/quota", headers=h).status_code == 404
    assert env.put("/api/admin/quota/olaf", headers=h, json={"mb": 5000, "trips": 1000}).status_code == 404
    me = env.get("/api/me/quota", headers=h).json()
    assert me["trips"] == 0 and me["max_trips"] == 15 and "own" not in me


def test_gruppen_admin_sieht_nur_seine_und_aendert_nicht(env, data_dir):  # noqa: F811
    d = json.loads((data_dir / "users.json").read_text())
    pw = d["users"]["olaf"]["hash"]
    d["users"]["olaf"]["group"] = "g1"
    d["users"]["gina"] = {"hash": pw, "apps": ["tourakel"], "admin": {"apps": ["tourakel"], "groups": ["g1"]}}
    d["users"]["fremd"] = {"hash": pw, "apps": ["tourakel"]}
    (data_dir / "users.json").write_text(json.dumps(d))
    (data_dir / "groups.json").write_text(json.dumps({"groups": {"g1": {"name": "Womo"}}}))
    auth._users["mtime"] = None
    h = login(env, "gina")
    assert set(env.get("/api/admin/quota", headers=h).json()["users"]) == {"olaf"}
    assert env.put("/api/admin/quota/olaf", headers=h, json={"mb": 50, "trips": 5}).status_code == 403


def test_ride_hat_keine_quota(env):  # noqa: F811
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app, base_url=RIDE)
    assert c.get("/api/me/quota", headers=basic("bofh")).status_code == 404
    o = {"origin": RIDE, "user-agent": "Mozilla/5.0"}
    c.post("/login", data={"user": "bofh", "password": "geheim12345"}, headers=o, follow_redirects=False)
    assert "quota" not in c.get("/konto", headers=o).text


def test_seiten_laden_quota_skript(env):  # noqa: F811
    login(env)
    for url in ("/konto", "/admin"):
        assert "static-tourakel/quota.js" in env.get(url, headers=ORIGIN).text or "quota.js" in env.get(url, headers=ORIGIN).text
