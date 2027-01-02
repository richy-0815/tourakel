"""1.6.4: Technik-Seite – ab welcher Auslastung der Server zu Hause nicht mehr reicht."""
import datetime as dt
import json

import kipppunkt
import main
import usage

JETZT = dt.datetime(2027, 1, 11, 0, 0)   # zehn volle Tage im Januar


def _buch(data_dir, ym, **u):
    (data_dir / "usage").mkdir(exist_ok=True)
    (data_dir / "usage" / f"{ym}.json").write_text(json.dumps({"users": {"olaf": {"days": [], **u}}}), encoding="utf-8")


def test_ohne_messwerte_gilt_der_richtwert(data_dir):
    k = kipppunkt.stand(JETZT)
    assert k["sek"] == 32 and not k["gemessen"] and k["kipp"] == 78 and k["heute"] == 0


def test_rechnet_mit_gemessenen_zeiten(data_dir):
    _buch(data_dir, "2027-01", plans=100, plan_sec=800, analyses=50, analyse_sec=100)
    k = kipppunkt.stand(JETZT)
    assert k["sek"] == 10 and k["gemessen"] and k["kipp"] == 252 and k["heute"] == 10


def test_dezember_zaehlt_nicht(data_dir):
    """Im Dezember 2026 wurden Planungen schon gezaehlt, ihre Dauer aber erst ab dem 27."""
    _buch(data_dir, "2026-12", plans=5000, plan_sec=10)
    k = kipppunkt.stand(JETZT)
    assert k["sek"] == 32 and k["heute"] == 0


def test_voriger_monat_zaehlt_mit(data_dir):
    _buch(data_dir, "2027-01", plans=310, plan_sec=3100)
    k = kipppunkt.stand(dt.datetime(2027, 2, 1, 0, 30))
    assert k["gemessen"] and k["sek"] == 10 and k["heute"] == 10


def test_kaputte_werte_und_ausreisser(data_dir):
    _buch(data_dir, "2027-01", plans="viele", plan_sec=None)
    assert kipppunkt.stand(JETZT)["sek"] == 32
    _buch(data_dir, "2027-01", plans=20, plan_sec=10**9)
    k = kipppunkt.stand(JETZT)
    assert k["sek"] == 300 and k["kipp"] >= 1 and k["max"] > k["kipp"]


def test_seite_zeigt_abschnitt_nur_bei_tourakel(data_dir):
    usage.add("olaf", "tourakel", plans=1, plan_sec=5)
    t, r = main._tech_html(True), main._tech_html(False)
    assert "Ab wann in die Cloud?" in t and "rund 40 €" in t and "rund 5 €" in t and "kipppunkt.js" in t
    assert "Ab wann in die Cloud?" not in r and "kipppunkt.js" not in r
    assert "@@" not in t and "@@" not in r
    for geheim in ("olaf", "Hetzner", "4,99", "Abo"):
        assert geheim not in t, geheim


def test_kacheln_und_aufklappen_auf_beiden_seiten(data_dir):
    for tourakel in (True, False):
        t = main._tech_html(tourakel)
        assert 'class="tk-facts"' in t and t.count("<details") == t.count("</details>") >= 4


def test_grafik_enthaelt_kein_html(data_dir, monkeypatch):
    """Live-Werte sind <span>s; in einem SVG beenden sie die Grafik, der Rest fehlte (bis 1.6.3)."""
    monkeypatch.setattr(main, "_live_values", lambda: {"regions": "159"})
    t = main._tech_html(True)
    svg = t[t.index('<svg class="flow"'):]
    svg = svg[:svg.index("</svg>")]
    assert "<span" not in svg and svg.count("<rect") == 5 and svg.count("<path") == 4


def test_gpx_uploads_verlaengern_die_planung_nicht(data_dir):
    """1.6.5: 300 reine Uploads machten aus 30 s je Planung 300 s und aus dem Kipppunkt 84 eine 8."""
    _buch(data_dir, "2027-01", plans=20, plan_sec=200, analyses=300, analyse_sec=6000)
    k = kipppunkt.stand(JETZT)
    assert k["sek"] == 30 and k["kipp"] == 84


def test_text_nennt_schnitt_und_grenzen_der_rechnung(data_dir):
    t = main._tech_html(True)
    assert ">im Schnitt</span>" in t and ">heute</span>" not in t and "ist nicht eingerechnet" in t
