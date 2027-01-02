"""Touraufträge der Schnittstelle /api/v1 (seit 1.0.0, nur Tourakel).

Ein Auftrag ist eine Zielliste (Adressen oder Koordinaten). Ein einzelner Hintergrund-Thread loest die Orte auf, plant mit dem
vorhandenen Planer und speichert auf Wunsch eine NEUE Tour. Ist ein Ort unklar, wird nichts geplant: Das Programm bekommt die
Treffer und schickt den Auftrag mit Koordinaten neu. Alles liegt nur im Speicher – nach einem Neustart sind Auftraege weg."""

import datetime as dt
import logging
import math
import queue
import secrets
import threading
import time

import auth
import events
import grenzen
import jobqueue
import nights
import planner
import prefs
import trips
import usage

log = logging.getLogger("tourauftrag")

OFFEN_JE_KONTO, OFFEN_GESAMT = 2, 20
JE_STUNDE, JE_TAG = 10, 50
AUFHEBEN_S = 3600
AUFRAEUMEN_S = 60       # so oft sieht der Thread auch ohne Auftraege nach abgelaufenen Ergebnissen
GEO_VERSUCHE, GEO_WARTEN_S = 30, 2.0
NAH_KM = 5.0            # so nah beieinander gelten zwei Treffer als derselbe Ort
WICHTIGER = 0.2         # … und so viel wichtiger (Nominatim) muss der erste Treffer sonst sein
MAX_NAME, MAX_ZIEL = 80, 120
MAX_NAECHTE = 30        # wie NIGHTS_MAX in static-tourakel/aufenthalt.js
MAX_AUFENTHALT = 1440   # Minuten, wie planner.stay_min
VORAUS_TAGE = 1095      # Startdatum hoechstens so weit voraus
# wie DEFAULTS in static-tourakel/tourakel.js (tests/test_tourauftrag.py vergleicht)
STANDARD = {"height": 2.87, "width": 2.33, "length": 7.43, "weight": 3.5, "zgg": 3.5, "axle": 2.0, "trailer": False,
            "tempo100": False, "vmax": 110, "tank": 90, "cons": 11.5}
ART = {"caravan_site": "Stellplatz", "camp_site": "Campingplatz"}
PASST = {"ok": "ja", "likely": "wahrscheinlich"}


class AuftragError(ValueError):
    """Auftrag ungueltig – Text fuer das Programm."""


class Voll(Exception):
    """Grenze erreicht; retry = Sekunden bis zum naechsten Versuch."""

    def __init__(self, text, retry):
        super().__init__(text)
        self.retry = max(1, math.ceil(retry))


def jetzt():
    return time.time()


# ---------------------------------------------------------------- Auftrag pruefen
def _objekt(v, name, felder):
    if not isinstance(v, dict):
        raise AuftragError(f"{name}: hier gehört ein Objekt hin.")
    fremd = sorted(str(k) for k in set(v) - set(felder))
    if fremd:
        raise AuftragError(f"{name}: unbekanntes Feld „{fremd[0][:40]}“. Erlaubt: {', '.join(felder)}.")
    return v


