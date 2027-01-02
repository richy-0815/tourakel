"""1.0.0: Schnittstelle /api/v1 – Anmeldung per Schluessel, Endpunkte."""
import datetime as dt
import json
import time

import pytest

import apikeys
import auth
import planner
import prefs
import tourauftrag
import usage
import web
from test_admin import ORIGIN, basic, env, login  # noqa: F401 – env ist die Fixture
from test_tourauftrag import DREI, hit, ta  # noqa: F401 – ta: gefälschte Ortssuche und Planung

RIDE = "https://rideanalyzer.petrick.top"


def bearer(key):
    return {"user-agent": "skript/1", "authorization": f"Bearer {key}"}


def _profil(user, name="Bus"):
    prefs.put(user, {"profiles": {"at": 1, "active": name, "profiles": {name: {"height": 3.1, "trailer": True}}}})


# ---------------------------------------------------------------- Schluessel verwalten (Mein Konto)
def test_schluessel_anlegen_braucht_passwort_und_csrf(env):  # noqa: F811
    h = login(env, "olaf")
    body = {"name": "Skript", "password": "geheim12345"}
    assert env.post("/api/me/schluessel", json={**body, "password": "falsch"}, headers=h).status_code == 403
    assert env.post("/api/me/schluessel", json=body, headers=ORIGIN).status_code == 403
    assert env.post("/api/me/schluessel", json=[], headers=h).status_code == 400
    assert env.post("/api/me/schluessel", json={**body, "name": ""}, headers=h).status_code == 422
    r = env.post("/api/me/schluessel", json=body, headers=h)
    assert r.status_code == 200 and r.json()["key"].startswith("tourakel_")
    lst = env.get("/api/me/schluessel", headers=h).json()
    assert lst["max"] == 5 and "key" not in lst["keys"][0]
    assert env.delete(f"/api/me/schluessel/{r.json()['id']}", headers=ORIGIN).status_code == 403
    assert env.delete(f"/api/me/schluessel/{r.json()['id']}", headers=h).status_code == 200
    assert env.delete("/api/me/schluessel/deadbeef", headers=h).status_code == 404


def test_schluessel_verwalten_nur_im_browser_und_nur_tourakel(env):  # noqa: F811
    body = {"name": "Skript", "password": "geheim12345"}
    assert env.post("/api/me/schluessel", json=body, headers=basic("olaf")).status_code == 403
    assert env.get("/api/me/schluessel", headers=basic("olaf")).status_code == 403
    assert env.get(RIDE + "/api/me/schluessel", headers=basic("bofh")).status_code == 404


# ---------------------------------------------------------------- Anmeldung
def test_schluessel_gilt_nur_fuer_v1(env):  # noqa: F811
    k = apikeys.create("bofh", "a")["key"]
    assert env.get("/api/v1/fahrzeuge", headers=bearer(k)).status_code == 200
    for path in ("/api/trips", "/api/me", "/api/me/data", "/api/admin/users", "/api/me/schluessel"):
        assert env.get(path, headers=bearer(k)).status_code == 401
    assert env.get(RIDE + "/api/v1/fahrzeuge", headers=bearer(k)).status_code in (401, 404)


def test_v1_nimmt_weder_cookie_noch_basic(env):  # noqa: F811
    login(env, "olaf")
    r = env.get("/api/v1/fahrzeuge", headers=ORIGIN)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert env.get("/api/v1/fahrzeuge", headers=basic("olaf")).status_code == 401


def test_cookie_und_schluessel_es_zaehlt_der_schluessel(env):  # noqa: F811
    login(env, "olaf")
    _profil("bofh")
    r = env.get("/api/v1/fahrzeuge", headers={**ORIGIN, **bearer(apikeys.create("bofh", "a")["key"])})
    assert r.json()["aktiv"] == "Bus"


def test_falsche_schluessel_werden_gebremst_und_nie_geloggt(env, caplog):  # noqa: F811
    codes = [env.get("/api/v1/fahrzeuge", headers=bearer("tourakel_falsch")).status_code for _ in range(auth.MAX_FAILS + 1)]
    assert codes[0] == 401 and codes[-1] == 429
    assert "tourakel_falsch" not in caplog.text


@pytest.mark.parametrize("hdr", [{}, {"authorization": "Bearer "}, {"authorization": "Bearer"}])
def test_ohne_schluessel_kein_fehlversuch(env, hdr):  # noqa: F811
    codes = {env.get("/api/v1/fahrzeuge", headers=hdr).status_code for _ in range(auth.MAX_FAILS + 2)}
    assert codes == {401}


