#!/usr/bin/env python3
"""Liest die Webseiten der deutschen Camping- und Stellplaetze und sucht nach einer eigenen Sauna (#159).

    werkzeuge/wellness-webseiten.py <deutschland.osm.pbf> [roh.jsonl]     # lesen (~15 Min.) und auswerten
    werkzeuge/wellness-webseiten.py --nur-auswerten roh.jsonl             # nur app/wellness_plaetze.json neu schreiben
    … --bericht aenderungen.md                                            # dazu: Aenderungen als Liste (nur wenn es welche gibt)

Ergebnis: app/wellness_plaetze.json, daraus uebernimmt shops_build.py die Plaetze. Ohne KI, nur Suchmuster. Je Website
Startseite und hoechstens drei passende Unterseiten, robots.txt gilt. Gespeichert werden OSM-Id, Stufe und Fundstelle, keine
Texte. Von Hand gepflegte Eintraege unter "extra" (Plaetze, die in OSM falsch eingetragen sind) bleiben erhalten.
Nicht erreichbare Websites behalten ihren alten Eintrag. Sind zu viele nicht erreichbar oder brechen die Treffer ein, bleibt die
Datei unveraendert (Exit 3). Alle drei Monate liest der Ablauf wellness-webseiten.yml neu und legt einen Pull Request an.
Vorher filtern macht es schneller: osmium tags-filter -o klein.osm.pbf germany.osm.pbf nwr/tourism=camp_site,caravan_site
"""
import argparse
import collections
import concurrent.futures as cf
import datetime
import functools
import html
import ipaddress
import json
import os
import re
import socket
import sys
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

UA = "campsite-info-check/1.0"
ZIEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "wellness_plaetze.json")
FAEDEN = 60          # verschiedene Websites gleichzeitig, je Website immer nur eine Anfrage
MAX_BYTES = 1_200_000
MIN_GELESEN = 0.8    # normal sind gut 90 % (Dezember 2026)
MIN_TREFFER = 0.7    # Treffer (samt behaltener) gegenueber dem Stand im Repo

SAUNA = re.compile(r"\b(?:[a-zäöüß]*sauna(?!lt)[a-zäöüß]*|saunen|dampfbad|hamam|infrarotkabine)\b", re.I)
FERN = re.compile(r"\b\d+([.,]\d+)?\s*(km|kilometer|gehminuten|autominuten|fahrminuten|minuten|min\b)|in der nähe|umgebung|nachbar|ausflug|"
                  r"therme|erlebnisbad|freizeitbad|hallenbad|stadtbad|schwimmbad der|in der stadt|unweit", re.I)
NEIN = re.compile(r"kein[e]? (eigene )?sauna|sauna (ist |bleibt |derzeit |momentan )?(leider )?(geschlossen|nicht)|ohne sauna", re.I)
MIET = re.compile(r"ferienhaus|ferienhäuser|ferienwohnung|chalet|mobilheim|lodge|tiny|bungalow|private[nr]? sauna|mit (eigener )?sauna", re.I)
EIGEN = re.compile(r"unsere?[rnm]? [^.]{0,40}(sauna|wellness)|sauna[^.]{0,60}(auf dem (platz|gelände|campingplatz)|bei uns|"
                   r"für (unsere )?(gäste|camper)|rezeption|buch|miet|euro|€|öffnungszeit|geöffnet)|"
                   r"(auf dem|unserem) (platz|gelände|campingplatz)[^.]{0,80}sauna", re.I)
LINK = re.compile(r"sauna|wellness|spa\b|ausstattung|platz|angebot|service|preise|freizeit|camping", re.I)
# Portale und Vermittler, nicht der Platz selbst
FREMD = re.compile(r"facebook|instagram|google|booking|camping\.info|pincamp|promobil|wikipedia|campspace|nomady|alpacacamping|"
                   r"landvergnuegen")
