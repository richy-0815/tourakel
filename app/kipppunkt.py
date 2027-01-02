"""Technik-Seite (1.6.4, #178): ab wie vielen Planungen pro Stunde der Server zu Hause nicht mehr reicht.

Grob gerechnet, als liefe eine Planung nach der anderen. Die Dauer kommt aus dem Verbrauchsbuch (usage.py), nur als Summe
ueber alle Logins. Bis genug gemessen ist, gilt ein Richtwert. Kosten aus der Preistabelle (costs.py).
Nur Tourakel: haengt ueber hooks „app.tech.tourakel“ an der Technik-Seite (1.6.5)."""

import datetime as dt
import math

import costs
import usage

RICHTWERT_S = 32       # lange Reise mit 9 Abschnitten, gemessen am 27.12.2026
MIN_PLANUNGEN = 20     # darunter sagt der Schnitt nichts
GRENZE = 0.7           # ab hier wird das Warten spuerbar
ERSTER_MONAT = "2027-01"   # davor zaehlte das Buch Planungen schon, ihre Dauer aber noch nicht durchgehend


def _zahl(u, key):
    v = u.get(key) if isinstance(u, dict) else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 else 0


def stand(now=None):
    """{sek, gemessen, kipp, heute, max}: Sekunden je Planung, Kipppunkt (Planungen pro Stunde), Planungen an einem
    durchschnittlichen Tag und Ende des Reglers."""
    now = now or dt.datetime.now()
    monat = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    vormonat = (monat - dt.timedelta(days=1)).replace(day=1)
    plans = plan_s = analysen = analyse_s = 0
    beginn = now
    for m in (vormonat, monat):
        ym = m.strftime("%Y-%m")
        if ym < ERSTER_MONAT:
            continue
        beginn = min(beginn, m)
        users = usage.month(ym)["users"]
        for u in (users.values() if isinstance(users, dict) else ()):
            plans += _zahl(u, "plans")
            plan_s += _zahl(u, "plan_sec")
            analysen += _zahl(u, "analyses")
            analyse_s += _zahl(u, "analyse_sec")
    gemessen = plans >= MIN_PLANUNGEN and plan_s > 0
    # eine Planung und eine Pruefung, je fuer sich gemittelt: reine GPX-Uploads verlaengern die Planung sonst scheinbar (1.6.5)
    schnitt = plan_s / plans + (analyse_s / analysen if analysen else 0) if gemessen else RICHTWERT_S
    je = min(300, max(1, round(schnitt)))
    kipp = max(1, math.floor(GRENZE * 3600 / je))
    tage = max(1.0, (now - beginn).total_seconds() / 86400)
    heute = max(1, round(plans / tage)) if plans else 0
    return {"sek": je, "gemessen": gemessen, "kipp": kipp, "heute": heute,
            "max": max(math.ceil(kipp * 1.5 / 10) * 10, heute)}


def kosten():
    """(zu Hause, Cloud) in Euro je Monat, grob gerundet: Strom + Hardware-Anteil bzw. Mietserver + Speicher."""
    fix = costs.compute({}, {}, costs.load_prices())
    return round(fix["home"]["fixed"]), round(fix["cloud"]["fixed"] / 10) * 10


def abschnitt(body):
    """Platzhalter im Abschnitt „Ab wann in die Cloud?“ der Technik-Seite fuellen: (Seite, Skripte)."""
    k = stand()
    home, cloud = kosten()
    basis = (f"Eine Planung samt Prüfung dauert im Schnitt {k['sek']} Sekunden" if k["gemessen"]
             else f"Wir nehmen {k['sek']} Sekunden je Planung an, so lange dauert eine lange Reise")
    werte = {"SEK": k["sek"], "KIPP": k["kipp"], "MAX": k["max"], "HEUTE": k["heute"], "HOME": home, "CLOUD": cloud, "BASIS": basis,
             "PCT": round(k["heute"] * k["sek"] / 36), "KPOS": round(k["kipp"] / k["max"], 3), "HPOS": round(k["heute"] / k["max"], 3)}
    for name, wert in werte.items():
        body = body.replace(f"@@{name}@@", str(wert))
    return body, ("static-tourakel/kipppunkt.js",)