def _zahl(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:   # NaN faellt durch den Vergleich
        raise AuftragError(f"{name}: Zahl von {lo} bis {hi}.")
    return v


def _text(v, hoechstens, name):
    if v is None:
        return None
    v = " ".join(v.split()) if isinstance(v, str) else None
    if v is None or len(v) > hoechstens:
        raise AuftragError(f"{name}: Text mit höchstens {hoechstens} Zeichen.")
    return v or None


def _ja(v, name):
    if v is None:
        return False
    if not isinstance(v, bool):
        raise AuftragError(f"{name}: true oder false.")
    return v


def _datum(v, feld):
    """Tag JJJJ-MM-TT, ab heute."""
    if v is None:
        return None
    try:
        tag = dt.date.fromisoformat(v) if isinstance(v, str) and len(v) == 10 else None
    except ValueError:
        tag = None
    if tag is None:
        raise AuftragError(f"{feld}: Datum als JJJJ-MM-TT, zum Beispiel 2027-05-14.")
    if tag < dt.date.today():
        raise AuftragError(f"{feld}: Das Datum liegt in der Vergangenheit.")
    if (tag - dt.date.today()).days > VORAUS_TAGE:
        raise AuftragError(f"{feld}: höchstens drei Jahre im Voraus.")
    return tag.isoformat()


def _ende(v, start):
    """Spaetester Tag am letzten Ziel bzw. zurueck; braucht das Startdatum."""
    ende = _datum(v, "ende")
    if ende and not start:
        raise AuftragError("ende: geht nur zusammen mit „start“.")
    if ende and ende < start:
        raise AuftragError("ende: Das Ende liegt vor dem Start.")
    return ende


def _naechte(z, wo):
    """„nacht“: true heisst eine Nacht, „naechte“ sagt, wie viele -> 0 bis MAX_NAECHTE"""
    n, nacht = z.get("naechte"), _ja(z.get("nacht"), f"{wo}, nacht")
    if n is None:
        return int(nacht)
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_NAECHTE:
        raise AuftragError(f"{wo}, naechte: ganze Zahl von 1 bis {MAX_NAECHTE}.")
    if z.get("nacht") is False:
        raise AuftragError(f"{wo}: „nacht“: false und „naechte“ widersprechen sich.")
    return n


def _ziel(z, n):
    wo = f"Ziel {n}"
    _objekt(z, wo, ("ort", "lat", "lon", "name", "nacht", "naechte", "ankunft", "aufenthalt", "autobahn"))
    ort = _text(z.get("ort"), MAX_ZIEL, f"{wo}, ort")
    punkt = z.get("lat") is not None or z.get("lon") is not None
    if bool(ort) == punkt:
        raise AuftragError(f"{wo}: entweder „ort“ oder „lat“ und „lon“ angeben.")
    out = {"name": _text(z.get("name"), MAX_ZIEL, f"{wo}, name"), "naechte": _naechte(z, wo)}
    if z.get("ankunft") is not None:   # fester Termin (1.5.0): an diesem Tag muesst ihr dort sein
        if not out["naechte"]:
            raise AuftragError(f"{wo}: „ankunft“ gilt nur für Ziele mit „naechte“.")
        out["ankunft"] = _datum(z["ankunft"], f"{wo}, ankunft")
    if z.get("aufenthalt") is not None:   # Pause unterwegs in Minuten (1.2.0)
        out["aufenthalt"] = round(_zahl(z["aufenthalt"], 1, MAX_AUFENTHALT, f"{wo}, aufenthalt"))
        if out["naechte"]:
            raise AuftragError(f"{wo}: „aufenthalt“ gilt nur für Ziele ohne Nacht.")
    if z.get("autobahn") is not None:   # Weg bis hierher, sonst gilt „meiden, autobahn“ (1.2.0)
        out["mode"] = "fast" if _ja(z["autobahn"], f"{wo}, autobahn") else "noway"
    if ort:
        if len(ort) < 2:
            raise AuftragError(f"{wo}, ort: mindestens 2 Zeichen.")
        return {**out, "ort": ort}
    return {**out, "lat": float(_zahl(z.get("lat"), -90, 90, f"{wo}, lat")), "lon": float(_zahl(z.get("lon"), -180, 180, f"{wo}, lon"))}


def fahrzeug(user, name=None):
    """-> (Masse, Hinweis oder None). Ohne Namen das aktive Profil; Konto ohne Profile: Standardmasse."""
    pr = prefs.get(user).get("profiles") or {}
    profile = pr.get("profiles") or {}
    if name is not None and not isinstance(name, str):
        raise AuftragError("fahrzeug: Name eines Fahrzeugprofils.")
    wahl = name or pr.get("active")
    if wahl in profile:
        return {**STANDARD, **profile[wahl]}, None
    if name and (profile or name != "Standard"):
        raise AuftragError(f"Fahrzeugprofil „{name[:40]}“ gibt es nicht. Vorhanden: {', '.join(profile) or 'Standard'}.")
    return dict(STANDARD), "Kein Fahrzeugprofil gespeichert – geplant mit Standardmaßen (2,87 m hoch, 7,43 m lang, 3,5 t)."


def _laender(v):
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(c, str) for c in v):
        raise AuftragError("meiden, laender: Liste mit Länderkürzeln, zum Beispiel [\"CH\"].")
    fremd = [c for c in v if not grenzen.clean([c])]
    if fremd:
        raise AuftragError(f"meiden, laender: „{fremd[0][:40]}“ kennen wir nicht. Gemeint sind Kürzel wie CH oder AT.")
    return grenzen.clean(v)


