"""1.0.0: Fußzeile nach Gruppen – auf der Startseite der App und allen Unterseiten dieselben Links."""
import os

import pytest

import main


@pytest.mark.parametrize("tourakel,ordner", [(False, "static-ride"), (True, "static-tourakel")])
def test_startseite_und_unterseiten_haben_dieselben_links(tourakel, ordner):
    with open(os.path.join(os.path.dirname(main.__file__), ordner, "index.html"), encoding="utf-8") as f:
        start = f.read()
    nav = main._foot_nav(tourakel)
    assert nav in start and nav in main._page(tourakel, "x", "y", "z")
    assert [g for g in ("Planen", "Hilfe", "Projekt", "Rechtliches") if f"<b>{g}</b>" in nav] == ["Planen", "Hilfe", "Projekt", "Rechtliches"]
    for ziel in ("/touren", "/ausflug", "/wellness", "/app.html", "/schnittstelle"):
        assert (f'href="{ziel}"' in nav) == tourakel, ziel
