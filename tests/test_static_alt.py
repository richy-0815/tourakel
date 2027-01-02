"""1.5.0: static-rig/ heisst static-tourakel/ – alte Adressen leiten weiter, ohne etwas freizugeben."""
import os

from fastapi.testclient import TestClient

import main

TOURAKEL = "https://tourakel.de"


def test_alte_adresse_leitet_weiter():
    c = TestClient(main.app, base_url=TOURAKEL)
    r = c.get("/static-rig/web/vorschau.jpg", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (308, "/static-tourakel/web/vorschau.jpg")
    assert c.get("/static-rig/web/vorschau.jpg").headers["content-type"] == "image/jpeg"
    assert c.get("/static-rig//fremd.example/x", follow_redirects=False).headers["location"].startswith("/static-tourakel/")


def test_umleitung_gibt_nichts_frei():
    c = TestClient(main.app, base_url=TOURAKEL)
    assert c.get("/static-tourakel/rig.js", follow_redirects=False).status_code != 200
    assert c.get("/static-rig/tourakel.js").headers["content-type"].startswith("text/html")   # landet bei der Anmeldung


def test_alter_ordner_ist_weg():
    assert not os.path.exists(os.path.join(os.path.dirname(main.__file__), "static-rig"))
