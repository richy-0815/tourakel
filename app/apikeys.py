"""Schluessel fuer die Schnittstelle /api/v1 (seit 1.0.0, nur Tourakel).

Je Konto bis zu MAX Schluessel, vom Nutzer selbst angelegt und geloescht. Gespeichert ist nur der SHA-256-Wert
(der Schluessel hat 32 Byte Zufall, ein langsamer Hash bringt nichts). Jeder Eintrag haengt am aktuellen Passwort-Hash
des Kontos: Ein neues Passwort macht alle Schluessel wertlos, egal auf welchem Weg es gesetzt wurde."""

import datetime as dt
import hashlib
import json
import logging
import os
import secrets
import tempfile
import threading

import auth
import namen

log = logging.getLogger("apikeys")
MAX = 5
MAX_NAME = 40
PREFIX = "tourakel_"
PREFIXES = (PREFIX, f"{namen.ALT}_")   # altes Kuerzel: bis 1.1.2 vergeben, gilt weiter
USED_EVERY_S = 3600   # „zuletzt benutzt“ hoechstens einmal je Stunde schreiben
_lock = threading.RLock()


class KeyError_(ValueError):
    """Fehler mit Text fuer die Seite."""


def _file():
    return os.path.join(os.environ.get("DATA_DIR", "/data"), "apikeys.json")


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _load(strict=False):
    """strict (vor dem Schreiben): eine unlesbare Datei ist ein Fehler – sonst ueberschriebe der naechste neue Schluessel alle anderen."""
    try:
        with open(_file(), encoding="utf-8") as f:
            data = json.load(f)
        return data["keys"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("Schluessel nicht lesbar: %s", e)
        if strict:
            raise KeyError_("Die Schlüssel sind gerade nicht lesbar – bitte schreibt uns eine Rückmeldung.") from None
        return []


def _save(keys):
    path = _file()
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".apikeys")   # mkstemp: 0600
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"keys": keys}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _valid(k):
    """Gehoert der Schluessel noch zum heutigen Passwort des Kontos?"""
    u = auth.users().get(k["user"])
    return bool(u) and k["pw"] == _sha(u.get("hash", ""))


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _out(k):
    return {f: k.get(f) for f in ("id", "name", "created", "used")}


def create(user, name):
    """-> {id, name, created, key}; den Schluessel selbst gibt es nur hier."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    name = name.encode("utf-8", "ignore").decode()   # halbe Unicode-Zeichen weg
    if not 1 <= len(name) <= MAX_NAME:
        raise KeyError_(f"Bitte einen Namen mit höchstens {MAX_NAME} Zeichen angeben.")
    key = PREFIX + secrets.token_urlsafe(32)
    with _lock:
        keys = [k for k in _load(strict=True) if _valid(k)]
        if sum(1 for k in keys if k["user"] == user) >= MAX:
            raise KeyError_(f"Mehr als {MAX} Schlüssel gehen nicht – bitte erst einen löschen.")
        k = {"id": secrets.token_hex(4), "user": user, "name": name, "created": _now(), "used": None,
             "sha": _sha(key), "pw": _sha(auth.users()[user]["hash"])}
        _save([*keys, k])
    return {"id": k["id"], "name": name, "created": k["created"], "key": key}


def list_(user):
    with _lock:
        return [_out(k) for k in _load() if k["user"] == user and _valid(k)]


def delete(user, key_id):
    with _lock:
        keys = _load(strict=True)
        rest = [k for k in keys if not (k["user"] == user and k["id"] == key_id)]
        if len(rest) == len(keys):
            return False
        _save([k for k in rest if _valid(k)])
    return True


def forget_user(user):
    """Konto geloescht."""
    with _lock:
        keys = _load(strict=True)
        rest = [k for k in keys if k["user"] != user]
        if len(rest) == len(keys):
            return False
        _save(rest)
    return True


def user_of(key, app):
    """Schluessel -> Benutzername oder None (unbekannt, altes Passwort, Konto gesperrt, App nicht erlaubt)."""
    if app != "tourakel" or not isinstance(key, str) or not key.startswith(PREFIXES):
        return None
    sha = _sha(key)
    with _lock:
        keys = _load()
        k = next((x for x in keys if x["sha"] == sha), None)
        if not k or not _valid(k):
            return None
        u = auth.users()[k["user"]]
        if u.get("locked") or app not in u.get("apps", []):
            return None
        now = dt.datetime.now()
        if not k["used"] or (now - dt.datetime.fromisoformat(k["used"])).total_seconds() >= USED_EVERY_S:
            k["used"] = _now()
            _save(keys)
        return k["user"]
