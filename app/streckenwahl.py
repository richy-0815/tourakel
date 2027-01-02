"""Gemerkte Entscheidungen von „Route bevorzugen“ (planner.apply_prefer). Je Abschnitt kostet die Wahl viele Anfragen an
den Routenplaner; seit 0.91.1 uebersteht sie einen Neustart (DATA_DIR/streckenwahl.json, vorher nur im Speicher).

Gilt nicht mehr, wenn sich die Rechnung (Quelltext) oder die Strassenkarte aendert, und hoechstens CACHE_DAYS. Die Datei
kennt keine Logins und keine Ortsnamen: Schluessel ist ein Hash, gespeichert sind nur die gesetzten Zwischenpunkte."""

import hashlib
import json
import logging
import os
import threading
import time

log = logging.getLogger("planner")

CACHE_DAYS = 7
MAX = 300
HERE = os.path.dirname(os.path.abspath(__file__))
QUELLEN = ("planner.py", "sprit.py", "grenzen.py", "grenzen.json")   # aendert sich davon etwas, wird neu gewaehlt
_lock = threading.Lock()
_mem = None   # {hash: [zeit, order, label]}, erst beim ersten Zugriff gelesen
_quelle = None


def _file():
    return os.path.join(os.environ.get("DATA_DIR", "/data"), "streckenwahl.json")


def karte():
    """Stand der Strassenkarte (Zeitstempel der Routing-Daten), 0 = unbekannt."""
    try:
        return int(os.path.getmtime(os.environ.get("VALHALLA_TAR", "/valhalla-data/valhalla_tiles.tar")))
    except OSError:
        return 0


def _stand():
    """Stand von Rechnung und Strassenkarte – Teil des Schluessels."""
    global _quelle
    if _quelle is None:
        h = hashlib.sha256()
        for name in QUELLEN:
            try:
                with open(os.path.join(HERE, name), "rb") as f:
                    h.update(f.read())
            except OSError:
                pass
        _quelle = h.hexdigest()
    return f"{_quelle}:{karte()}"


def _key(key):
    return hashlib.sha256(f"{_stand()}|{key}".encode()).hexdigest()


def _load():
    global _mem
    if _mem is None:
        try:
            with open(_file(), encoding="utf-8") as f:
                data = json.load(f)
            _mem = {k: v for k, v in data.items() if isinstance(v, list) and len(v) == 3 and isinstance(v[0], (int, float))
                    and isinstance(v[1], list)}
        except FileNotFoundError:
            _mem = {}
        except (OSError, ValueError, AttributeError) as e:
            log.warning("Gemerkte Strecken nicht lesbar, fange neu an: %s", e)
            _mem = {}
    return _mem


def get(key, now=None):
    """(order, label) oder None. order leer: die Planung war schon die passende Strecke."""
    now = now or time.time()
    with _lock:
        v = _load().get(_key(key))
    return (v[1], v[2]) if v and now - v[0] < CACHE_DAYS * 86400 else None


def put(key, order, label, now=None):
    now = now or time.time()
    with _lock:
        mem = _load()
        for k in [k for k, v in mem.items() if now - v[0] >= CACHE_DAYS * 86400]:
            del mem[k]
        k = _key(key)
        mem.pop(k, None)
        while len(mem) >= MAX:
            mem.pop(next(iter(mem)))   # die aeltesten zuerst
        mem[k] = [now, list(order), label]
        tmp = _file() + ".part"
        try:
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(mem, f)
            os.replace(tmp, _file())
        except OSError as e:   # gemerkt bleibt es bis zum Neustart trotzdem
            log.warning("Gemerkte Strecken nicht gespeichert: %s", e)


def clear():
    """Nur fuer Tests."""
    global _mem
    with _lock:
        _mem = {}
