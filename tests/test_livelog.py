"""Log-Betrachter im Admin-Bereich (#149): nur Oberadmin mit 2FA, nur der gewaehlte Login, nichts Geheimes, nach 60 min weg."""
import base64
import json

import pytest

import auth
import livelog

RIDE, TOURAKEL = "https://rideanalyzer.petrick.top", "https://tourakel.de"


@pytest.fixture(autouse=True)
def env(data_dir, monkeypatch):
    h = auth.hash_pw("geheim12345")
    (data_dir / "users.json").write_text(json.dumps({"users": {
        "bofh": {"hash": h, "apps": ["ride", "tourakel"], "admin": True},
        "gina": {"hash": h, "apps": ["ride", "tourakel"], "admin": {"apps": ["ride", "tourakel"], "groups": ["g1"]}},
        "olaf": {"hash": h, "apps": ["ride", "tourakel"], "group": "g1"},
        "olaf2": {"hash": h, "apps": ["tourakel"]}}}))
    (data_dir / "groups.json").write_text(json.dumps({"groups": {"g1": {"name": "Womo"}}}))
    monkeypatch.setattr(auth, "USERS_FILE", str(data_dir / "users.json"))
    monkeypatch.setattr(auth, "KEY_FILE", str(data_dir / "session.key"))
    auth._users["mtime"] = None
    auth._fails.clear()
    livelog.reset_for_tests()


def client(host=TOURAKEL, **kw):
    from fastapi.testclient import TestClient
    import main
    return TestClient(main.app, base_url=host, **kw)


def login(user, host=TOURAKEL, mfa=True):
    from conftest import enable_admin_2fa
    o = {"origin": host, "user-agent": "Mozilla/5.0"}
    c = client(host)
    assert c.post("/login", data={"user": user, "password": "geheim12345"}, headers=o, follow_redirects=False).status_code == 303
    if mfa:
        enable_admin_2fa(c, o)
    return c, o


def basic(user):
    return {"user-agent": "okhttp/5", "authorization": "Basic " + base64.b64encode(f"{user}:geheim12345".encode()).decode()}


def test_oberadmin_sieht_nur_den_gewaehlten_login():
    c = client()
    c.get("/api/me", headers=basic("olaf"))
    c.get("/api/trips", headers=basic("olaf2"))
    a, o = login("bofh")
    z = a.get("/api/admin/live/olaf", headers=o).json()["zeilen"]
    assert [(x["method"], x["path"], x["status"]) for x in z] == [("GET", "/api/me", 200)]
    assert [x["path"] for x in a.get("/api/admin/live/olaf2", headers=o).json()["zeilen"]] == ["/api/trips"]


def test_nur_oberadmin_mit_2fa():
    assert client().get("/api/admin/live/olaf").status_code == 401
    c, o = login("olaf", mfa=False)
    assert c.get("/api/admin/live/olaf", headers=o).status_code == 404
    c, o = login("gina")
    assert c.get("/api/admin/activity", headers=o).status_code == 200          # Gruppen-Admin …
    assert c.get("/api/admin/live/olaf", headers=o).status_code == 404         # … liest aber nicht mit
    assert client().get("/api/admin/live/olaf", headers=basic("bofh")).status_code == 404
    c, o = login("bofh", mfa=False)
    assert c.get("/api/admin/live/olaf", headers=o).status_code == 403


def test_unbekannter_login_und_andere_app():
    a, o = login("bofh", RIDE)
    assert a.get("/api/admin/live/gibtsnicht", headers=o).status_code == 404
    assert a.get("/api/admin/live/olaf2", headers=o).status_code == 404         # nur in Tourakel
    client(TOURAKEL).get("/api/me", headers=basic("olaf"))
    assert a.get("/api/admin/live/olaf", headers=o).json()["zeilen"] == []      # Aufrufe der anderen App


def test_keine_kennung_und_kein_query():
    c = client()
    c.get("/api/trips/geheim-abc?token=supergeheim", headers=basic("olaf"))
    c.get("/gibtsnicht/a1b2c3d4e5f6?q=Moustiers", headers=basic("olaf"))
    a, o = login("bofh")
    r = a.get("/api/admin/live/olaf", headers=o)
    assert [x["path"] for x in r.json()["zeilen"]] == ["/gibtsnicht/…", "/api/trips/…"]
    for geheim in ("geheim", "token", "a1b2c3", "Moustiers"):
        assert geheim not in r.text


def test_betrachter_protokolliert_sich_nicht_selbst():
    a, o = login("bofh")
    livelog.reset_for_tests()
    a.get("/api/admin/live/bofh", headers=o)
    a.get("/api/admin/activity", headers=o)
    assert a.get("/api/admin/live/bofh", headers=o).json()["zeilen"] == []


def test_absturz_steht_als_500_da(monkeypatch):
    import main

    def kaputt(*a, **k):
        raise ValueError("kaputt")
    monkeypatch.setattr(main.auth, "admin_scope", kaputt)
    r = client(raise_server_exceptions=False).get("/api/me", headers=basic("olaf"))
    assert r.status_code == 500
    assert [(z["path"], z["status"]) for z in livelog.zeilen("tourakel", "olaf")] == [("/api/me", 500)]


def test_nach_60_min_weg_begrenzt_und_wiederholungen_zusammen(monkeypatch):
    jetzt = [1000.0]
    monkeypatch.setattr(livelog.time, "time", lambda: jetzt[0])
    for _ in range(3):
        livelog.add("tourakel", "olaf", "GET", "/api/trips", 200)
    assert [z["n"] for z in livelog.zeilen("tourakel", "olaf")] == [3]
    for i in range(livelog.MAX_JE_LOGIN + 50):
        livelog.add("tourakel", "olaf", "GET", "/a" if i % 2 else "/b", 200)
    assert len(livelog.zeilen("tourakel", "olaf")) == livelog.MAX_JE_LOGIN
    jetzt[0] += livelog.KEEP_S + 1
    livelog.prune()
    assert livelog._zeilen == {}


def test_nichts_auf_der_platte_und_beim_loeschen_weg(data_dir):
    import activity
    import purge
    livelog.add("tourakel", "olaf", "GET", "/nur-im-speicher", 200)
    activity.save()
    assert "nur-im-speicher" not in (data_dir / "activity.json").read_text()
    assert "Log-Betrachter" in purge.purge_user("olaf")
    assert livelog.zeilen("tourakel", "olaf") == []