def pruefen(user, body):
    """Anfrage -> geprüfter Auftrag. Strenge Feldnamen: ein Tippfehler soll auffallen, nicht still verschwinden."""
    _objekt(body, "Auftrag", ("name", "start", "ende", "fahrzeug", "ziele", "tageslimit", "nachtplatz", "meiden", "speichern"))
    ziele = body.get("ziele")
    if not isinstance(ziele, list) or not 2 <= len(ziele) <= planner.MAX_POINTS:
        raise AuftragError(f"ziele: Liste mit 2 bis {planner.MAX_POINTS} Zielen.")
    ziele = [_ziel(z, n) for n, z in enumerate(ziele, 1)]
    am_rand = any(z["naechte"] and roh.get("naechte") for z, roh in ((ziele[0], body["ziele"][0]), (ziele[-1], body["ziele"][-1])))
    ziele[0]["naechte"] = ziele[-1]["naechte"] = 0   # Start und Ziel sind keine Zwischennacht
    halt_am_rand = any([ziele[0].pop("aufenthalt", None), ziele[-1].pop("aufenthalt", None)])
    ziele[0].pop("ankunft", None)
    ziele[-1].pop("ankunft", None)
    ziele[0].pop("mode", None)   # vor dem Start gibt es keinen Weg
    limit = None
    if body.get("tageslimit") is not None:
        t = _objekt(body["tageslimit"], "tageslimit", ("stunden", "km"))
        limit = {}
        if t.get("stunden") is not None:
            limit["hours"] = _zahl(t["stunden"], 2, 12, "tageslimit, stunden")
        if t.get("km") is not None:
            limit["km"] = _zahl(t["km"], 100, 1200, "tageslimit, km")
        if not limit:
            raise AuftragError("tageslimit: „stunden“ oder „km“ angeben.")
    if body.get("nachtplatz") is not None:
        s = _objekt(body["nachtplatz"], "nachtplatz", ("sterne_min",)).get("sterne_min")
        if s is not None:
            if not limit:
                raise AuftragError("nachtplatz: geht nur zusammen mit „tageslimit“ – sonst suchen wir keine Nachtplätze.")
            limit["stars"] = _zahl(s, 1, 5, "nachtplatz, sterne_min")
    start = _datum(body.get("start"), "start")
    for n, z in enumerate(ziele, 1):
        if start and z.get("ankunft") and z["ankunft"] < start:
            raise AuftragError(f"Ziel {n}, ankunft: Der feste Termin liegt vor dem Start.")
    m = _objekt(body.get("meiden") if body.get("meiden") is not None else {}, "meiden", ("maut", "faehren", "autobahn", "laender"))
    laender = _laender(m.get("laender"))
    veh, hinweis = fahrzeug(user, body.get("fahrzeug"))
    return {"name": _text(body.get("name"), MAX_NAME, "name"), "ziele": ziele, "nights": limit, "vehicle": veh,
            "start": start, "ende": _ende(body.get("ende"), start),
            "hinweise": [h for h in (hinweis, "Nächte am Start und am letzten Ziel zählen wir nicht mit." if am_rand else None,
                                     "Einen Aufenthalt am Start und am letzten Ziel zählen wir nicht mit." if halt_am_rand else None) if h],
            "speichern": _ja(body.get("speichern"), "speichern"),
            "mode": "noway" if _ja(m.get("autobahn"), "meiden, autobahn") else "fast",
            "avoid": {"toll": _ja(m.get("maut"), "meiden, maut"), "ferry": _ja(m.get("faehren"), "meiden, faehren"),
                      **({"countries": laender} if laender else {})}}


