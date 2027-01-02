import json
import os

import pytest

os.environ.setdefault("DEMO_WARM", "0")
os.environ.setdefault("OSM_AUTOBUILD", "0")

import auth

HOST = "https://tourakel.de"
ORIGIN = {"origin": HOST, "user-agent": "Mozilla/5.0"}
REL = json.load(open(os.path.join(os.path.dirname(__file__), "..", "app", "releases.json"), encoding="utf-8"))


@pytest.fixture
def client(data_dir, monkeypatch):
    from fastapi.testclient import TestClient
    h = auth.hash_pw("geheim12345")
    (data_dir / "users.json").write_text(json.dumps({"users": {
        "bofh": {"hash": h, "apps": ["ride", "tourakel"], "admin": True}, "olaf": {"hash": h, "apps": ["tourakel"]}, "mia": {"hash": h, "apps": ["ride"]}}}))
    monkeypatch.setattr(auth, "USERS_FILE", str(data_dir / "users.json"))
    monkeypatch.setattr(auth, "KEY_FILE", str(data_dir / "session.key"))
    auth._users["mtime"] = None
    auth._fails.clear()
    (data_dir / "app").mkdir()
    (data_dir / "app" / "rignavi.json").write_text('{"version": "0.9.5", "code": 8}')
    import main
    return TestClient(main.app, base_url=HOST)


TOURAKEL_WORDS = ("Wohnmobil", "Womo", "Gespann", "Tourakel Navi", "Tourakel", "Tourakel", "Navi-Paket", "Stellpl", "Etappe", "Tankplan", "Anhänger",
             "Umweltzone")
RIDE_WORDS = ("Motorrad", "Naked Bike", "Wheelie", "RideAnalyzer")


def _text(r, app):
    return r.get(f"public_text_{app}") or r["public_text"]


def test_releases_json_has_public_short_entries():
    """Seit 0.41.1 (#34) alle oeffentlich vertretbaren Eintraege – kurz, je App ohne Begriffe der anderen App."""
    pub = [r for r in REL if r.get("public")]
    assert len(pub) >= 4
    for r in pub:
        assert r.get("public_text"), r["version"]
        for app in ("ride", "tourakel"):
            if r["app"] not in (app, "beide"):
                continue
            t = _text(r, app) + " " + (r.get(f"title_{app}") or r["title"])
            assert len(_text(r, app)) <= 220, (r["version"], app)
            bad = [w for w in (TOURAKEL_WORDS if app == "ride" else RIDE_WORDS) if w in t]
            assert not bad, f"{r['version']} ({app}-Seite): {bad}"
            assert " du " not in f" {t} " and " dein" not in t, f"{r['version']}: ihr-Form"


def _nr(reihe):
    return tuple(int(x) for x in reihe.split("."))


def test_aenderungen_kurz_und_ab_eins():
    """#181: je Reihe ab 1.0 ein Eintrag, hoechstens drei kurze Punkte, Neuestes oben; keine oeffentliche Reihe fehlt."""
    liste = json.load(open(os.path.join(os.path.dirname(__file__), "..", "app", "aenderungen.json"), encoding="utf-8"))
    reihen = [r["reihe"] for r in liste]
    assert reihen == sorted(set(reihen), key=_nr, reverse=True) and _nr(reihen[-1]) == (1, 0)
    soll = {r["version"].rsplit(".", 1)[0] for r in REL if r.get("public") and r["app"] in ("tourakel", "beide") and not r["version"].startswith("0.")}
    assert soll <= set(reihen), f"in aenderungen.json fehlt: {soll - set(reihen)}"
    for r in liste:
        assert set(r) == {"reihe", "monat", "titel", "punkte"} and 1 <= len(r["punkte"]) <= 3, r["reihe"]
        t = " ".join([r["titel"], *r["punkte"]])
        assert all(len(p) <= 160 for p in r["punkte"]) and len(r["titel"]) <= 40, r["reihe"]
        assert not [w for w in RIDE_WORDS if w in t] and " dein" not in t.lower(), r["reihe"]


def test_seite_aenderungen_nur_tourakel(client):
    client.post("/login", data={"user": "olaf", "password": "geheim12345"}, headers=ORIGIN, follow_redirects=False)
    for pfad in ("/releases.html", "/releases"):
        r = client.get(pfad, headers=ORIGIN)
        assert r.status_code == 200 and '<article class="rel card" id="v1.6">' in r.text
        assert 'id="v1.0"' in r.text and 'id="v0.' not in r.text and "Gleichmäßige Fahrtage" in r.text
    assert 'href="/releases.html"' in client.get("/", headers=ORIGIN).text
    assert 'href="/releases.html"' in client.get("/faq.html", headers=ORIGIN).text


def test_ride_ohne_seite_aenderungen(client):
    client.base_url = "https://rideanalyzer.petrick.top"
    h = {**ORIGIN, "origin": "https://rideanalyzer.petrick.top"}
    client.post("/login", data={"user": "mia", "password": "geheim12345"}, headers=h, follow_redirects=False)
    for pfad in ("/releases.html", "/releases"):
        r = client.get(pfad, headers=h, follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (302, "/features.html")
    for pfad in ("/", "/features.html", "/faq.html", "/tech.html"):
        r = client.get(pfad, headers=h)
        assert r.status_code == 200 and "\"/releases" not in r.text, pfad


def test_admin_versions(client):
    from conftest import enable_admin_2fa
    client.post("/login", data={"user": "bofh", "password": "geheim12345"}, headers=ORIGIN, follow_redirects=False)
    enable_admin_2fa(client, ORIGIN)
    v = client.get("/api/admin/versions", headers=ORIGIN).json()
    assert v["running"]["server"] and v["running"]["app"] == "0.9.5"
    # nur die Eintraege der App dieser Seite (Test-Host ist Tourakel)
    # Eintraege nur mit "intern"-Punkten erscheinen nirgends
    shown = [r for r in REL if not r.get("pending") and r["app"] in ("tourakel", "beide")
             and any(len(it) < 3 or it[2] in ("tourakel", "both") for it in r["items"])]
    assert [r["version"] for r in v["releases"]] == [r["version"] for r in shown]
    assert all(it[2:] != ["intern"] for r in v["releases"] for it in r["items"])


def test_admin_versions_needs_admin(client):
    client.post("/login", data={"user": "olaf", "password": "geheim12345"}, headers=ORIGIN, follow_redirects=False)
    assert client.get("/api/admin/versions", headers=ORIGIN).status_code == 404


def test_version_matches_newest_release():
    """Jede Aenderung bekommt eine eigene Versionsnummer (seit 0.25.2): VERSION in main.py = neuester Eintrag."""
    import re
    src = open(os.path.join(os.path.dirname(__file__), "..", "app", "main.py"), encoding="utf-8").read()
    version = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
    newest = next(r for r in REL if not r.get("pending"))
    assert version == newest["version"], f"main.py {version} ≠ releases.json {newest['version']}"
