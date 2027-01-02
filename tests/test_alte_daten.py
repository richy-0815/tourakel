"""Seit 1.6.0 schreibt die App ueberall „tourakel“. Dateien, Links und Anmeldungen mit dem Kuerzel bis 1.5.0 gelten weiter."""
import base64
import datetime as dt
import gzip
import json
import os
import time

import pytest

import apikeys
import auth
import events
import feedback
import namen
import notify
import prefs
import trips
import twofa
import usage
import web
from test_admin import env  # noqa: F401 – Fixture


def _lies(*teile):
    with open(os.path.join(os.environ["DATA_DIR"], *teile), encoding="utf-8") as f:
        return f.read()


def test_logins_werden_neu_geschrieben(env):  # noqa: F811
    with open(auth.USERS_FILE, encoding="utf-8") as f:
        d = json.load(f)
    d["users"]["alt"] = {"hash": auth.hash_pw("geheim12345"), "apps": ["ride", "rig"], "admin": {"apps": ["rig"], "groups": ["g"]}}
    with open(auth.USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f)
    auth._users["mtime"] = None
    assert auth.users()["alt"]["apps"] == ["ride", "tourakel"]
    assert auth.admin_scope(auth.users()["alt"])["apps"] == ["tourakel"]
    with auth.WRITE_LOCK:
        auth.save_users(auth.read_disk())
    with open(auth.USERS_FILE, encoding="utf-8") as f:
        roh = f.read()
    assert '"rig"' not in roh and json.loads(roh)["users"]["alt"]["admin"]["apps"] == ["tourakel"]
    assert auth.users()["alt"]["apps"] == ["ride", "tourakel"]