# ---------------------------------------------------------------- Orte
def _suche(ort):
    for _ in range(GEO_VERSUCHE):
        try:
            return planner.geocode(ort)
        except planner.GeoBusy:
            time.sleep(GEO_WARTEN_S)
        except planner.PlanError:   # der Text des Planers verweist auf die Karte
            raise planner.PlanError("Die Ortssuche ist gerade nicht erreichbar – bitte später nochmal.") from None
    raise planner.PlanError("Die Ortssuche ist gerade ausgelastet – bitte später nochmal.")


def _eindeutig(treffer):
    a = treffer[0]
    if not a["in_area"] and any(b["in_area"] for b in treffer):
        return False
    return all(planner._hav((a["lat"], a["lon"]), (b["lat"], b["lon"])) <= NAH_KM or a["importance"] - b["importance"] >= WICHTIGER
               for b in treffer[1:])


def aufloesen(ziele):
    """-> (Punkte fuer den Planer, unklare Ziele). Treffer ausserhalb des Planungsgebiets zaehlen mit: „Prag“ darf nicht still
    bei einem gleichnamigen Weiler im Gebiet landen. Ohne eigenen Namen heisst ein Ziel so, wie es eingegeben wurde
    (Nominatim beginnt bei Adressen mit der Hausnummer); „gefunden“ sagt, was die Suche daraus gemacht hat."""
    punkte, unklar = [], []
    for n, z in enumerate(ziele, 1):
        p = {"stop": bool(z["naechte"]), **({"nights": z["naechte"]} if z["naechte"] else {}),
             **({"fix": z["ankunft"]} if z.get("ankunft") else {}),
             **({"stay": z["aufenthalt"]} if z.get("aufenthalt") else {}), **({"mode": z["mode"]} if z.get("mode") else {})}
        if "ort" in z:
            treffer = [t for t in _suche(z["ort"]) if not t.get("gebiet")]   # Landkreis um den gleichnamigen Ort (planner._ist_gebiet)
            if not treffer or not _eindeutig(treffer):
                unklar.append({"ziel": n, "ort": z["ort"], "grund": "mehrdeutig" if treffer else "nicht gefunden",
                               "treffer": [{"name": t["name"], "lat": t["lat"], "lon": t["lon"], "im_gebiet": t["in_area"]}
                                           for t in treffer]})
                continue
            p.update(lat=treffer[0]["lat"], lon=treffer[0]["lon"], name=z["name"] or z["ort"], gefunden=treffer[0]["name"])
        else:
            p.update(lat=z["lat"], lon=z["lon"], name=z["name"] or f"Punkt {n}")
        punkte.append(p)
    return punkte, unklar


# ---------------------------------------------------------------- Rechnen
def _darf(user):
    u = auth.users().get(user)
    return bool(u) and not u.get("locked") and "tourakel" in u.get("apps", [])


def _nachtplaetze(res):
    return [{"etappe": it["stage"], "tag": it["day"], "nach_km": it["at_km"], "vorschlaege": [
        {"name": o["name"], "lat": o["lat"], "lon": o["lon"], "art": ART.get(o["kind"], "Platz"),
         "sterne": nights.stars_of(o["flags"].get("stars")) or None, "umweg_km": o["off_km"], "passt": PASST.get(o["fits"], "unbekannt")}
        for o in it["options"]]} for it in ((res.get("night_hints") or {}).get("items") or [])]


