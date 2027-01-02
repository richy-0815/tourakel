"""werkzeuge/wellness-webseiten.py (#159): Sauna-Saetze einordnen und Websites einstufen – ohne Netz."""
import importlib.util
import json
import os

import pytest

PFAD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "werkzeuge", "wellness-webseiten.py")
_spec = importlib.util.spec_from_file_location("wellness_webseiten", PFAD)
ww = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ww)


@pytest.mark.parametrize("satz,art", [
    ("Unsere Sauna ist geöffnet!", "eigen"),
    ("Die Sauna befindet sich direkt auf dem Platz.", "eigen"),
    ("Saunagang", "kurz"),
    ("Die Therme mit großer Saunalandschaft erreicht ihr schnell.", "fern"),
    ("Hallenbad und Sauna in 5 km", "fern"),
    ("Chalets mit eigener Sauna", "miet"),
    ("Sanitärgebäude ohne Sauna", "nein"),
])
def test_saetze(satz, art):
    assert [a for a, _ in ww.saetze(satz)] == [art]


def test_saetze_ohne_sauna():
    assert ww.saetze("Schöner Platz am See. Spielplatz und Kiosk.") == []


def _f(*arten):
    return [(a, a, f"https://x.de/{i}") for i, a in enumerate(arten)]


def test_stufe():
    assert ww.stufe("camping-see.de", False, _f("kurz", "eigen")) == "yes"
    assert ww.stufe("camping-see.de", False, _f("kurz", "satz")) == "likely"
    assert ww.stufe("camping-see.de", False, _f("eigen")) is None                    # ein Satz allein genuegt nicht
    assert ww.stufe("camping-see.de", False, _f("eigen", "kurz", "nein")) is None
    assert ww.stufe("camping-see.de", True, _f("eigen", "kurz")) is None              # Portal
    assert ww.stufe("tourismus-see.de", False, _f("eigen", "kurz")) is None           # Ort, nicht Platz
    assert ww.stufe("campspace.com", False, _f("eigen", "kurz")) is None


def test_auswerten_nimmt_beste_fundstelle():
    r = {"host": "camping-see.de", "portal": False, "plaetze": [["way", 5]], "funde": _f("kurz", "eigen")}
    assert ww.auswerten([r, {"host": "x", "plaetze": [["node", 1]], "fehler": "HTTP 404"}]) == {"w5": ["yes", "https://x.de/1"]}


def test_unterseiten_sauna_zuerst_nur_eigene_website():
    h = '<a href="/preise">Preise</a><a href="/w">Unsere Sauna</a><a href="https://fremd.de/sauna">Sauna</a><a href="/a.pdf">Sauna</a>'
    assert ww.unterseiten("https://x.de/", h) == ["https://x.de/w", "https://x.de/preise"]


def test_keine_internen_adressen():
    assert not ww.oeffentlich("127.0.0.1") and not ww.oeffentlich("10.0.0.1")


ALT = {"n1": ["yes", "https://alt.de/"], "w2": ["yes", "https://weg.de/"], "w5": ["likely", "https://x.de/1"]}


def _zeilen(*mehr):
    return [{"host": "camping-see.de", "portal": False, "plaetze": [["way", 5, "See @claude [x](y)"], ["way", 6, ""]], "funde": _f("kurz", "eigen")},
            {"host": "weg.de", "portal": False, "plaetze": [["way", 2, "Weg"]], "funde": []},
            *({"host": f"h{i}", "portal": False, "plaetze": [["node", 100 + i, ""]], "funde": []} for i in range(8)), *mehr]


TOT = {"host": "alt.de", "portal": False, "plaetze": [["node", 1, "Alt"]], "fehler": "HTTP 503"}


def test_abgleich_behaelt_nicht_erreichbare():
    neu = ww.abgleich(ALT, _zeilen(TOT) + [])
    assert neu == {"n1": ALT["n1"], "w5": ["yes", "https://x.de/1"], "w6": ["yes", "https://x.de/1"]}


@pytest.mark.parametrize("alt,zeilen", [
    (ALT, []),
    (ALT, _zeilen(*[TOT] * 5)),                                     # ein Drittel nicht erreichbar
    ({f"n{i}": ["yes", "https://x.de/"] for i in range(9)}, _zeilen()),   # Treffer eingebrochen
])
def test_abgleich_bricht_ab(alt, zeilen):
    with pytest.raises(SystemExit) as e:
        ww.abgleich(alt, zeilen)
    assert e.value.code == 3


def test_bericht():
    z = _zeilen(TOT)
    b = ww.bericht(ALT, ww.abgleich(ALT, z), z)
    assert "### Neu (1)\n- [ohne Namen](https://www.openstreetmap.org/way/6): laut Website – <https://x.de/1>" in b
    assert "### Weggefallen (1)\n- [Weg](https://www.openstreetmap.org/way/2): bisher laut Website" in b
    assert "wahrscheinlich → laut Website" in b and "@" not in b and "[x]" not in b   # OSM-Namen sind fremder Text
    assert ww.bericht(ALT, ALT, z) == ""


def test_hauptlauf_schreibt_nur_bei_aenderung(tmp_path, monkeypatch):
    ziel, roh, md = tmp_path / "w.json", tmp_path / "roh.jsonl", tmp_path / "b.md"
    ziel.write_text(json.dumps({"stand": "2026-01-01", "extra": [{"osm": "w9"}], "plaetze": ALT}), encoding="utf-8")
    roh.write_text("".join(json.dumps(z) + "\n" for z in _zeilen(TOT)), encoding="utf-8")
    monkeypatch.setattr(ww, "ZIEL", str(ziel))
    ww.main(["--nur-auswerten", str(roh), "--bericht", str(md)])
    d = json.loads(ziel.read_text(encoding="utf-8"))
    assert set(d["plaetze"]) == {"n1", "w5", "w6"} and d["extra"] == [{"osm": "w9"}] and d["stand"] != "2026-01-01"
    vorher = ziel.read_text(encoding="utf-8")
    md.unlink()
    ww.main(["--nur-auswerten", str(roh), "--bericht", str(md)])
    assert ziel.read_text(encoding="utf-8") == vorher and not md.exists()