# ---------------------------------------------------------------- Endpunkte
def test_fahrzeuge(env):  # noqa: F811
    h = bearer(apikeys.create("olaf", "a")["key"])
    assert env.get("/api/v1/fahrzeuge", headers=h).json() == {"aktiv": None, "fahrzeuge": []}
    _profil("olaf")
    j = env.get("/api/v1/fahrzeuge", headers=h).json()
    assert j["aktiv"] == "Bus" and j["fahrzeuge"][0]["hoehe"] == 3.1 and j["fahrzeuge"][0]["anhaenger"] is True
    assert set(j["fahrzeuge"][0]) == {"name", "hoehe", "breite", "laenge", "gewicht", "anhaenger"}


@pytest.fixture
def v1(env, ta):  # noqa: F811
    env.headers.update(bearer(apikeys.create("olaf", "a")["key"]))
    return env


def fertig(c, link):
    for _ in range(500):
        j = c.get(link).json()
        if j["stand"] not in ("wartet", "rechnet"):
            return j
        time.sleep(0.01)
    raise AssertionError(j)


def test_ablauf_ueber_http(v1):
    r = v1.post("/api/v1/touren", json={"name": "T", "ziele": DREI, "speichern": True})
    assert r.status_code == 202 and r.json()["stand"] == "wartet" and r.json()["link"] == f"/api/v1/auftraege/{r.json()['auftrag']}"
    e = fertig(v1, r.json()["link"])
    lst = v1.get("/api/v1/touren").json()
    assert e["stand"] == "fertig" and lst == [{"id": e["tour"]["id"], "name": "T", "geaendert": lst[0]["geaendert"],
                                               "etappen": 2, "link": e["tour"]["link"]}]


def test_fehlercodes(v1):
    assert v1.post("/api/v1/touren", content=b"{kaputt").status_code == 400
    assert v1.post("/api/v1/touren", content=b"\xff\xfe").status_code == 400
    assert v1.post("/api/v1/touren", content=b"[" * 60_000).status_code == 400   # tief geschachtelt
    assert v1.post("/api/v1/touren", json=[]).status_code == 422
    r = v1.post("/api/v1/touren", json={"ziele": []})
    assert r.status_code == 422 and "ziele" in r.json()["detail"]
    assert v1.post("/api/v1/touren", content=b" " * 65_537).status_code == 413
    assert v1.get("/api/v1/auftraege/gibtsnicht").status_code == 404
    assert v1.post("/api/v1/touren", content=json.dumps({"ziele": [DREI[0], {"lat": float("nan"), "lon": 1}]})).status_code == 422


def test_fremder_auftrag_404(v1):
    link = v1.post("/api/v1/touren", json={"ziele": DREI}).json()["link"]
    assert v1.get(link, headers=bearer(apikeys.create("bofh", "b")["key"])).status_code == 404
    fertig(v1, link)


def test_429_mit_retry_after(v1, monkeypatch):
    def voll(user, body):
        raise tourauftrag.Voll("Zu viel los.", 120)
    monkeypatch.setattr(tourauftrag, "neu", voll)
    r = v1.post("/api/v1/touren", json={"ziele": DREI})
    assert r.status_code == 429 and r.headers["retry-after"] == "120" and r.json()["detail"] == "Zu viel los."


def test_orte(v1, monkeypatch):
    web._geo_hits.clear()
    monkeypatch.setattr(planner, "geocode", lambda q: [hit(52.5, 13.4)])
    assert v1.get("/api/v1/orte?q=Berlin").json() == [{"name": "Ort, Land", "lat": 52.5, "lon": 13.4, "im_gebiet": True}]
    codes = [v1.get("/api/v1/orte?q=Berlin").status_code for _ in range(web.GEO_PER_MIN)]
    assert codes[0] == 200 and codes[-1] == 429
    web._geo_hits.clear()

    def weg(q):
        raise planner.PlanError("nicht erreichbar")
    monkeypatch.setattr(planner, "geocode", weg)
    assert v1.get("/api/v1/orte?q=Berlin").status_code == 424


def test_verbrauch_zaehlt(v1):
    fertig(v1, v1.post("/api/v1/touren", json={"ziele": DREI}).json()["link"])
    assert usage.month(dt.date.today().strftime("%Y-%m"))["users"]["olaf"]["plans"] == 1


