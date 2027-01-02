"""Verlauf eines Logins im Admin-Bereich (seit v0.100.0): das Ereignis-Tagebuch (events.py, 90 Tage) als Zeitleiste.
Liest nur, was ohnehin gespeichert ist – hier wird nichts zusaetzlich protokolliert."""

import datetime as dt

import namen
import events

MAX = 2000
ART = {"login": "Anmeldung", "logout_all": "Überall abgemeldet", "analyse": "Analyse", "analyse_fehler": "Analyse fehlgeschlagen",
       "beispiel": "Beispiel", "planung": "Planung", "navi": "Navi-Ziel", "apk": f"{namen.NAVI} geladen", "bewertung": "Bewertung"}


def _details(e):
    kind = e["kind"]
    if kind == "login":
        teile = [None if e.get("ok") else "Fehlversuch", e.get("device"), e.get("ip")]
    elif kind == "analyse":
        teile = [e.get("name"), f"{e['km']} km" if e.get("km") is not None else None]
    elif kind == "analyse_fehler":
        teile = [e.get("name"), e.get("msg")]
    elif kind == "planung":
        teile = [f"{e['km']} km" if e.get("km") is not None else None]
    else:
        teile = [e.get("name") or e.get("dest") or e.get("platz")]
    return " · ".join(str(t) for t in teile if t)


def _gehoert(e, app, name):
    if e.get("kind") not in ART or e.get("app") != app:
        return False
    wer = e.get("tried") if e["kind"] == "login" and not e.get("ok") else e.get("user")
    return str(wer or "").strip().lower() == name.lower()


def eintraege(app, name, today=None):
    """-> (Eintraege neueste zuerst, gekuerzt?)"""
    today = today or dt.date.today()
    out = []
    for i in range(events.KEEP_DAYS + 1):
        tag = today - dt.timedelta(days=i)
        treffer = [e for e in events.read_day(tag) if _gehoert(e, app, name)]
        for e in sorted(treffer, key=lambda e: e["t"], reverse=True):
            if len(out) >= MAX:
                return out, True
            out.append({"t": e["t"], "tag": tag.isoformat(), "art": e["kind"], "titel": ART[e["kind"]], "text": _details(e),
                        "ok": e["kind"] != "analyse_fehler" and e.get("ok") is not False})
    return out, False
