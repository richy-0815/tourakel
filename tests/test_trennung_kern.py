"""Trennung Ride/Tourakel, Phase 1 (seit 0.46.4): der Kern importiert keine Tourakel-Module.

Tourakel-Teile haengen sich ueber hooks.py ein (Anmeldung in tourakel_ext.py). Neue Module zaehlen automatisch zum Kern –
wer ein Tourakel-Modul anlegt, traegt es in TOURAKEL ein.
"""

import ast
import os

import pytest

APP = os.path.join(os.path.dirname(__file__), "..", "app")

TOURAKEL = {"tourakel", "hauptseite", "sondermaut", "passsperren",
       "tourakel_ext", "tourakel_routes", "trips", "package", "corridor", "mapextract", "reisedaten", "shares", "fuelkinds", "fuelprice", "fuelprice_dk",
       "fuelprice_eu", "fuelprice_nordic", "frcamps", "navpois", "traffic", "reviews", "shops", "shops_build", "wellness", "mapillary", "platzlaenge", "fotos",
       "touren", "touren_web", "wellness_web", "ausflug", "ausflug_web", "quota", "api_v1", "tourauftrag", "tourjson", "kipppunkt"}
ENTRY = {"main"}   # Einstieg; selbst ohne Tourakel-Importe (Tourakel ueber hooks: app.router.tourakel, app.start …)


def _modules():
    return {f[:-3] for f in os.listdir(APP) if f.endswith(".py")}


def _imports(mod):
    tree = ast.parse(open(os.path.join(APP, mod + ".py"), encoding="utf-8").read())
    out = set()
    for n in ast.walk(tree):   # auch Importe innerhalb von Funktionen
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            out.add(n.module.split(".")[0])
    return out


def test_tourakel_liste_ist_aktuell():
    assert TOURAKEL <= _modules(), f"TOURAKEL nennt Module, die es nicht gibt: {sorted(TOURAKEL - _modules())}"


@pytest.mark.parametrize("mod", sorted(_modules() - TOURAKEL))
def test_kern_importiert_kein_tourakel_modul(mod):
    bad = _imports(mod) & (TOURAKEL | ENTRY)
    assert not bad, f"Kern-Modul {mod} importiert {sorted(bad)} – ueber hooks.py anmelden statt importieren"


@pytest.mark.parametrize("mod", sorted(TOURAKEL))
def test_tourakel_importiert_main_nicht(mod):
    """Seit 0.46.6: Tourakel-Module haengen am Kern, nicht am Einstieg (main bedient bis Phase 2 beide Apps)."""
    assert "main" not in _imports(mod), f"Tourakel-Modul {mod} importiert main"


@pytest.fixture
def ohne_erweiterungen(monkeypatch):
    import hooks
    monkeypatch.setenv("RA_EXTENSIONS", "")
    monkeypatch.setattr(hooks, "_hooks", {})
    monkeypatch.setattr(hooks, "_loaded", None)
    return hooks


def test_hooks_laedt_tourakel_ext_als_voreinstellung(monkeypatch):
    import hooks
    import tourakel
    monkeypatch.delenv("RA_EXTENSIONS", raising=False)
    assert hooks.extensions() == ("tourakel_ext",)
    assert hooks.one("analyze.vehicle") is tourakel.collect


def test_hooks_fehlendes_modul_ist_ein_fehler(monkeypatch):
    import hooks
    monkeypatch.setenv("RA_EXTENSIONS", "gibt_es_nicht")
    monkeypatch.setattr(hooks, "_loaded", None)
    with pytest.raises(ImportError):
        hooks.all_("purge.user")


def test_hooks_doppelt_belegt(ohne_erweiterungen):
    hooks = ohne_erweiterungen
    hooks.add("x", len)
    hooks.add("x", len)   # dieselbe Funktion zaehlt einmal
    assert hooks.one("x") is len
    hooks.add("x", str)
    with pytest.raises(RuntimeError):
        hooks.one("x")


def test_kern_ohne_tourakel_meine_daten_und_loeschen(ohne_erweiterungen, data_dir):
    import mydata
    import purge
    out = mydata.export("olaf")
    assert "touren" not in out and "konto" in out and "verbrauch" in out
    labels = [x["label"] for x in mydata.overview("olaf", "tourakel")["gespeichert"]]
    assert "Touren" not in labels and "Konto" in labels
    assert "Touren" not in purge.purge_user("olaf")


def test_tourakel_teile_nur_in_der_tourakel_uebersicht(data_dir):
    import mydata
    ride = [x["label"] for x in mydata.overview("olaf", "ride")["gespeichert"]]
    tourakel = [x["label"] for x in mydata.overview("olaf", "tourakel")["gespeichert"]]
    assert "Touren" not in ride and "Touren" in tourakel and "Fahrzeugprofile" in tourakel
    werte = [x["label"] for x in mydata.overview("olaf", "tourakel")["monat"]["werte"]]
    assert "Navi-Routen" in werte
    assert "Navi-Routen" not in [x["label"] for x in mydata.overview("olaf", "ride")["monat"]["werte"]]
    assert {"touren", "platz_bewertungen", "geteilte_touren"} <= set(mydata.export("olaf"))


# ---------------------------------------------------------------- je App eine eigene FastAPI-App
def test_app_tourakel_parameter_schaltet_nicht_mehr_um():
    """Vorher machte "?app=tourakel" eine Ride-Anfrage zur Tourakel-Anfrage (Review 13.11.2026). Jetzt zaehlt nur der Host."""
    import main
    from fastapi.testclient import TestClient
    c = TestClient(main.app, base_url="https://rideanalyzer.petrick.top")
    assert "<title>RideAnalyzer" in c.get("/login?app=tourakel").text


def test_profil_geht_vor_host():
    """Phase 2: ein Container startet nur create_app(<app>) – die App weiss selbst, wer sie ist."""
    import main
    from fastapi.testclient import TestClient
    tourakel = TestClient(main.create_app("tourakel"), base_url="https://rideanalyzer.petrick.top")
    assert "<title>Tourakel" in tourakel.get("/login").text
    ride = TestClient(main.create_app("ride"), base_url="https://tourakel.de")
    assert "<title>RideAnalyzer" in ride.get("/login").text


def test_tourakel_router_nur_in_der_tourakel_app():
    import main
    import tourakel_routes
    ride, tourakel = main.create_app("ride"), main.create_app("tourakel")

    def has(app):
        return any(getattr(r, "original_router", None) is tourakel_routes.tourakel or getattr(r, "path", None) == "/api/trips"
                   for r in app.router.routes)
    assert has(tourakel) and not has(ride)


def test_host_verteiler():
    import web
    assert web.app_of_host("tourakel-qa.example.org") == "tourakel"
    assert web.app_of_host("tourakel.localhost:8766") == "tourakel"
    assert web.app_of_host("rideanalyzer.petrick.top") == "ride"
    assert web.app_of_host("evil.example") == "ride" and web.app_of_host("") == "ride"
