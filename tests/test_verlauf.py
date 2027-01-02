"""Verlauf je Login (0.100.0): Ereignis-Tagebuch als Zeitleiste, nur Oberadmin mit 2FA, nur gewaehlter Login und diese App."""
import datetime as dt

import pytest
from test_livelog import client, env, login  # noqa: F401 – env ist die gemeinsame Fixture

import events
import verlauf


@pytest.fixture(autouse=True)
def tagebuch(data_dir, monkeypatch):
    monkeypatch.setattr(events, "DIR", str(data_dir / "events-verlauf"))
    now = dt.datetime.now().replace(hour=12, minute=0)
    events.log("analyse", "olaf", "tourakel", now=now - dt.timedelta(days=2), name="harz.gpx", km=120.5)
    events.log("navi", "olaf", "tourakel", now=now, dest="Goslar")
    events.log("login", "-", "tourakel", now=now - dt.timedelta(days=1), ok=False, ip="1.2.3.4", device="Browser", tried="Olaf")
    events.log("planung", "olaf2", "tourakel", now=now, km=77)
    events.log("planung", "olaf", "ride", now=now, km=55)
    events.log("analyse", "olaf", "tourakel", now=now - dt.timedelta(days=200), name="uralt.gpx", km=1)


def test_nur_dieser_login_und_diese_app():
    a, o = login("bofh")
    r = a.get("/api/admin/verlauf/olaf", headers=o)
    v = r.json()
    assert [(e["art"], e["text"], e["ok"]) for e in v["eintraege"]] == [
        ("navi", "Goslar", True), ("login", "Fehlversuch · Browser · 1.2.3.4", False), ("analyse", "harz.gpx · 120.5 km", True)]
    assert v["gekuerzt"] is False and r.headers["cache-control"] == "no-store"
    assert [e["text"] for e in verlauf.eintraege("ride", "olaf")[0]] == ["55 km"]


def test_nur_oberadmin_mit_2fa():
    assert client().get("/api/admin/verlauf/olaf").status_code == 401
    for user in ("olaf", "gina"):
        c, o = login(user, mfa=user == "gina")
        assert c.get("/api/admin/verlauf/olaf", headers=o).status_code == 404
    c, o = login("bofh", mfa=False)
    assert c.get("/api/admin/verlauf/olaf", headers=o).status_code == 403
    a, o = login("bofh")
    assert a.get("/api/admin/verlauf/gibtsnicht", headers=o).status_code == 404


def test_gekuerzt(monkeypatch):
    monkeypatch.setattr(verlauf, "MAX", 2)
    rows, gekuerzt = verlauf.eintraege("tourakel", "olaf")
    assert len(rows) == 2 and gekuerzt
