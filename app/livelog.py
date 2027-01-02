"""Log-Betrachter im Admin-Bereich (Ticket #149, seit v0.92.0): die Zugriffszeilen eines Logins zum Mitlesen.

Dieselben Aufrufe, die main.headers ins Zugriffslog schreibt – hier nur im Speicher, hoechstens 60 min und
MAX_JE_LOGIN Zeilen je App und Login. Nie auf der Platte (nicht in activity.json, nicht im Ereignis-Tagebuch).
Kennungen im Pfad werden zu „…“, Query-Teile kommen gar nicht erst an.
"""

import re
import threading
import time
from collections import deque

KEEP_S, MAX_JE_LOGIN = 3600, 200
# Abfragen, die die Oberflaeche bzw. Tourakel Navi von allein stellt
HINTERGRUND = ("/api/admin/activity", "/api/nav/ping")
_PARAM = re.compile(r"\{[^}]*\}")
_KENNUNG = re.compile(r"(?=[^/]*\d)[^/]{6,}|[^/]{24,}")
_lock = threading.Lock()
_zeilen = {}


def pfad(path, route=None):
    """Pfad ohne Kennungen: bekannte Route -> ihr Muster, sonst lange bzw. zifferige Teile kuerzen."""
    if route:
        return _PARAM.sub("…", route)
    return "/".join("…" if _KENNUNG.fullmatch(p) else p for p in path.split("/"))[:120]


def add(app, user, method, path, status, route=None, action=None):
    if not user or path in HINTERGRUND:
        return
    now, p = time.time(), pfad(path, route)
    with _lock:
        q = _zeilen.setdefault((app, user), deque(maxlen=MAX_JE_LOGIN))
        if q and (q[-1]["method"], q[-1]["path"], q[-1]["status"]) == (method, p, status):
            q[-1].update(t=now, n=q[-1]["n"] + 1)   # Wiederholung (z. B. regelmaessiges Nachfragen) in einer Zeile
        else:
            q.append({"t": now, "method": method, "path": p, "status": status, "action": action, "n": 1})


def prune():
    grenze = time.time() - KEEP_S
    with _lock:
        for k in list(_zeilen):
            q = _zeilen[k]
            while q and q[0]["t"] < grenze:
                q.popleft()
            if not q:
                del _zeilen[k]


def zeilen(app, user):
    """Neueste zuerst."""
    prune()
    with _lock:
        return [dict(z) for z in reversed(_zeilen.get((app, user), ()))]


def forget(user):
    with _lock:
        weg = [k for k in _zeilen if k[1] == user]
        for k in weg:
            del _zeilen[k]
    return bool(weg)


def reset_for_tests():
    with _lock:
        _zeilen.clear()
