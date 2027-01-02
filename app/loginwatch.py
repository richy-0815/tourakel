"""Anmeldungen in den Telegram-Kanal melden (seit v0.31.1, vorübergehend – LOGIN_NOTIFY=0 schaltet ab).

Browser: jede erfolgreiche Anmeldung (und fehlgeschlagene, damit Durchprobieren auffaellt).
Tourakel Navi/iPad (Basic-Auth bei jeder Anfrage) und Browser mit gespeicherter Anmeldung (Cookie, 30 Tage):
nur das erste Mal je Benutzer + Geraeteart in 6 Stunden.
Telegram liegt ausserhalb der EU: deshalb ohne Benutzernamen und IP (seit 0.89.2) – beides steht im Admin-Bereich.
Zusaetzlich (seit 0.100.0) mit Benutzernamen als Mail an LOGIN_MAIL_TO, ein Postfach auf dem eigenen Server; leer = aus.
Versand als Mail an mail2telegram auf dem Server (wie CI-Meldungen und Tagesbericht) – im Hintergrund, nie blockierend.
"""

import logging
import os
import threading
import time

import namen
import mailer

log = logging.getLogger("loginwatch")

TO = os.environ.get("LOGIN_NOTIFY_TO", "telegram@app.internal")
APP_QUIET_S = 6 * 3600
_seen = {}
_lock = threading.Lock()
APP = namen.NAME


def enabled():
    return os.environ.get("LOGIN_NOTIFY", "0") == "1"


def mail_to():
    return os.environ.get("LOGIN_MAIL_TO", "").strip()


def _mail(subject, body):
    threading.Thread(target=mailer.send, args=(mail_to(), subject, body), kwargs={"headers": {"X-Analyzer-Log": "login"}},
                     daemon=True, name="loginmail").start()


def _melden(user, subject, body):
    """Telegram ohne Namen, eigenes Postfach mit Namen."""
    if enabled():
        _send(subject, body)
    if mail_to():
        name = " ".join(str(user).split())[:40]   # bei Fehlversuchen frei eingetippt: keine Zeilenumbrueche in den Betreff
        _mail(f"{subject}: {name}", f"{name} · {body}")


def _send(subject, body):
    threading.Thread(target=mailer.send, args=(TO, subject, body), daemon=True, name="loginwatch").start()


def login(user, app, ip, ok=True, device="Browser", detail=""):
    """Anmeldung ueber die Login-Seite."""
    if not (enabled() or mail_to()):
        return
    if ok:   # direkt danach kommt dieselbe Sitzung per Cookie – nicht nochmal als „wieder da“ melden
        with _lock:
            _seen[(user, "Browser")] = time.time()
    when = time.strftime("%d.%m. %H:%M")
    if ok:
        subj = f"🔑 Anmeldung bei {APP.get(app, app)}"
    else:
        subj = f"⚠️ Fehlgeschlagene Anmeldung bei {APP.get(app, app)}"
    # weder Name noch IP an Telegram (Drittland)
    _melden(user, subj, f"{when} · {device}{(' · ' + detail) if detail else ''}")


def app_seen(user, app, ip, ua):
    """Basic-Auth (Tourakel Navi Android/iPad, Skripte): nur erstes Auftauchen je Benutzer+Geraet in 6 h melden."""
    if not (enabled() or mail_to()) or not user:
        return
    ua = (ua or "").lower()
    device = ("Browser" if ua == "browser" else f"{namen.NAVI} Android" if "okhttp" in ua
              else f"{namen.NAVI} iPad/iPhone" if ("cfnetwork" in ua or namen.ALT_NAVI in ua) else "Programm")
    key = (user, device)
    now = time.time()
    with _lock:
        if now - _seen.get(key, 0) < APP_QUIET_S:
            return
        _seen[key] = now
    icon, verb = ("👀", "Wieder da (gespeicherte Anmeldung)") if device == "Browser" else ("📱", f"{device} genutzt")
    _melden(user, f"{icon} {verb} – {APP.get(app, app)}", f"{time.strftime('%d.%m. %H:%M')} · {device}")
