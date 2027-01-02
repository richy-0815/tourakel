"""Anmelden mit der Mailadresse statt des Benutzernamens (1.0.4)."""
import base64

import pytest
from test_register import UA, apply, env  # noqa: F401 – Fixture

import auth

PW = "geheim12345"


def add(**users):
    data = auth.read_disk()
    h = auth.hash_pw(PW)
    data.update({n: {"hash": h, "apps": ["tourakel"], **u} for n, u in users.items()})
    auth.save_users(data)


def login(c, user, pw=PW):
    return c.post("/login", data={"user": user, "password": pw}, headers=UA, follow_redirects=False)


@pytest.mark.parametrize("who", ["camper23", "camper@example.org", " Camper@Example.org "])
def test_name_und_mail(env, who):  # noqa: F811
    tourakel, _, _ = env
    add(camper23={"mail": "Camper@example.org"})
    r = login(tourakel, who)
    assert r.status_code == 303
    cookie = r.cookies[auth.COOKIE]
    me = tourakel.get("/api/me", headers={**UA, "cookie": f"{auth.COOKIE}={cookie}"}).json()
    assert me["user"] == "camper23"
    assert auth.read_disk()["camper23"]["last_login"]


def test_falsches_passwort_verraet_den_namen_nicht(env):  # noqa: F811
    tourakel, _, _ = env
    add(camper23={"mail": "camper@example.org"})
    r = login(tourakel, "camper@example.org", "falschfalsch")
    unbekannt = login(tourakel, "niemand@example.org", "falschfalsch")
    assert r.status_code == unbekannt.status_code == 401
    assert "camper23" not in r.text
    assert r.text.replace("camper@", "x@") == unbekannt.text.replace("niemand@", "x@")


def test_mail_mehrfach_vergeben_geht_nur_mit_namen(env):  # noqa: F811
    tourakel, _, _ = env
    add(eins={"mail": "wir@example.org"}, zwei={"mail": "wir@example.org"})
    assert login(tourakel, "wir@example.org").status_code == 401
    assert login(tourakel, "zwei").status_code == 303


def test_gesperrt_und_andere_app_bleiben_draussen(env):  # noqa: F811
    tourakel, ride, _ = env
    add(zu={"mail": "zu@example.org", "locked": True}, nurrig={"mail": "nurrig@example.org"})
    assert login(tourakel, "zu@example.org").status_code == 401
    assert login(ride, "nurrig@example.org").status_code == 401


def test_leere_mail_passt_auf_niemanden(env):  # noqa: F811
    add(ohne={"mail": ""}, ganzohne={})
    assert auth.login_name("") == "" and auth.login_name(None) == ""


def test_admin_braucht_weiter_den_zweiten_faktor(env, monkeypatch):  # noqa: F811
    import main
    tourakel, _, _ = env
    monkeypatch.setattr(main.twofa, "enabled", lambda user: user == "bofh")
    r = login(tourakel, "bofh@example.org")
    assert r.status_code == 303 and r.headers["location"].startswith("/zweiter-faktor")
    assert auth.COOKIE not in r.cookies


def test_hinweise_vor_der_freischaltung(env):  # noqa: F811
    tourakel, _, sent = env
    tourakel.post("/registrieren", data={"user": "neuling1", "mail": "neu@example.org", "pw": PW, "pw2": PW, "terms": "1"}, headers=UA)
    r = login(tourakel, "Neu@example.org")
    assert r.status_code == 403 and "bestätige zuerst" in r.text
    assert login(tourakel, "neu@example.org", "falschfalsch").status_code == 401
    apply(tourakel, sent, user="neuling2", mail="neu2@example.org", pw=PW, pw2=PW)
    r = login(tourakel, "neu2@example.org")
    assert r.status_code == 403 and "Freischaltung" in r.text


def test_navi_mit_mail(env):  # noqa: F811
    add(camper23={"mail": "camper@example.org"})

    def basic(user, pw=PW):
        return auth.basic_user("Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode(), "tourakel")
    assert basic("camper@example.org") == basic("Camper23") == "camper23"
    assert basic("camper@example.org", "falsch") is None


def test_seite_nennt_beides(env):  # noqa: F811
    tourakel, ride, _ = env
    for c in (tourakel, ride):
        assert "Benutzername oder Mailadresse" in c.get("/login", headers=UA).text
    assert "Benutzername, Mailadresse oder Passwort" in login(tourakel, "x", "y").text
