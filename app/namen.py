"""Namen der beiden Apps an einer Stelle (seit 1.0.5). Importiert nichts aus der App, damit jedes Modul es nutzen kann.

Tourakel hiess bis 1.0.x RigAnalyzer, die Navi-App RigNavi. Seit 1.5.0 heisst es auch im Code tourakel. Gespeichert
wird es seit 1.6.0 auch so. Das alte Kuerzel steht nur noch hier, damit aeltere Dateien, Links und Anmeldungen gelten (neu).
"""

import os

RIDE = "RideAnalyzer"
TOURAKEL = "Tourakel"
NAVI = "Tourakel Navi"    # die Navi-App dazu
NAME = {"ride": RIDE, "tourakel": TOURAKEL}

ALT = "rig"               # Kuerzel in gespeicherten Daten bis 1.5.0 und in der Umgebung bis 1.4.0
ALT_NAVI = "rignavi"      # Kachel in „Mein Konto“ und Dateiname der App bis 1.5.0
NAVI_DATEI = "tourakel-navi"

# Hostnamen, die mit einem dieser Namen beginnen, bedient Tourakel (auch QA und e2e); alles andere ist Ride
TOURAKEL_HOSTS = ("riganalyzer", "tourakel", "www.tourakel")
TOURAKEL_URL = "https://tourakel.de"
# Fruehere Adressen und www: Seiten ziehen um (web.umzug_ziel), Schnittstelle und App-Downloads antworten dort weiter
ALT_HOSTS = ("riganalyzer.petrick.top", "tourakel.petrick.top", "www.tourakel.de")
UMZUG_STATUS = 301   # dauerhaft, sonst zeigen Suchmaschinen weiter die alte Adresse; die Umleitung sendet no-store, Browser merken sie sich nicht

_OHNE_ARTIKEL = {"zum": "zu ", "beim": "bei ", "im": "in ", "den": "", "der": ""}


def neu(app):
    """Kuerzel aus einer Datei -> Kuerzel im Code."""
    return "tourakel" if app == ALT else app


def navi_datei(endung):
    """Pfad der Navi-App (apk) bzw. ihrer Versionsdatei (json); vor 1.6.0 abgelegte heissen noch wie frueher."""
    ordner = os.path.join(os.environ.get("DATA_DIR", "/data"), "app")
    neu_, alt = (os.path.join(ordner, f"{n}.{endung}") for n in (NAVI_DATEI, ALT_NAVI))
    return alt if not os.path.isfile(neu_) and os.path.isfile(alt) else neu_


def umgebung(name, vorgabe=""):
    """Umgebungsvariable; Einrichtungen von vor 1.5.0 nennen sie noch mit dem alten Kuerzel (PUBLIC_RIG)."""
    return os.environ.get(name) or os.environ.get(name.replace("TOURAKEL", ALT.upper())) or vorgabe


def _login(u):
    """Kopie eines Logins aus users.json mit neuen Kuerzeln in apps und admin.apps."""
    if not isinstance(u, dict):
        return u
    u = dict(u)
    if isinstance(u.get("apps"), list):
        u["apps"] = [neu(a) for a in u["apps"]]
    if isinstance(u.get("admin"), dict) and isinstance(u["admin"].get("apps"), list):
        u["admin"] = {**u["admin"], "apps": [neu(a) for a in u["admin"]["apps"]]}
    return u


def neu_logins(d):
    return {n: _login(u) for n, u in d.items()}


def neu_eintraege(eintraege):
    """Liste oder dict von Eintraegen mit Feld app -> gleiche Form mit neuem Kuerzel; die Vorlage bleibt."""
    def eins(e):
        return {**e, "app": neu(e["app"])} if isinstance(e, dict) and "app" in e else e
    return {k: eins(e) for k, e in eintraege.items()} if isinstance(eintraege, dict) else [eins(e) for e in eintraege]


def neu_ergebnis(res):
    """Gespeicherte Auswertung (auch Reise mit Etappen): Schluessel des Fahrzeug-Teils auf den neuen Namen, sonst unveraendert."""
    if isinstance(res, dict):
        if ALT in res and "tourakel" not in res:
            res["tourakel"] = res.pop(ALT)
        for s in res.get("stages") or []:
            neu_ergebnis(s)
    return res


def mit(wort, app):
    """„zum RideAnalyzer“, aber „zu Tourakel“: der neue Name steht ohne Artikel. Unbekannte App: beide Namen."""
    if app == "tourakel":
        return _OHNE_ARTIKEL[wort] + TOURAKEL
    return f"{wort} {NAME.get(app, f'{RIDE}/{TOURAKEL}')}"
