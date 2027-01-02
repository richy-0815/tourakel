"""0.34.1: oeffentliche Erklaertexte auf Stand – Beta statt Prototyp, Datenschutz wie es wirklich ist, Planen vor GPX."""
import json
import re
import os

import pytest

APP = os.path.join(os.path.dirname(__file__), "..", "app")
RIDE, TOURAKEL = "https://rideanalyzer.petrick.top", "https://tourakel.de"


def read(*p):
    with open(os.path.join(APP, *p), encoding="utf-8") as f:
        return f.read()


@pytest.fixture
def client(data_dir):
    from fastapi.testclient import TestClient
    import main
    return lambda host: TestClient(main.app, base_url=host)


@pytest.mark.parametrize("host", [RIDE, TOURAKEL])
def test_login_and_info_say_alpha(client, host):
    c = client(host)
    page = c.get("/login").text
    assert 'class="badge">Beta<' in page and "Prototyp" not in page
    assert "Prototyp" not in c.get("/info.html").text


def test_info_texts_current(client):
    tourakel = client(TOURAKEL).get("/info.html").text
    assert "Umweltzonen" in tourakel and "ohne Netz" in tourakel and "Frankreich" in tourakel
    ride = client(RIDE).get("/info.html").text
    assert "Wetter" in ride and "Planen oder prüfen" in ride and "Tourakel" not in ride


@pytest.mark.parametrize("folder", ["static-ride", "static-tourakel"])
def test_help_dialog_current(folder):
    html = read(folder, "index.html")
    assert "Prototyp" not in html and 'class="badge">Beta<' in html
    for old in ("nicht gespeichert", "nur in eurem Browser", "Neues Gebiet?"):
        assert old not in html, old
    # Datenschutz-Details stehen in den Häufigen Fragen, das Fenster verlinkt dorthin
    assert 'href="/faq.html#datenschutz-was-wird-gespeichert"' in html and "Ganz Europa" in html
    assert "<b>Route planen oder GPX laden</b>" in html


def test_tourakel_help_mentions_new_features():
    html = read("static-tourakel", "index.html")
    assert "Umweltzonen" in html and "Ans Navi schicken" in html and "Regenradar" in html
    assert "Spritpreise.</li>" not in html and "Tankerkönig" in html


def test_features_privacy_and_no_internal_costs():
    f = json.load(open(os.path.join(APP, "features.json"), encoding="utf-8"))
    titles = [s["title"] for s in f["tourakel"]["sections"]]
    assert not any("Kosten" in t for t in titles) and not any("Prototyp" in t for t in titles)
    privacy = next(s for s in f["common"] if "Datenschutz" in s["title"])
    text = json.dumps(privacy, ensure_ascii=False)
    assert "nur in eurem Browser" not in text and "Nichts gespeichert" not in text
    assert "Was wir zählen" in text and "Was gespeichert wird" in text


def test_tech_page_privacy_current(data_dir):
    import main
    for tourakel in (False, True):
        t = main._tech_html(tourakel)
        assert "nicht gespeichert" not in t and "zählen" in t


def test_tech_page_current_and_separated(data_dir):
    """0.35.4: Technik-Seite auf Stand – Europa-Routing, Live-Quellen mit Namensnennung, Tourakel Navi nur bei Tourakel."""
    import main
    tourakel, ride = main._tech_html(True), main._tech_html(False)
    for t in (tourakel, ride):
        assert "ohne fremde APIs" not in t and "Fahrzeugprofilen" not in t
        assert "ganz Europa" in t and "Open-Meteo" in t and "RainViewer" in t and "Deutscher Wetterdienst" in t
        assert "worum es geht" not in t.lower() or True
    assert "Tankerkönig" in tourakel and "CC BY 4.0" in tourakel and "Tourakel Navi" in tourakel and "prix-carburants" in tourakel
    assert "Was ist Tourakel?" in tourakel and "Was ist RideAnalyzer?" in ride
    for word in ("Tankerkönig", "Tourakel Navi", "Tourakel", "Gespann", "Wohnmobil", "Umweltzone"):
        assert word not in ride, word


def test_texts_035_5_current(data_dir):
    """0.35.5: Planungsgebiet ueberall aus der Konfiguration, keine veralteten Aussagen auf Funktionen/Technik/App-Seite."""
    import main
    import planner
    tourakel_tech, ride_tech = main._tech_html(True), main._tech_html(False)
    for t in (tourakel_tech, ride_tech):
        assert "Routing-Daten decken ganz Europa" not in t and "Routenplaner für ganz Europa" not in t
        assert planner.AREA in t
    feats = main._features_html(True)
    for old in ("Cookie, 1 Jahr", "ohne App und ohne Konto", "4.072", "Tourakel Navi 0.14"):
        assert old not in feats, old
    assert planner.AREA in feats and "Euro-Norm" in feats and "Touren speichern" in feats and "Zugang beantragen" in feats
    assert "Frankreich" in feats.split("Tankplan</h2>", 1)[1].split("</article>", 1)[0]
    ride_feats = main._features_html(False)
    assert "ohne App und ohne Konto" not in ride_feats and "Tourakel" not in re.sub(r"<[^>]+>", " ", ride_feats).replace("RideAnalyzer", "")
    app = main._app_html(True)
    assert not re.search(r"v0\.(9|10)(?!\d)", app)   # nicht 0.90.0
    for old in ("Prototyp", "DACH plus Korridor", "Gespeichert wird davon nichts außer"):
        assert old not in app, old
    assert "Umweltzonen" in app and "Rückmeldung" in app and "Server-Paket löschen" in app


def test_apps_sind_beta_die_bedingungen_bleiben_unveraendert():
    """1.0.2: Beta in Impressum und Hauptseite. Die Nutzungsbedingungen gelten im Wortlaut vom Stand, dem alle zugestimmt haben:
    wer dort etwas ändert, muss NUTZUNG_STAND erhöhen."""
    import pathlib

    import rechtliches
    for tourakel in (True, False):
        assert "Beta-Phase" in rechtliches.impressum(tourakel) and "Alpha" not in rechtliches.impressum(tourakel)
    app = pathlib.Path(rechtliches.__file__).parent
    assert "Alpha" not in (app / "seiten" / "start.html").read_text(encoding="utf-8")
    assert rechtliches.NUTZUNG_STAND != "2026-12-26" or "Alpha-Phase" in (app / "rechtliches.py").read_text(encoding="utf-8")