def _hinweise(a, res, plaetze):
    out = [*a["hinweise"], res.get("note"), res.get("avoid_note")]
    out += [f"Etappe {n} ist länger als {planner.MAX_KM:g} km – für die Streckenprüfung bitte teilen."
            for n, s in enumerate(res["stages"], 1) if s["km"] > planner.MAX_KM]
    kurz = [f"Etappe {n} ({s['km']:.0f} km)" for n, s in enumerate(res["stages"], 1) if s["km"] < nights.MIN_TAG_KM]
    if kurz and len(res["stages"]) > 1:
        out.append(f"Fahrtage unter {nights.MIN_TAG_KM} km: {', '.join(kurz)}. Prüft, ob das so gewollt ist.")
    if a["nights"]:
        sterne, hints = a["nights"].get("stars"), res.get("night_hints")
        if hints is None:
            out.append("Die Suche nach Nachtplätzen hat nicht geklappt.")
        ohne_daten = {it["stage"] for it in (hints or {}).get("items") or [] if not it.get("data", True)}
        for n in (p["etappe"] for p in plaetze if not p["vorschlaege"]):
            if n in ohne_daten:
                out.append(f"Für Etappe {n} haben wir keine Daten zu Plätzen.")
            elif sterne:
                out.append(f"Auf Etappe {n} haben wir keinen Platz mit mindestens {sterne} Sternen gefunden. Bei vielen Plätzen fehlt die Angabe.")
            else:
                out.append(f"Auf Etappe {n} haben wir keinen passenden Platz gefunden.")
        if a["start"]:
            out += [f"Etappe {n} ist länger als euer Tageslimit. Im Kalender zählt sie trotzdem als ein Tag, eine Zwischennacht fehlt."
                    for n in sorted({p["etappe"] for p in plaetze})]
    return [h for h in dict.fromkeys(out) if h]


def _kalender(start, etappen):
    """Setzt Datum und Weiterfahrt je Etappe (eine Etappe = ein Fahrtag, wie im Fahrplan) -> Tag der Ankunft.
    Fester Termin („fest“): Der Fahrtag liegt auf dem Termin, „frei_davor“ sind die Tage bis dahin; sonst „zu_spaet“."""
    tag = dt.date.fromisoformat(start)
    for e in etappen:
        if e.get("fest"):
            diff = (dt.date.fromisoformat(e["fest"]) - tag).days
            if diff > 0:
                e["frei_davor"] = diff
                tag += dt.timedelta(days=diff)
            elif diff < 0:
                e["zu_spaet"] = -diff
        e["datum"] = tag.isoformat()
        if e["naechte"]:
            tag += dt.timedelta(days=e["naechte"])
            e["weiter"] = tag.isoformat()
    return tag.isoformat()


def _termine(etappen, plaetze):
    """Hinweise zu festen Terminen: freie Tage davor (die vorgeschlagenen Zwischennaechte gehen noch ab) oder zu spaet."""
    out, ab = [], 0
    for n, e in enumerate(etappen, 1):
        if not e.get("fest"):
            continue
        frei, spaet = e.get("frei_davor"), e.get("zu_spaet")
        fehlende = sum(1 for p in plaetze if ab < p["etappe"] <= n)
        ab = n
        tag = dt.date.fromisoformat(e["fest"]).strftime("%d.%m.%Y")
        if frei:
            text = f"{'1 Tag ist' if frei == 1 else f'{frei} Tage sind'} noch frei bis zum festen Termin in {e['nach']} am {tag}."
            out.append(text + _davon(fehlende))
        elif spaet:
            out.append(f"Ihr kommt {'1 Tag' if spaet == 1 else f'{spaet} Tage'} zu spät in {e['nach']} an, der feste Termin ist am {tag}.")
    return out


def _davon(fehlende):
    if not fehlende:
        return ""
    return f" Für die vorgeschlagenen Nachtplätze geh{'t davon noch 1 Tag' if fehlende == 1 else f'en davon noch {fehlende} Tage'} ab."


def _freie_tage(ankunft, ende, etappen, plaetze):
    """-> (freie Tage bis zum Ende – negativ: so viele fehlen –, Hinweis oder None). plaetze: noch nicht eingebaute Zwischennaechte.
    Mit festem Termin zaehlt nur, was danach kommt."""
    fest = max((n for n, e in enumerate(etappen, 1) if e.get("fest")), default=0)
    frei = (dt.date.fromisoformat(ende) - dt.date.fromisoformat(ankunft)).days
    if frei < 0:
        wort = "Es fehlt 1 Tag" if frei == -1 else f"Es fehlen {-frei} Tage"
        return frei, f"{wort}: Nach diesem Plan kommt ihr erst nach dem Ende an. Weniger Nächte, ein früherer Start oder ein späteres Ende helfen."
    if not frei:
        return 0, None
    text = ("1 Tag ist" if frei == 1 else f"{frei} Tage sind") + (" nach dem letzten festen Termin noch frei." if fest else " noch frei.")
    orte = [f"{e['nach']} ({e['naechte']} {'Nacht' if e['naechte'] == 1 else 'Nächte'})" for e in etappen[fest:] if e["naechte"]]
    text += f" Länger bleiben könnt ihr in {', '.join(orte)}." if orte else " Mit „naechte“ an einem Zwischenziel plant ihr sie ein."
    return frei, text + _davon(sum(1 for p in plaetze if p["etappe"] > fest))