# ---------------------------------------------------------------- Seiten
def test_kachel_nur_im_tourakel_und_anordnen_erlaubt(env):  # noqa: F811
    login(env, "bofh")
    page = env.get("/konto", headers=ORIGIN).text
    assert 'data-kcard="schnittstelle"' in page and "konto-schluessel.js" in page and 'href="/schnittstelle"' in page
    env.cookies.clear()
    o = {**ORIGIN, "origin": RIDE}
    env.post(RIDE + "/login", data={"user": "bofh", "password": "geheim12345"}, headers=o)
    page = env.get(RIDE + "/konto", headers=o).text
    assert "schnittstelle" not in page.lower() and "konto-schluessel" not in page
    prefs.put("olaf", {"konto": {"order": ["schnittstelle", "daten"], "at": 1}})


def test_anleitung(env):  # noqa: F811
    r = env.get("/schnittstelle", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and "/login" in r.headers["location"]
    login(env, "olaf")
    r = env.get("/schnittstelle", headers=ORIGIN)
    assert r.status_code == 200 and "noindex" in r.headers["x-robots-tag"]
    for pfad in ("orte", "fahrzeuge", "touren", "auftraege"):
        assert f"/api/v1/{pfad}" in r.text
    assert "https://tourakel.de/api/v1/touren" in r.text and "rueckfrage" in r.text
    qa = env.get("/schnittstelle", headers={**ORIGIN, "host": "tourakel-qa.localhost:8091"}).text
    assert "http://tourakel-qa.localhost:8091/api/v1/touren" in qa and "https://tourakel-qa" not in qa   # QA ohne TLS
    evil = env.get("/schnittstelle", headers={**ORIGIN, "host": 'tourakel"><script>x'})
    assert "<script>x" not in evil.text


def test_anleitungsvideo(env):  # noqa: F811
    """Nur nach der Anmeldung; Vorspulen (Safari verlangt Teilabrufe) klappt, und niemand packt den Film noch einmal."""
    film = "/static-tourakel/schnittstelle.mp4"
    assert env.get(film, headers=ORIGIN, follow_redirects=False).status_code == 303
    login(env, "olaf")
    page = env.get("/schnittstelle", headers=ORIGIN).text
    assert f'src="{film}?v=' in page and 'preload="none"' in page and "@@" not in page
    assert "youtu" not in page.lower() and "Piraten" not in page   # seit 1.1.0 ohne Band-Bezug
    r = env.get(film, headers={**ORIGIN, "range": "bytes=0-99", "accept-encoding": "gzip"})
    assert r.status_code == 206 and len(r.content) == 100 and r.content[4:8] == b"ftyp"
    assert r.headers["content-type"] == "video/mp4" and "content-encoding" not in r.headers
    assert env.get("/static-tourakel/schnittstelle.jpg", headers=ORIGIN).headers["content-type"] == "image/jpeg"


def test_beispiel_der_anleitung_ist_gueltig(ta):  # noqa: F811
    import api_v1
    a = ta.pruefen("olaf", json.loads(api_v1._mit_datum(api_v1.BEISPIEL)))
    assert a["speichern"] is False and a["nights"] == {"hours": 6, "km": 500, "stars": 4}


def test_halbe_unicode_zeichen_sind_422(v1):
    for raw in ('{"ziele": [{"ort": "\\ud800"}, {"ort": "Berlin"}]}', '{"\\ud800": 1}', '{"ziele": [], "fahrzeug": "\\ud800"}'):
        assert v1.post("/api/v1/touren", content=raw).status_code == 422


def test_prompt_passt_zur_pruefung():
    """Der Prompt darf nichts versprechen, was die Schnittstelle ablehnt: Beispiel, Felder und Grenzen."""
    import json

    import api_v1
    import planner
    import tourauftrag
    p = api_v1._mit_datum(api_v1.PROMPT)
    assert "@@" not in p
    beispiel = json.loads(p[p.index("\n{\n"):p.index("\n}\n") + 2])
    a = tourauftrag.pruefen("niemand", beispiel)
    assert [z["naechte"] for z in a["ziele"]] == [0, 2, 0] and a["start"] < a["ende"] and not a["speichern"]
    assert a["nights"] == {"hours": 6, "km": 500, "stars": 4}
    for text in (f"2 bis {planner.MAX_POINTS},", f"höchstens {tourauftrag.MAX_ZIEL} Zeichen", f"höchstens {tourauftrag.MAX_NAME} Zeichen",
                 f"naechte: 1 bis {tourauftrag.MAX_NAECHTE},", "stunden 2 bis 12, km 100 bis 1200", "(1 bis 5)"):
        assert text in p, text