def test_tagebuch_verbrauch_rueckmeldung(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(events, "DIR", os.path.join(os.environ["DATA_DIR"], "events"))
    jetzt = dt.datetime(2026, 12, 31, 12)
    events.log("planung", "olaf", "tourakel", now=jetzt)
    assert '"app": "tourakel"' in _lies("events", "2026-12-31.jsonl")
    with open(os.path.join(events.DIR, "2026-12-31.jsonl"), "a", encoding="utf-8") as f:
        f.write('{"t": 1, "kind": "planung", "user": "olaf", "app": "rig"}\n')   # Zeile von vor dem Update am selben Tag
    assert [e["app"] for e in events.read_day(jetzt.date())] == ["tourakel", "tourakel"]
    usage.add("olaf", "tourakel", now=jetzt, plans=1)
    roh = _lies("usage", "2026-12.json")
    assert '"rig"' not in roh and '"tourakel"' in roh and usage.month("2026-12")["users"]["olaf"]["app"] == "tourakel"
    feedback._save([{"id": "a" * 12, "app": "tourakel", "t": "x"}])
    with open(feedback._path(), encoding="utf-8") as f:
        assert json.load(f)[0]["app"] == "tourakel"
    assert [x["id"] for x in feedback.items("tourakel")] == ["a" * 12]
    with open(feedback._path(), "w", encoding="utf-8") as f:
        json.dump([{"id": "b" * 12, "app": "rig", "t": "x"}], f)
    assert [x["id"] for x in feedback.items("tourakel")] == ["b" * 12]


def test_links_in_alten_mails_gelten(env):  # noqa: F811
    payload = "olaf|newsletter|rig"
    alt = f"{notify._b64(payload)}.{notify._sig(payload)}"
    assert notify.check(alt, "tourakel") == ("olaf", "newsletter")
    neu = notify.token("olaf", "newsletter", "tourakel")
    assert neu != alt and notify.check(neu, "tourakel") == ("olaf", "newsletter")
    with pytest.raises(notify.Invalid):
        notify.check(alt, "ride")
    with pytest.raises(notify.Invalid):
        notify.check(neu, "ride")


def test_konto_kachel(env):  # noqa: F811
    prefs.put("olaf", {"konto": {"order": ["daten", "rignavi"], "at": 5}})   # offene Seite von 1.4.0
    assert prefs.get("olaf")["konto"]["order"] == ["daten", "navi"]
    assert "rignavi" not in _lies("prefs", "olaf.json")
    with open(prefs._path("olaf"), "w", encoding="utf-8") as f:
        json.dump({"konto": {"order": ["rignavi", "daten"], "at": 6}}, f)
    assert prefs.get("olaf")["konto"]["order"] == ["navi", "daten"]


def test_gespeicherte_analyse(env):  # noqa: F811
    stops = [{"lat": 52.5, "lon": 13.4, "name": "A"}, {"lat": 51.7, "lon": 14.3, "name": "B"}]
    t = trips.save("olaf", {"name": "T", "stops": stops})
    trips.save_analysis("olaf", t["id"], "a" * 16, {"trip": True, "stages": [{"tourakel": {"steep": [1]}}], "tourakel": {"x": 1}})
    with gzip.open(trips._apath("olaf", t["id"]), "rt", encoding="utf-8") as f:
        assert '"rig"' not in f.read()
    soll = {"trip": True, "stages": [{"tourakel": {"steep": [1]}}], "tourakel": {"x": 1}}
    assert trips.load_analysis("olaf", t["id"])["result"] == soll
    with gzip.open(trips._apath("olaf", t["id"]), "wt", encoding="utf-8") as f:   # bis 1.5.0 gespeichert
        json.dump({"gpx_hash": "a" * 16, "result": {"trip": True, "stages": [{"rig": {"steep": [1]}}], "rig": {"x": 1}}}, f)
    assert trips.load_analysis("olaf", t["id"])["result"] == soll


def test_umgebung_und_schluessel(monkeypatch):
    monkeypatch.setenv("RA_APP", "rig")
    assert web.single_app() == "tourakel"
    monkeypatch.setenv("RA_APP", "tourakel")
    assert web.single_app() == "tourakel"
    monkeypatch.setenv("PUBLIC_RIG", "https://alt.example.org")
    assert namen.umgebung("PUBLIC_TOURAKEL", "x") == "https://alt.example.org"
    assert apikeys.PREFIXES == ("tourakel_", "rig_")


def test_users_cli_nimmt_altes_kuerzel_und_keine_tippfehler(env, capsys):  # noqa: F811
    import users
    assert users.main(["users.py", "add", "karl", "rig"]) == 0 and auth.users()["karl"]["apps"] == ["tourakel"]
    assert users.main(["users.py", "add", "kurt", "tourakl"]) == 1 and "kurt" not in auth.users()


@pytest.mark.parametrize("sid", ["", "ab" * 8])
def test_anmeldung_von_1_5_0_bleibt_gueltig(env, sid):  # noqa: F811
    """Cookie mit altem Kuerzel (bis 1.5.0, 30 Tage gueltig): nach dem Update weiter angemeldet, aber nie in der anderen App."""
    d = auth.read_disk()
    d["olaf"]["apps"] = ["ride", "tourakel"]
    with auth.WRITE_LOCK:
        auth.save_users(d)
    exp = int(time.time()) + 3600
    teile = ["olaf", "rig", str(exp), *([sid] if sid else [])]
    alt = base64.urlsafe_b64encode("|".join([*teile, auth._sig("olaf", "rig", str(exp), sid)]).encode()).decode()
    assert auth.read_cookie(alt, "tourakel") == "olaf" and auth.read_cookie(alt, "ride") is None
    neu, _ = auth.make_cookie("olaf", "tourakel", True)
    assert auth.read_cookie(neu, "tourakel") == "olaf" and auth.read_cookie(neu, "ride") is None
    assert auth._parse(neu)[1] == "tourakel"
    pend = f"olaf|rig|1|{exp}|{twofa._sig('pend', 'olaf', 'rig', 1, exp)}"   # mitten in der Zwei-Faktor-Anmeldung
    assert twofa.read_pending(base64.urlsafe_b64encode(pend.encode()).decode()) == ("olaf", "tourakel", True)


def test_newsletter_entwurf_bleibt(env):  # noqa: F811
    notify._save(notify._data("newsletter-draft-rig.json"), {"subject": "Halb fertig", "text": "x", "at": 1})
    assert notify.draft("tourakel")["subject"] == "Halb fertig" and notify.draft("ride")["subject"] == ""
    notify.save_draft("tourakel", "Neu", "y", "olaf")
    assert "Neu" in _lies("newsletter-draft-tourakel.json") and not os.path.exists(notify._data("newsletter-draft-rig.json"))
    notify.clear_draft("tourakel")
    assert notify.draft("tourakel")["subject"] == ""


def test_newsletter_verlauf_und_mail_stand_ziehen_um(env):  # noqa: F811
    notify._save(notify._data("newsletter-log-rig.json"), [{"at": 1, "subject": "Alt"}])
    notify._save(notify._data("mail-digest-rig.json"), {"last": "1.4.0"})
    assert notify.newsletter_log("tourakel")[0]["subject"] == "Alt" and notify.newsletter_log("ride") == []
    assert notify._digest("tourakel", [], "1.6.0")[0]["last"] == "1.4.0"
    assert sorted(n for n in os.listdir(os.environ["DATA_DIR"]) if n.startswith(("newsletter-", "mail-digest"))) == [
        "mail-digest-tourakel.json", "newsletter-log-tourakel.json"]


def test_umzug_ueberschreibt_nichts(env):  # noqa: F811
    """Nach einem Rueckfall gibt es beide Dateien: Die neue gilt, die alte bleibt liegen."""
    notify._save(notify._data("newsletter-draft-tourakel.json"), {"subject": "Neu", "text": "", "at": 2})
    notify._save(notify._data("newsletter-draft-rig.json"), {"subject": "Alt", "text": "", "at": 1})
    assert notify.draft("tourakel")["subject"] == "Neu" and "Alt" in _lies("newsletter-draft-rig.json")


def test_navi_datei_neuer_name_vor_altem(env, monkeypatch):  # noqa: F811
    ordner = os.path.join(os.environ["DATA_DIR"], "app")
    os.makedirs(ordner, exist_ok=True)
    assert namen.navi_datei("apk").endswith("/tourakel-navi.apk")      # nichts da: neuer Name
    for name in ("rignavi", "tourakel-navi"):                          # erst nur die alte, dann beide
        with open(os.path.join(ordner, f"{name}.apk"), "w", encoding="utf-8") as f:
            f.write(name)
        assert namen.navi_datei("apk") == os.path.join(ordner, f"{name}.apk")
