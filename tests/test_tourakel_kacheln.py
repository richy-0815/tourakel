"""Ticket #86: ruhigere Kacheln – eigenes Stylesheet nur auf der Tourakel-Hauptseite, Symbole statt Emoji in den Kopfzeilen."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
TOURAKEL = APP / "static-tourakel"


def _text(*teile):
    return APP.joinpath(*teile).read_text(encoding="utf-8")


def test_kacheln_css_nur_auf_der_tourakel_hauptseite_und_nach_v2():
    html = _text("static-tourakel", "index.html")
    assert html.index("/static/v2.css") < html.index("/static-tourakel/kacheln.css")
    assert "kacheln.css" not in _text("static-ride", "index.html")


def test_jedes_benutzte_symbol_ist_gezeichnet():
    html = _text("static-tourakel", "index.html")
    da = set(re.findall(r'<symbol id="i-(\w+)"', html))
    js = "".join(_text("static-tourakel", f) for f in ("tourakel.js", "einfach.js", "griff.js"))
    benutzt = set(re.findall(r'href="#i-(\w+)"', html)) | set(re.findall(r'\bico\("(\w+)"\)', js))
    assert benutzt == da


def test_kopfzeilen_und_reiter_ohne_emoji():
    html = _text("static-tourakel", "index.html")
    main = html[html.index('<main class="layout">'):html.index("</main>")]
    koepfe = re.findall(r"<h[23]>.*?</h[23]>", main) + re.findall(r'<button role="tab".*?</button>', main)
    assert len(koepfe) >= 12
    emoji = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")
    assert not [k for k in koepfe if emoji.search(k)]


def test_jede_kachel_hat_eine_kopfzeile():
    """Antippen/Ziehen (griff.js) braucht h2/h3/summary direkt in der Kachel; von tourakel.js/einfach.js gefüllte sind hier leer."""
    html = _text("static-tourakel", "index.html")
    for karte in ("upload", "planner", "vehicle", "result", "fuel", "water", "profile", "list", "rules", "quality"):
        m = re.search(rf'data-card="{karte}"[^>]*>\s*<(\w+)', html)
        assert m and m.group(1) in ("h2", "h3", "summary"), karte