def planstand(a, punkte):
    """Geprüfter Auftrag -> Stand des Planers, wie tourState() in static/planner.js ihn speichert."""
    limit, av = a["nights"] or {}, a["avoid"]
    stunden = limit.get("hours") or limit.get("km", 0) / 100   # die Auswahl der Seite kennt nur „6 h / 600 km“
    return {"v": 1, "pts": punkte, "mode": a["mode"], "toll": av["toll"], "ferry": av["ferry"],
            **({"nights": str(max(2, min(12, round(stunden))))} if stunden else {}),
            **({"countries": [{"cc": c, "name": grenzen.name(c)} for c in av["countries"]]} if av.get("countries") else {}),
            **({"start": a["start"]} if a["start"] else {}), **({"end": a["ende"]} if a["ende"] else {})}


def rechnen(user, a):
    """Geprüfter Auftrag -> Ergebnis mit „stand“: fertig, rueckfrage oder fehler."""
    gesperrt = {"stand": "fehler", "fehler": "Das Konto ist nicht mehr freigeschaltet."}
    if not _darf(user):
        return gesperrt
    punkte, unklar = aufloesen(a["ziele"])
    if unklar:
        return {"stand": "rueckfrage", "unklar": unklar}
    gefunden = [p.pop("gefunden", None) for p in punkte]
    t0 = time.monotonic()
    kurz = [p["name"].split(",")[0] for p in punkte]
    name = a["name"] or f"{kurz[0]} – {kurz[-1]}"[:MAX_NAME]
    res = planner.plan([dict(p) for p in punkte], "tourakel", a["mode"], a["vehicle"], name, None, a["nights"], a["avoid"])
    if not _darf(user):   # Konto inzwischen gesperrt oder geloescht: nichts mehr ablegen, auch keinen Verbrauch
        return gesperrt
    usage.add(user, "tourakel", plans=1, plan_sec=round(time.monotonic() - t0, 1))
    events.log("planung", user, "tourakel", km=res["km"], mode=a["mode"])
    enden = [0, *(i for i, p in enumerate(punkte) if p["stop"]), len(punkte) - 1]
    plaetze = _nachtplaetze(res)
    out = {"stand": "fertig", "name": name, "km": res["km"], "minuten": res["minutes"],
           "etappen": [{"von": kurz[i], "nach": kurz[j], "km": s["km"], "minuten": s["min"], "naechte": punkte[j].get("nights", 0),
                        **({"fest": punkte[j]["fix"]} if punkte[j].get("fix") else {})}
                       for i, j, s in zip(enden, enden[1:], res["stages"])],
           "maut": bool(res["has_toll"]), "faehre": bool(res["has_ferry"]), "hinweise": _hinweise(a, res, plaetze),
           "ziele": [{"name": p["name"], "lat": p["lat"], "lon": p["lon"], "nacht": p["stop"], "naechte": p.get("nights", 0),
                      **({"ankunft": p["fix"]} if p.get("fix") else {}),
                      **({"aufenthalt": p["stay"]} if p.get("stay") else {}), **({"gefunden": g} if g else {})}
                     for p, g in zip(punkte, gefunden)],
           "nachtplaetze": plaetze}
    if a["start"]:
        out.update(start=a["start"], ankunft=_kalender(a["start"], out["etappen"]))
        out["hinweise"] += _termine(out["etappen"], plaetze)
    if a["ende"]:
        out["ende"] = a["ende"]
        out["freie_tage"], text = _freie_tage(out["ankunft"], a["ende"], out["etappen"], plaetze)
        out["hinweise"] += [text] if text else []
    if a["speichern"]:
        try:
            t = trips.save(user, {"name": name, "stops": punkte, "vehicle": a["vehicle"], "mode": a["mode"], "avoid": a["avoid"],
                                  "plan": planstand(a, punkte)})
            out["tour"] = {"id": t["id"], "link": f"/?tour={t['id']}"}
        except trips.TripError as e:
            out["hinweise"].append(f"Nicht gespeichert: {e}")
    return out