# Seiten von Orten, Baedern und Hotels: dort gehoert die Sauna selten zum Platz
ORT = re.compile(r"tourismus|tourist|urlaub|stadt|gemeinde|markt|bayern\b|reiseland|region|landkreis|\.info$|erleben|kur|^bad-|kreis|therme|hotel|alpenland|"
                 r"seenplatte|seenland")
PLATZ = re.compile(r"camp|zelt|caravan|womo|wohnmobil|reisemobil|stellplatz|ferien|natur|see|hof|park")


# ---------------------------------------------------------------- Auswerten
def saetze(text):
    """Text -> [(Art, Satz)] fuer jeden Satz mit Sauna: nein | fern | eigen | miet | kurz | satz."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = s.strip()
        if len(s) > 600 or not SAUNA.search(s):
            continue
        art = ("nein" if NEIN.search(s) else "fern" if FERN.search(s) else "eigen" if EIGEN.search(s) else
               "miet" if MIET.search(s) else "kurz" if len(s) < 60 else "satz")
        out.append((art, s[:180]))
    return out


def stufe(host, portal, funde):
    """yes (gut belegt) | likely (wahrscheinlich) | None. funde: [(Art, Satz, Adresse)]."""
    n = collections.Counter(f[0] for f in funde)
    pos = n["eigen"] + n["kurz"] + n["satz"]
    if portal or FREMD.search(host) or n["nein"] or pos < 2 or not PLATZ.search(host) or ORT.search(host):
        return None
    if n["eigen"] and n["fern"] <= pos:
        return "yes"
    return "likely" if n["fern"] < pos else None


def auswerten(zeilen):
    """Rohzeilen -> {osm: [Stufe, Fundstelle]}, sortiert."""
    out = {}
    for r in zeilen:
        funde = r.get("funde") or []
        st = stufe(r["host"], r.get("portal"), funde)
        if st:
            url = sorted(funde, key=lambda f: f[0] != "eigen")[0][2]
            for p in r["plaetze"]:
                out[f"{p[0][0]}{p[1]}"] = [st, url]
    return dict(sorted(out.items()))


def abgleich(alt, zeilen):
    """Neuer Stand; nicht lesbare Websites behalten den alten Eintrag. SystemExit(3), wenn das Ergebnis nicht plausibel ist."""
    neu = auswerten(zeilen)
    gelesen = sum("funde" in z for z in zeilen)
    print(f"gelesen {gelesen} von {len(zeilen)} · Treffer {len(neu)}, bisher {len(alt)}")
    if gelesen < MIN_GELESEN * len(zeilen) or not zeilen:
        print("ABBRUCH: zu viele Websites nicht erreichbar – Netzstörung? Die Datei bleibt, wie sie ist.")
        raise SystemExit(3)
    for z in zeilen:
        if "funde" not in z:
            for p in z["plaetze"]:
                k = f"{p[0][0]}{p[1]}"
                if k in alt:
                    neu.setdefault(k, alt[k])
    if len(neu) < MIN_TREFFER * len(alt):
        print("ABBRUCH: Zahl der Treffer eingebrochen. Die Datei bleibt, wie sie ist.")
        raise SystemExit(3)
    return dict(sorted(neu.items()))


def _md(text):
    """Fremder Text (OSM) fuer den Pull Request: kein Markdown, keine Erwaehnung (@)."""
    return " ".join(re.sub(r"[^\w .,/&+'’()-]", " ", text).replace("_", " ").split())[:80]


def _link(url):
    return "<" + re.sub(r"[\s<>`\\]", "", url).replace("@", "%40") + ">"


def bericht(alt, neu, zeilen):
    """Aenderungen als Markdown-Liste, "" wenn alles gleich ist. Eine nur geaenderte Fundstelle zaehlt mit."""
    namen = {f"{p[0][0]}{p[1]}": p[2] for z in zeilen for p in z["plaetze"] if len(p) > 2 and p[2]}
    wort = {"yes": "laut Website", "likely": "wahrscheinlich"}
    typ = {"n": "node", "w": "way", "r": "relation"}

    def zeile(k, text, url):
        return f"- [{_md(namen.get(k, '')) or 'ohne Namen'}](https://www.openstreetmap.org/{typ[k[0]]}/{k[1:]}): {text} – {_link(url)}"
    teile = (
        ("Neu", [zeile(k, wort[v[0]], v[1]) for k, v in neu.items() if k not in alt]),
        ("Weggefallen", [zeile(k, "bisher " + wort[v[0]], v[1]) for k, v in alt.items() if k not in neu]),
        ("Andere Einstufung", [zeile(k, f"{wort[alt[k][0]]} → {wort[v[0]]}", v[1]) for k, v in neu.items() if k in alt and alt[k][0] != v[0]]),
        ("Andere Fundstelle", [zeile(k, wort[v[0]], v[1]) for k, v in neu.items() if k in alt and alt[k][0] == v[0] and alt[k][1] != v[1]]),
    )
    return "\n\n".join(f"### {t} ({len(z)})\n" + "\n".join(z) for t, z in teile if z)


def schreiben(plaetze):
    with open(ZIEL, encoding="utf-8") as f:
        extra = json.load(f)["extra"]
    zeilen = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in plaetze.items())
    kopf = json.dumps(datetime.date.today().isoformat())
    ex = ",\n".join("  " + json.dumps(e, ensure_ascii=False) for e in extra)
    with open(ZIEL, "w", encoding="utf-8") as f:
        f.write(f'{{\n "stand": {kopf},\n "extra": [\n{ex}\n ],\n "plaetze": {{\n{zeilen}\n }}\n}}\n')
    print(f"{len(plaetze)} Plätze ({sum(v[0] == 'yes' for v in plaetze.values())} gut belegt) -> {ZIEL}")


# ---------------------------------------------------------------- Lesen
def plain(b):
    b = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", b)
    b = re.sub(r"(?i)<(br|/p|/li|/h\d|/div|/td|/a|/span)[^>]*>", "\n", b)
    return re.sub(r"[ \t\xa0]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b)))


@functools.lru_cache(None)
def oeffentlich(host):
    """Nur oeffentliche Adressen: die Websites stehen in fremden Daten."""
    for warten in (2, 0):   # Namensdienst bei 60 Anfragen gleichzeitig manchmal ueberlastet: ein zweiter Versuch
        try:
            return all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(host, None))
        except (OSError, ValueError):
            time.sleep(warten)
    return False


def holen(c, url, cap=MAX_BYTES):
    for _ in range(5):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or not oeffentlich(u.hostname):
            raise ValueError("adresse")
        with c.stream("GET", url) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code}")
            if not r.headers.get("content-type", "text/html").startswith(("text/html", "text/plain", "application/xhtml")):
                raise ValueError("kein HTML")
            buf = b""
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > cap:
                    break
            return url, buf.decode(r.encoding or "utf-8", "replace")
    raise ValueError("Umleitungen")


def _host(url):
    return urlsplit(url).netloc.lower().removeprefix("www.")


def unterseiten(base, seite):
    """Bis zu drei Unterseiten derselben Website, Sauna und Wellness zuerst."""
    rang = {}
    for m in re.finditer(r'(?is)<a\b[^>]*href=["\']([^"\'#]+)[^>]*>(.*?)</a>', seite):
        try:
            v = urljoin(base, html.unescape(m[1]).strip())
            if _host(v) != _host(base) or v == base or re.search(r"\.(pdf|jpe?g|png|zip)$", v, re.I):
                continue
        except ValueError:
            continue
        z = v + " " + re.sub(r"<[^>]+>", " ", m[2])
        if LINK.search(z):
            rang[v] = (0 if re.search("sauna", z, re.I) else 1 if re.search(r"wellness|spa\b", z, re.I) else
                       2 if re.search("ausstattung|platz", z, re.I) else 3)
    return sorted(rang, key=rang.get)[:3]


def website(item):
    """(host, {url: [Platz]}) -> Rohzeilen. Ab drei Adressen je Host (Portal, Kette) nur die genannte Seite selbst."""
    import httpx
    host, urls = item
    portal, out, t0 = len(urls) >= 3, [], time.time()
    alle = list(urls.items())
    with httpx.Client(timeout=httpx.Timeout(8, connect=5), headers={"User-Agent": UA, "Accept-Language": "de"}) as c:
        rp = RobotFileParser()
        try:
            rp.parse(holen(c, urljoin(next(iter(urls)), "/robots.txt"), 200_000)[1].splitlines())
        except (httpx.HTTPError, ValueError):
            rp.parse([])
        for i, (url, plaetze) in enumerate(alle):
            r = {"host": host, "url": url, "plaetze": plaetze, "portal": portal}
            out.append(r)
            if i >= 40 or time.time() - t0 > 45:
                r["fehler"] = "nicht versucht"
                continue
            try:
                if not rp.can_fetch(UA, url):
                    raise ValueError("robots")
                try:
                    base, seite = holen(c, url)
                except ValueError as e:
                    root = urljoin(url, "/")   # Unterseite gibt es nicht mehr: Startseite nehmen
                    if portal or root == url or not str(e).startswith("HTTP 4") or not rp.can_fetch(UA, root):
                        raise
                    base, seite = holen(c, root)
                funde = [(a, s, base) for a, s in saetze(plain(seite))]
                for v in () if portal else unterseiten(base, seite):
                    if rp.can_fetch(UA, v):
                        time.sleep(0.4)
                        try:
                            v2, s2 = holen(c, v)
                        except (httpx.HTTPError, ValueError):
                            continue
                        funde += [(a, s, v2) for a, s in saetze(plain(s2))]
                r["funde"] = list({f[1]: f for f in reversed(funde)}.values())[::-1][:14]
            except (httpx.HTTPError, ValueError) as e:
                r["fehler"] = str(e)[:80] or type(e).__name__
            time.sleep(0.3)
    return out


def websites(src):
    """Plaetze mit Website aus der OSM-Datei -> {host: {url: [[typ, id]]}}."""
    import osmium
    hosts = collections.defaultdict(dict)
    typ = {"n": "node", "w": "way", "r": "relation"}
    for o in osmium.FileProcessor(src).with_filter(osmium.filter.KeyFilter("tourism")):
        tg = o.tags
        if tg.get("tourism") not in ("camp_site", "caravan_site") or tg.get("access") in ("private", "no", "members", "permit"):
            continue
        url = (tg.get("website") or tg.get("contact:website") or tg.get("url") or "").split(";")[0].strip()
        if url and "//" not in url:
            url = "https://" + url
        try:
            host = _host(url)
        except ValueError:
            continue
        if host and not FREMD.search(host):
            hosts[host].setdefault(url, []).append([typ[o.type_str()], o.id, tg.get("name", "")])
    return hosts


def main(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pbf", nargs="?")
    p.add_argument("roh", nargs="?", default="wellness-roh.jsonl")
    p.add_argument("--nur-auswerten", metavar="ROH")
    p.add_argument("--bericht", metavar="MD")
    a = p.parse_args(argv)
    if bool(a.pbf) == bool(a.nur_auswerten):
        p.error("entweder eine OSM-Datei oder --nur-auswerten roh.jsonl")
    roh = a.nur_auswerten or a.roh
    if a.pbf:
        hosts = websites(a.pbf)
        print(f"{len(hosts)} Websites …", flush=True)
        with open(roh, "w", encoding="utf-8") as f, cf.ThreadPoolExecutor(FAEDEN) as ex:
            for zeilen in ex.map(website, hosts.items()):
                f.writelines(json.dumps(z, ensure_ascii=False) + "\n" for z in zeilen)
    with open(roh, encoding="utf-8") as f:
        zeilen = [json.loads(z) for z in f]
    with open(ZIEL, encoding="utf-8") as f:
        alt = json.load(f)["plaetze"]
    neu = abgleich(alt, zeilen)
    text = bericht(alt, neu, zeilen)
    if not text:
        print("Keine Änderung.")
        return
    schreiben(neu)
    if a.bericht:
        with open(a.bericht, "w", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
