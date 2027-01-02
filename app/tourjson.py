"""Tour als JSON sichern und wieder öffnen (1.2.0, nur Tourakel).

Das Format ist der Auftrag der Schnittstelle (tourauftrag.py): Eine gesicherte Tour laesst sich im Planer oeffnen oder
unveraendert an POST /api/v1/touren schicken. Notiz, Fahrzeugmasse, Budget und Platz-Angaben stehen bewusst nicht drin."""

import datetime as dt

import grenzen
import planner
import prefs
import tourauftrag
import trips


def _name(p, n):
    """Anzeigename wie PlanText.kurz: eigene Namen ganz, Suchtreffer ohne Ort und Land, Hausnummer hinter die Straße."""
    voll = " ".join(str(p.get("name") or "").split())
    teile = [t.strip() for t in voll.split(",") if t.strip()]
    if not teile:
        return f"Punkt {n}"
    if not p.get("custom"):
        nummer = teile[0].rstrip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ ")
        voll = f"{teile[1]} {teile[0]}" if nummer.isdigit() and len(teile) > 1 else teile[0]
    return voll[:tourauftrag.MAX_ZIEL].strip()


def _tag(v):
    try:
        return dt.date.fromisoformat(v).isoformat() if isinstance(v, str) and len(v) == 10 else None
    except ValueError:
        return None


def _ziele(pts, mode, start=None):
    pts = [p for p in pts if isinstance(p, dict) and not planner._is_auto(p)]   # automatische Punkte setzt der Planer neu
    if not 2 <= len(pts) <= planner.MAX_POINTS:
        raise tourauftrag.AuftragError(f"Zum Sichern braucht die Tour 2 bis {planner.MAX_POINTS} Punkte.")
    out = []
    for i, p in enumerate(pts):
        lat, lon = planner._num(p.get("lat"), -90, 90, None), planner._num(p.get("lon"), -180, 180, None)
        if lat is None or lon is None or lat != lat or lon != lon:
            raise tourauftrag.AuftragError(f"Punkt {i + 1} hat keine gültige Koordinate.")
        z = {"name": _name(p, i + 1), "lat": round(lat, 6), "lon": round(lon, 6)}
        if 0 < i < len(pts) - 1:
            if p.get("stop"):
                n = p.get("nights")
                z["naechte"] = n if type(n) is int and 1 <= n <= tourauftrag.MAX_NAECHTE else 1
                fix = _tag(p.get("fix"))   # fester Termin: vor dem Start wuerde ihn die Pruefung ablehnen
                if fix and not (start and fix < start):
                    z["ankunft"] = fix
            elif planner.stay_min(p.get("stay")):
                z["aufenthalt"] = planner.stay_min(p["stay"])
        if i and p.get("mode") in ("fast", "noway") and p["mode"] != mode:
            z["autobahn"] = p["mode"] == "fast"
        out.append(z)
    return out


def als_auftrag(name, stand, fahrzeug=None):
    """Stand des Planers (tourState) -> Auftrag. AuftragError, wenn Start oder Ziel fehlt."""
    if not isinstance(stand, dict) or not isinstance(stand.get("pts"), list):
        raise tourauftrag.AuftragError("Diese Tour lässt sich nicht sichern.")
    mode = "noway" if stand.get("mode") == "noway" else "fast"
    out = {"name": " ".join(str(name or "Meine Tour").split())[:tourauftrag.MAX_NAME]}
    start, ende = _tag(stand.get("start")), _tag(stand.get("end"))
    if start:
        out["start"] = start
        if ende and ende >= start:
            out["ende"] = ende
    if isinstance(fahrzeug, str) and fahrzeug:
        out["fahrzeug"] = fahrzeug[:80]
    out["ziele"] = _ziele(stand["pts"], mode, start)
    stunden = planner._num(stand.get("nights"), 0, 12, 0)
    if stunden >= 2:
        out["tageslimit"] = {"stunden": int(stunden), "km": int(stunden) * 100}
    laender = [c.get("cc") if isinstance(c, dict) else c for c in stand["countries"]] if isinstance(stand.get("countries"), list) else []
    laender = grenzen.clean(laender)
    out["meiden"] = {"maut": stand.get("toll") is True, "faehren": stand.get("ferry") is True, "autobahn": mode == "noway",
                     **({"laender": laender} if laender else {})}
    return out


