"""„Meine Daten“ eines Logins und Verbrauchstabelle im Admin-Bereich (#161, 0.97.0): nur Oberadmin mit 2FA,
dieselben Werte wie im Konto, nur Logins dieser App."""
import json

import pytest

import auth

RIDE, TOURAKEL = "https://rideanalyzer.petrick.top", "https://tourakel.de"


@pytest.fixture(autouse=True)
def env(data_dir, monkeypatch):
    import activity
    import reviews
    h = auth.hash_pw("geheim12345")
    (data_dir / "users.json").write_text(json.dumps({"users": {
        "bofh": {"hash": h, "apps": ["ride", "tourakel"], "admin": True, "mail": "bofh@example.org"},
        "gina": {"hash": h, "apps": ["ride", "tourakel"], "admin": {"apps": ["ride", "tourakel"], "groups": ["g1"]}},
        "olaf": {"hash": h, "apps": ["ride", "tourakel"], "group": "g1", "mail": "olaf@example.org", "totp_secret": "GEHEIMTOTP"},
        "leer": {"hash": h, "apps": ["tourakel"]}}}))
    (data_dir / "groups.json").write_text(json.dumps({"groups": {"g1": {"name": "Womo"}}}))
    monkeypatch.setattr(auth, "USERS_FILE", str(data_dir / "users.json"))
    monkeypatch.setattr(auth, "KEY_FILE", str(data_dir / "session.key"))
    monkeypatch.setattr(reviews, "FILE", str(data_dir / "reviews.sqlite"))
    auth._users["mtime"] = None
    auth._fails.clear()
    activity.reset_for_tests()


def client(host=TOURAKEL):
    from fastapi.testclient import TestClient
    import main
    return TestClient(main.app, base_url=host)


def login(user, host=TOURAKEL, mfa=True):
    from conftest import enable_admin_2fa
    o = {"origin": host, "user-agent": "Mozilla/5.0"}
    c = client(host)
    assert c.post("/login", data={"user": user, "password": "geheim12345"}, headers=o, follow_redirects=False).status_code == 303
    if mfa:
        enable_admin_2fa(c, o)
    return c, o


@pytest.mark.parametrize("host", [RIDE, TOURAKEL])
def test_oberadmin_sieht_dieselben_werte_wie_der_nutzer(host):
    import mydata
    import trips
    trips.save("olaf", {"name": "Testtour", "stops": [{"lat": 52.5, "lon": 13.4, "name": "Berlin"}, {"lat": 48.1, "lon": 11.6, "name": "München"}]})
    a, o = login("bofh", host)
    r = a.get("/api/admin/data/olaf", headers=o)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    v = r.json()
    assert v.pop("name") == "olaf"
    assert v == mydata.overview("olaf", "tourakel" if host == TOURAKEL else "ride")
    werte = {x["label"]: x["value"] for x in v["gespeichert"]}
    assert "olaf@example.org" in werte["Konto"]
    assert werte.get("Touren", "").startswith("1 Tour,") == (host == TOURAKEL)
    for geheim in ("bofh", "GEHEIMTOTP", "$2b$", "München", "Testtour"):
        assert geheim not in r.text


def test_nur_oberadmin_mit_2fa():
    assert client().get("/api/admin/data/olaf").status_code == 401
    c, o = login("olaf", mfa=False)
    assert c.get("/api/admin/data/olaf", headers=o).status_code == 404
    c, o = login("gina")
    assert c.get("/api/admin/activity", headers=o).status_code == 200
    assert c.get("/api/admin/data/olaf", headers=o).status_code == 404
    c, o = login("bofh", mfa=False)
    assert c.get("/api/admin/data/olaf", headers=o).status_code == 403


def test_unbekannter_login_und_andere_app():
    a, o = login("bofh", RIDE)
    assert a.get("/api/admin/data/gibtsnicht", headers=o).status_code == 404
    assert a.get("/api/admin/data/leer", headers=o).status_code == 404          # nur in Tourakel


def test_login_ohne_alles():
    a, o = login("bofh")
    v = a.get("/api/admin/data/leer", headers=o).json()
    assert v["anmeldungen"] == []
    assert v["monat"]["werte"][0] == {"label": "aktive Tage", "value": "0"}
    assert next(x for x in v["gespeichert"] if x["label"] == "Touren")["value"].startswith("0 Touren")


# ---------------------------------------------------------------- Verbrauch je Login (0.97.0)
def test_verbrauch_tabelle(data_dir):
    import usage
    usage.add("Olaf", "tourakel", analyses=2, analyse_sec=30, plans=1, plan_sec=12.5, build_min=2)
    (data_dir / "packages" / "olaf").mkdir(parents=True)
    (data_dir / "packages" / "olaf" / "karte.bin").write_bytes(b"x" * 5000)
    a, o = login("bofh")
    r = a.get("/api/admin/usage", headers=o)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    rows = {x["name"]: x for x in r.json()["rows"]}
    assert set(rows) == {"bofh", "gina", "olaf", "leer"}
    assert rows["olaf"] == {"name": "olaf", "laufzeit_s": 162.5, "analyse_s": 30, "plan_s": 12.5, "bau_s": 120,
                            "analysen": 2, "planungen": 1, "tage": 1, "speicher_b": 5000}
    assert rows["leer"]["laufzeit_s"] == 0 and rows["leer"]["speicher_b"] == 0
    alt = a.get("/api/admin/usage?month=2020-01", headers=o).json()
    assert alt["month"] == "2020-01" and all(x["laufzeit_s"] == 0 for x in alt["rows"])
    assert a.get("/api/admin/usage?month=../x", headers=o).status_code == 422


def test_verbrauch_ride_ohne_speicher_und_nur_eigene_logins():
    a, o = login("bofh", RIDE)
    rows = a.get("/api/admin/usage", headers=o).json()["rows"]
    assert "leer" not in [x["name"] for x in rows]            # nur in Tourakel
    assert all("speicher_b" not in x for x in rows)


def test_verbrauch_nur_oberadmin():
    assert client().get("/api/admin/usage").status_code == 401
    c, o = login("olaf", mfa=False)
    assert c.get("/api/admin/usage", headers=o).status_code == 404
    c, o = login("gina")
    assert c.get("/api/admin/usage", headers=o).status_code == 404
    assert "vb-card" not in c.get("/admin", headers=o).text
    c, o = login("bofh", mfa=False)
    assert c.get("/api/admin/usage", headers=o).status_code == 403
