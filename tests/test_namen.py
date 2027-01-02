"""Namen der Apps an einer Stelle (seit 1.0.5): namen.py haengt von nichts ab, der neue Host gehoert schon zu Tourakel."""
import ast
import os

import pytest

import web

APP = os.path.join(os.path.dirname(__file__), "..", "app")


@pytest.mark.parametrize("host,app", [
    ("tourakel.petrick.top", "tourakel"), ("Tourakel.petrick.top", "tourakel"), ("tourakel.petrick.top:443", "tourakel"),
    ("riganalyzer.petrick.top", "tourakel"), ("tourakel.de", "tourakel"), ("www.tourakel.de", "tourakel"), ("WWW.Tourakel.de:443", "tourakel"),
    ("tourakel-qa.localhost:8091", "tourakel"),
    ("rideanalyzer.petrick.top", "ride"), ("www.evil.example", "ride"), ("evil.example", "ride"), ("", "ride"), (None, "ride"),
])
def test_app_je_host(host, app):
    assert web.app_of_host(host) == app


def test_namen_importiert_nichts():
    """Sonst drohen Kreis-Importe mit web und mailer."""
    with open(os.path.join(APP, "namen.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    assert [a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names] == ["os"]


def test_alle_nutzen_dieselben_namen():
    import feedback
    import hauptseite
    import loginwatch
    import mailer
    import namen
    assert mailer.APP_NAME == feedback.APP == loginwatch.APP == namen.NAME
    assert hauptseite.NAME == namen.TOURAKEL