# ---------------------------------------------------------------- Warteschlange
_lock = threading.Lock()
_auftraege = {}     # id -> {user, auftrag, ergebnis, ende}
_zeiten = {}        # user -> Zeitpunkte angenommener Auftraege (letzte 24 h)
_schlange = queue.Queue()
_thread = None


def _arbeite():
    jobqueue.lower_priority(10)   # Webseite und Navi gehen vor
    while True:
        try:
            aid = _schlange.get(timeout=AUFRAEUMEN_S)
        except queue.Empty:
            aid = None
        with _lock:
            _aufraeumen()
            j = _auftraege.get(aid)
            if j:
                j["ergebnis"] = {"stand": "rechnet"}
        if not j:
            continue
        try:
            res = rechnen(j["user"], j["auftrag"])
        except planner.PlanError as e:
            res = {"stand": "fehler", "fehler": str(e)}
        except Exception:
            log.exception("Tourauftrag fehlgeschlagen")
            res = {"stand": "fehler", "fehler": "Das hat nicht geklappt – bitte später nochmal."}
        with _lock:
            j.update(ergebnis=res, ende=jetzt())


def _aufraeumen():
    for aid in [k for k, j in _auftraege.items() if j["ende"] is not None and jetzt() - j["ende"] > AUFHEBEN_S]:
        del _auftraege[aid]
    for u in [u for u, z in _zeiten.items() if jetzt() - z[-1] >= 86400]:
        del _zeiten[u]


def _grenzen(user):
    offen = [j["user"] for j in _auftraege.values() if j["ende"] is None]
    if offen.count(user) >= OFFEN_JE_KONTO:
        raise Voll(f"Es laufen schon {OFFEN_JE_KONTO} Aufträge – bitte erst abwarten.", 30)
    if len(offen) >= OFFEN_GESAMT:
        raise Voll("Gerade ist sehr viel los – bitte in einer Minute nochmal.", 60)
    zeiten = [t for t in _zeiten.get(user, []) if jetzt() - t < 86400]
    for spanne, anzahl, wort in ((86400, JE_TAG, "Tag"), (3600, JE_STUNDE, "Stunde")):
        drin = [t for t in zeiten if jetzt() - t < spanne]
        if len(drin) >= anzahl:
            raise Voll(f"Höchstens {anzahl} Aufträge je {wort} – bitte später nochmal.", drin[-anzahl] + spanne - jetzt())
    return zeiten


def neu(user, body):
    """Auftrag annehmen -> Nummer. AuftragError (zaehlt nicht mit) oder Voll."""
    global _thread
    a = pruefen(user, body)
    with _lock:
        _aufraeumen()
        _zeiten[user] = [*_grenzen(user), jetzt()]
        aid = secrets.token_hex(8)
        _auftraege[aid] = {"user": user, "auftrag": a, "ergebnis": {"stand": "wartet"}, "ende": None}
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_arbeite, daemon=True, name="tourauftrag")
            _thread.start()
    _schlange.put(aid)
    return aid


def stand(user, aid):
    """-> {auftrag, stand, …} oder None (unbekannt, abgelaufen, fremd)."""
    with _lock:
        _aufraeumen()
        j = _auftraege.get(aid)
        return {"auftrag": aid, **j["ergebnis"]} if j and j["user"] == user else None


def forget_user(user):
    """Konto geloescht: offene Auftraege und Ergebnisse weg."""
    with _lock:
        weg = [k for k, j in _auftraege.items() if j["user"] == user]
        for k in weg:
            del _auftraege[k]
        _zeiten.pop(user, None)
    return bool(weg)


def leeren():
    """Nur fuer Tests: alles vergessen."""
    with _lock:
        _auftraege.clear()
        _zeiten.clear()
