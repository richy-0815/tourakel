"""Gemerkte Strecken von „Route bevorzugen“ ueberstehen einen Neustart (0.91.1)."""
import json
import os

import pytest

import planner
import streckenwahl
from test_planner_variants import S, Z, flach, valhalla  # noqa: F401 – Fixtures


@pytest.fixture(autouse=True)
def leer(data_dir, monkeypatch):
    monkeypatch.setenv("VALHALLA_TAR", str(data_dir / "karte.tar"))
    monkeypatch.setattr(streckenwahl, "_mem", None)


def neustart():
    streckenwahl._mem = None


def test_nach_neustart_ohne_neue_rechnung(valhalla):  # noqa: F811
    pts, notes = planner.apply_prefer([S, Z], {}, "fast", prefer="short")
    n = len(valhalla)
    neustart()
    assert planner.apply_prefer([S, Z], {}, "fast", prefer="short") == (pts, notes)
    assert len(valhalla) == n


def test_planung_schon_passend_wird_auch_gemerkt():
    streckenwahl.put("k", (), None)
    neustart()
    assert streckenwahl.get("k") == ([], None)


def test_neue_karte_oder_neue_rechnung_gilt_nicht_mehr(data_dir, monkeypatch):
    streckenwahl.put("k", [{"keep": 1}], "x")
    (data_dir / "karte.tar").write_text("neu")
    assert streckenwahl.get("k") is None
    os.remove(data_dir / "karte.tar")
    assert streckenwahl.get("k")
    monkeypatch.setattr(streckenwahl, "_quelle", "anders")
    assert streckenwahl.get("k") is None


def test_laeuft_nach_sieben_tagen_ab_und_fliegt_raus(data_dir):
    streckenwahl.put("alt", [], None, now=1000)
    assert streckenwahl.get("alt", now=1000 + 6 * 86400) and streckenwahl.get("alt", now=1000 + 8 * 86400) is None
    streckenwahl.put("neu", [], None, now=1000 + 8 * 86400)
    assert len(json.loads((data_dir / "streckenwahl.json").read_text())) == 1


def test_hoechstens_max_eintraege(monkeypatch):
    monkeypatch.setattr(streckenwahl, "MAX", 3)
    for i in range(5):
        streckenwahl.put(str(i), [], None)
    assert [bool(streckenwahl.get(str(i))) for i in range(5)] == [False, False, True, True, True]


def test_kaputte_datei_und_kein_platz_stoeren_nicht(data_dir, monkeypatch):
    (data_dir / "streckenwahl.json").write_text('["kaputt"')
    assert streckenwahl.get("k") is None
    monkeypatch.setenv("DATA_DIR", str(data_dir / "gibtsnicht"))
    streckenwahl.put("k", [], "x")
    assert streckenwahl.get("k") == ([], "x")


def test_datei_nennt_keine_orte(data_dir, valhalla):  # noqa: F811
    planner.apply_prefer([S, Z], {}, "fast", prefer="short")
    text = (data_dir / "streckenwahl.json").read_text()
    assert "Start" not in text and "Ziel" not in text
    assert (data_dir / "streckenwahl.json").stat().st_mode & 0o077 == 0