def aus_tour(user, t):
    """Gespeicherte Tour -> Auftrag. Das Fahrzeugprofil nennen wir nur, wenn es noch zu den Maßen der Tour passt."""
    plan = t.get("plan") if isinstance(t.get("plan"), dict) and t["plan"].get("pts") else None
    av = t.get("avoid") or {}
    stand = plan or {"pts": t["stops"], "mode": t.get("mode"), "toll": av.get("toll"), "ferry": av.get("ferry"), "countries": av.get("countries")}
    pr = prefs.get(user).get("profiles") or {}
    profile = pr.get("profiles") or {}
    passt = [n for n, v in profile.items() if trips._vehicle({**tourauftrag.STANDARD, **v}) == t.get("vehicle")]
    return als_auftrag(t["name"], stand, pr.get("active") if pr.get("active") in passt else next(iter(passt), None))


def _alte_daten(body):
    """Reise von frueher: Beim Oeffnen fallen vergangene Tage weg, statt die ganze Datei abzulehnen -> (Auftrag, Hinweis)."""
    start, heute = _tag(body.get("start")), dt.date.today().isoformat()
    if isinstance(body.get("ziele"), list):   # feste Termine von frueher
        body = {**body, "ziele": [{k: v for k, v in z.items() if k != "ankunft" or not _tag(v) or v >= heute} if isinstance(z, dict) else z
                                  for z in body["ziele"]]}
    if start and start < heute:
        return {k: v for k, v in body.items() if k not in ("start", "ende")}, "Das Startdatum lag in der Vergangenheit, wir haben es weggelassen."
    return body, None


def oeffnen(user, body):
    """Auftrag -> {stand: fertig, name, planer, fahrzeug, hinweise} fuer applyState() oder {stand: rueckfrage, unklar}.
    Gespeichert wird nichts. Das Fahrzeug bleibt das, was im Planer aktiv ist; fahrzeug ist nur der Name aus der Datei."""
    alt, fahrzeug = None, None
    if isinstance(body, dict):
        body, alt = _alte_daten(body)
        fahrzeug = tourauftrag._text(body.get("fahrzeug"), tourauftrag.MAX_NAME, "fahrzeug")
        body = {k: v for k, v in body.items() if k != "fahrzeug"}
    a = tourauftrag.pruefen(user, body)
    punkte, unklar = tourauftrag.aufloesen(a["ziele"])
    if unklar:
        return {"stand": "rueckfrage", "unklar": unklar}
    for p, z in zip(punkte, a["ziele"]):
        p.pop("gefunden", None)
        if z["name"]:
            p["custom"] = True   # Name aus der Datei: ganz anzeigen, beim Planen nicht ersetzen
    kurz = [p["name"].split(",")[0] for p in punkte]
    stand = tourauftrag.planstand(a, punkte)
    hinweise = [alt, *(h for h in a["hinweise"] if "Standardmaße" not in h)]
    if a["nights"]:
        limit, h = a["nights"], int(stand["nights"])
        if limit.get("hours", h) != h or limit.get("km", h * 100) != h * 100:
            hinweise.append(f"Als Tageslimit nimmt der Planer {h} h / {h * 100} km.")
        if limit.get("stars"):
            hinweise.append("Die Sterne für Nachtplätze gelten nur über die Schnittstelle.")
    return {"stand": "fertig", "name": a["name"] or f"{kurz[0]} – {kurz[-1]}"[:tourauftrag.MAX_NAME], "planer": stand,
            "fahrzeug": fahrzeug, "hinweise": [h for h in hinweise if h]}
