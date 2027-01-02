"""1.1.0, seit 1.6.2 auf tourakel.de: Fruehere Adressen und www leiten Seiten um; Schnittstelle, App-Downloads und Programme antworten dort weiter."""
import pytest

import main
import namen
import web

ALT, NEU = "riganalyzer.petrick.top", "https://tourakel.de"


@pytest.mark.parametrize("args,ziel", [
    (("GET", ALT, "/", "", False), NEU + "/"),
    (("HEAD", ALT, "/faq", "", False), NEU + "/faq"),
    (("GET", ALT.upper() + ":443", "/faq", "", False), NEU + "/faq"),
    (("GET", ALT, "/app.html", "", False), NEU + "/app.html"),
    (("GET", ALT, "/registrierung-bestaetigen", "t=a%2Bb", False), NEU + "/registrierung-bestaetigen?t=a%2Bb"),
    (("GET", ALT, "/api/ready", "", False), None),
    (("GET", ALT, "/app/rignavi.apk", "", False), None),
    (("GET", ALT, "/static-tourakel/tourakel.js", "", False), None),
    (("POST", ALT, "/login", "", False), None),
    (("GET", ALT, "/", "", True), None),                      # Programme mit Basic-Auth
    (("GET", "tourakel.petrick.top", "/touren", "a=1", False), NEU + "/touren?a=1"),
    (("GET", "www.tourakel.de", "/", "", False), NEU + "/"),
    (("GET", "tourakel.petrick.top", "/api/v1/touren", "", False), None),   # Navi-Apps und eigene Programme
    (("GET", "tourakel.petrick.top", "/app/tourakel-navi.apk", "", False), None),
    (("GET", "tourakel.de", "/", "", False), None),
    (("GET", "tourakel.de:443", "/", "", False), None),
    (("GET", "tourakel-qa.localhost:8091", "/", "", False), None),
    (("GET", "rideanalyzer.petrick.top", "/", "", False), None),
    (("GET", "", "/", "", False), None),
])
def test_umzug_ziel(args, ziel):
    assert web.umzug_ziel(*args) == ziel


def test_keine_schleife():
    """Das Ziel der Umleitung darf selbst keine fruehere Adresse sein und muss bei Tourakel landen."""
    ziel = namen.TOURAKEL_URL.removeprefix("https://")
    assert ziel not in namen.ALT_HOSTS and web.app_of_host(ziel) == "tourakel"
    assert all(web.app_of_host(h) == "tourakel" for h in namen.ALT_HOSTS)


@pytest.fixture(params=namen.ALT_HOSTS)
def alt(data_dir, request):
    from fastapi.testclient import TestClient
    return TestClient(main.app, base_url=f"https://{request.param}", follow_redirects=False)


def test_alte_seite_leitet_um(alt):
    r = alt.get("/mail-bestaetigen?t=a%2Bb&x=%C3%A4")
    assert r.status_code == namen.UMZUG_STATUS and r.headers["location"] == NEU + "/mail-bestaetigen?t=a%2Bb&x=%C3%A4"
    assert r.status_code == 301 and r.headers["cache-control"] == "no-store"   # dauerhaft fuer Google, aber nicht im Browser gemerkt
    assert alt.get("/a%0d%0aX-Boese:%201").headers["location"] == NEU + "/a%0d%0aX-Boese:%201"   # kodiert, keine neue Kopfzeile


def test_auch_hinter_dem_proxy(data_dir):
    from fastapi.testclient import TestClient
    c = TestClient(main.create_app("tourakel"), base_url="http://intern", follow_redirects=False)
    assert c.get("/faq", headers={"x-forwarded-host": ALT}).headers["location"] == NEU + "/faq"


def test_programme_bleiben_auf_der_alten_adresse(alt):
    assert alt.get("/api/ready").status_code in (200, 425)
    assert alt.get("/api/me", headers={"user-agent": "okhttp/5"}).status_code == 401
    assert alt.get("/", headers={"user-agent": "okhttp/5", "authorization": "Basic eDp5"}).status_code != namen.UMZUG_STATUS


def test_alte_themenseite(data_dir):
    from fastapi.testclient import TestClient
    c = TestClient(main.app, base_url=NEU, follow_redirects=False)
    assert c.get("/rignavi").status_code == namen.UMZUG_STATUS and c.get("/rignavi").headers["location"] == "/navi"
    assert c.get("/navi").status_code == 200
    sitemap = c.get("/sitemap.xml").text
    assert NEU + "/navi<" in sitemap and "rignavi" not in sitemap and "petrick" not in sitemap


@pytest.mark.parametrize("wort,app,text", [("zum", "tourakel", "zu Tourakel"), ("im", "tourakel", "in Tourakel"), ("den", "tourakel", "Tourakel"),
                                           ("zum", "ride", "zum RideAnalyzer"), ("den", "", "den RideAnalyzer/Tourakel")])
def test_name_mit_artikel(wort, app, text):
    assert namen.mit(wort, app) == text
