"""Die Erlaubnisliste in prefs.py kennt jeden Reiter und jede Kartenebene der Tourakel-Hauptseite (sonst 422 beim Speichern)."""
import re
from pathlib import Path

import pytest

import prefs

SEITE = (Path(__file__).resolve().parent.parent / "app" / "static-tourakel" / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize(("attr", "liste"), [("data-tab", prefs.TABS), ("data-m", prefs.LAYERS)])
def test_listen_decken_die_seite(attr, liste):
    namen = set(re.findall(rf'{attr}="([^"]+)"', SEITE))
    assert namen, attr
    assert namen == set(liste)


@pytest.mark.parametrize("name", ["shop", "way", "wellness"])
def test_reiter_und_ebene_werden_gespeichert(data_dir, name):
    ui = {"tab": name, "layers": ["issues", name], "at": 5}
    assert prefs.put("olaf", {"ui": ui})["ui"] == ui
    assert prefs.get("olaf")["ui"] == ui
