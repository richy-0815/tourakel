"""1.1.0: Auf den Seiten von Tourakel steht der alte Name nur noch dort, wo der Wechsel erklaert wird; Ride nennt Tourakel nicht."""
import json
import os
import re

import pytest

import auth
import hauptseite
import main

RIDE, TOURAKEL = "https://rideanalyzer.petrick.top", "https://tourakel.de"
OFFEN = ("/", *(f"/{s}" for s in hauptseite.SLUGS), "/login", "/registrieren", "/faq", "/features", "/info.html", "/datenschutz",
         "/nutzungsbedingungen", "/impressum")
ANGEMELDET = ("/", "/konto", "/tech.html", "/app.html", "/touren", "/ausflug", "/wellness", "/schnittstelle")


@pytest.fixture
def client(data_dir, monkeypatch):
    from fastapi.testclient import TestClient
    (data_dir / "users.json").write_text(json.dumps({"users": {"mia": {"hash": auth.hash_pw("geheim12345"), "apps": ["ride", "tourakel"]}}}))
    monkeypatch.setattr(auth, "USERS_FILE", str(data_dir / "users.json"))
    monkeypatch.setattr(auth, "KEY_FILE", str(data_dir / "session.key"))
    auth._users["mtime"] = None
    auth._fails.clear()

    def auf(host, anmelden=False):
        c = TestClient(main.app, base_url=host, headers={"origin": host, "user-agent": "Mozilla/5.0"})
        if anmelden:
            assert c.post("/login", data={"user": "mia", "password": "geheim12345"}, follow_redirects=False).status_code == 303
        return c
    return auf


def _alt(text):
    return re.search(r".{0,60}(RigAnalyzer|RigNavi|\bRig\b).{0,30}", text)


@pytest.mark.parametrize("path", [p for p in OFFEN if p != "/faq"])
def test_kein_alter_name(client, path):
    r = client(TOURAKEL).get(path)
    assert r.status_code == 200 and "Tourakel" in r.text and not _alt(r.text)


@pytest.mark.parametrize("path", ANGEMELDET)
def test_kein_alter_name_angemeldet(client, path):
    r = client(TOURAKEL, True).get(path)
    assert r.status_code == 200 and "Tourakel" in r.text
    assert not _alt(r.text)


def test_faq_erklaert_den_wechsel(client):
    import faq
    assert "Woher kommt der Name Tourakel?" in client(TOURAKEL).get("/faq").text
    for s in faq.sections("tourakel", "Tourakel"):
        assert not _alt(str(s))


@pytest.mark.parametrize("path", ["/", "/login", "/konto", "/faq.html", "/features.html", "/tech.html", "/info.html"])
def test_ride_nennt_tourakel_nicht(client, path):
    # gemeinsames Quellcode-Repo beider Apps, die Adresse darf bleiben
    text = client(RIDE, path != "/login").get(path).text.replace("https://github.com/richy-0815/tourakel", "")
    assert "Tourakel" not in text and "tourakel" not in text


def test_code_ohne_altes_kuerzel():
    """1.5.0: „rig“ steht nur noch dort, wo alte Daten, Adressen oder Schluessel gelesen werden (namen.py und die Liste hier)."""
    import subprocess
    root = os.path.join(os.path.dirname(__file__), "..")
    r = subprocess.run(["git", "ls-files", "app", "faq", "README.md"], cwd=root, capture_output=True, text=True)
    erlaubt = {"app/namen.py", "app/static-tourakel/umzug.js"}
    zeilen = {"app/main.py": 2}   # /static-rig/ leitet weiter
    treffer = {}
    for f in r.stdout.split("\n"):
        if not f.endswith((".py", ".js", ".css", ".html", ".json", ".md")) or "/vendor/" in f or f in erlaubt or not os.path.isfile(os.path.join(root, f)):
            continue
        with open(os.path.join(root, f), encoding="utf-8") as fh:
            n = sum(bool(re.search(r"(?<![A-Za-z])[Rr]ig(?![a-z])|RIG(?![A-Z])|[Rr]ig(?:Analyzer|Navi)|riganalyzer|rignavi", z)) for z in fh)
        if n > zeilen.get(f, 0):
            treffer[f] = n
    assert not treffer
