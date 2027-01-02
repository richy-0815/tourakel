<p align="center">
  <img src="docs/screenshots/hero.jpg" alt="Tourakel – Routenanalyse für Wohnmobil und Gespann" width="900">
</p>

<h1 align="center">Tourakel <sup>& RideAnalyzer</sup></h1>

<p align="center">
  <b>Route planen oder GPX hochladen &nbsp;→&nbsp; Tour prüfen, <i>bevor</i> du losfährst.</b><br>
  <i>Weiß vorher, was kommt.</i>
</p>

<p align="center">
  <a href="https://tourakel.de"><b>tourakel.de</b></a> ·
  <a href="https://github.com/richy-0815/tourakel-navi">Tourakel Navi für Android</a> ·
  <a href="https://github.com/richy-0815/tourakel-navi-ios">Tourakel Navi fürs iPad</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-blue.svg" alt="AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/runtime-Docker-2496ED?logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/data-OpenStreetMap-7EBC6F?logo=openstreetmap&logoColor=white" alt="OpenStreetMap">
  <img src="https://img.shields.io/badge/status-Beta-blue" alt="Status: Beta">
</p>

---

## 🧭 Worum geht's?

**Tourakel** (🚐 Wohnmobil &amp; Gespann) und **RideAnalyzer** (🏍️ Motorrad) sind zwei Oberflächen desselben Dienstes. Du planst eine Route oder lädst eine **GPX-Datei** hoch, der Dienst legt sie auf OpenStreetMap und prüft sie, bevor du den Motor startest:

- **Tourakel** rechnet mit den Maßen deines Fahrzeugs: Passt es durch, wo wird es steil, wo tankst du, wo kannst du stehen?
- **RideAnalyzer** bewertet die Strecke nach Fahrerprofil: Kurven, Fahrfluss, Landschaft, Pausen.

> Ein Dienst, eine Oberfläche pro Domain: `static-tourakel/` für Tourakel, `static-ride/` für RideAnalyzer, Gemeinsames in `static/`. Die Auswertung für Wohnmobil und Gespann liegt in `app/tourakel.py`, Höhendaten aus Copernicus-DEM in `app/dem.py` (Kacheln nach `data/dem/`).

<p align="center">
  <img src="docs/screenshots/so-gehts.jpg" alt="So geht's – Erklärpanel" width="640">
</p>

---

## 🎬 In 60 Sekunden: Berlin → Barcelona

GPX reinziehen → Karte und Kennzahlen → Engstelle in Rothenburg (2,85 m Durchfahrt, das Womo ist 2,87 m hoch) → Tankplan → Fahrplan mit Etappen und Tankstopps.

<p align="center">
  <a href="docs/screenshots/berlin-barcelona.mp4"><img src="docs/screenshots/berlin-barcelona.gif" alt="Screencast: Wohnmobil-Tour Berlin – Barcelona in Tourakel prüfen" width="900"></a><br>
  <sub>▶ <a href="docs/screenshots/berlin-barcelona.mp4">Als Video in Full HD ansehen (MP4, 60 s, ohne Ton)</a> · Analyse im Zeitraffer</sub>
</p>

---

## ✨ Features

|   | Tourakel 🚐 | RideAnalyzer 🏍️ |
|---|---|---|
| **GPX-Upload &amp; Analyse** | ✅ | ✅ |
| **Eigener Routenplaner** | ✅ nach Fahrzeugmaßen | ✅ |
| **Wetter, Böen und Unwetterwarnungen** | ✅ | ✅ |
| **Dark &amp; Light Mode** | ✅ | ✅ |
| **Fahrzeugprofile (Maße, Gewicht, Tank)** | ✅ | – |
| **Engstellen, Verbote, Steigungen** | ✅ | – |
| **Rote Stellen umfahren** | ✅ | – |
| **Tankplan für Diesel, Super E5 und E10** | ✅ | – |
| **Maut, Umweltzonen und Länderregeln** | ✅ | – |
| **Stellplätze, Wasser, Entsorgung, Einkaufen, Wellness** | ✅ | – |
| **Fahrplan mit Nächten, freien Tagen und festen Terminen** | ✅ | – |
| **Ungleich lange Fahrtage angleichen** | ✅ | – |
| **Fertige Touren als Vorlage** | ✅ | – |
| **Rad- und Wandertouren vom Stellplatz aus** | ✅ | – |
| **Roadbook zum Drucken, Kalender-Datei** | ✅ | – |
| **Schnittstelle/API und Touren als JSON** | ✅ | – |
| **Reisepaket für Tourakel Navi, auch offline** | ✅ | – |
| **Bewertung nach Fahrerprofil (P1–P4)** | – | ✅ |
| **Fahrfluss, Kurven, Belag, Landschaft** | – | ✅ |
| **500-m-Abschnitte mit Achsen-Scores** | – | ✅ |
| **Hinweise: Schlenker &amp; kurvige Passagen** | – | ✅ |

**Fahrerprofile (RideAnalyzer):** P1 Solo · P2 kleine Gruppe · P3 Gruppe · P4 Kurven (Idee)

---

## 📸 Tour-Analyse im Detail

Beispiel: **Berlin – Barcelona** (über Rothenburg ob der Tauber, Colmar und Valence, 4 Etappen, 1.888 km) – dieselbe Tour wie im Video. Links die Kennzahlen und Warnungen, rechts die Etappen auf der Karte, darunter der Fahrplan mit Wetter, Pausen, Tank- und Wasserstopps.

<p align="center">
  <img src="docs/screenshots/route-overview.jpg" alt="Tour-Analyse: Berlin – Barcelona" width="900">
</p>

**Was pro Tour geprüft wird (Auszug aus der echten Analyse):**

- 🛣️ Länge, Fahrzeit bei max. 110 km/h, Höhenmeter
- ⛽ Dieselverbrauch &amp; Maut-Kalkulation, Zahl der Tankstopps
- ⚠️ *„Stellen, an denen ihr laut Karte nicht durchkommt“* und solche, die knapp oder zu prüfen sind – kilometergenau (z. B. „Zu niedrig: 2,85 m“, „Baustelle: Fahrstreifen verengt“)
- 🗺️ Etappen E1…En mit eigener Farbe auf Leaflet-Karte
- 📋 Fahrplan: Letzter Einkauf vor dem Ziel, Nächte, Pausen (Vorschlag 45–105 min), Wetter mit Böen und Frostwarnung

---

## 🧰 Fahrzeugprofil

Jeder Login speichert ein oder mehrere Fahrzeugprofile mit **Abmessungen, Gewicht, Tank und Verbrauch**. Der Routenplaner und die Analyse rechnen damit automatisch – inklusive **Gespann-Modus** mit Anhänger.

<p align="center">
  <img src="docs/screenshots/fahrzeug.jpg" alt="Fahrzeug-Konfiguration: Abmessungen, Gewicht, Tank" width="900">
</p>

---

## 🗺️ Eigener Routenplaner

Statt eine fertige GPX hochzuladen, kannst du Start, Ziel und Zwischenpunkte direkt im Browser setzen. Der Planer berücksichtigt **Autobahn, Umweltzonen, Maut, Fähren und gemiedene Länder** und schlägt Übernachtungen vor (z. B. nach `4 h / 400 km`).

<p align="center">
  <img src="docs/screenshots/routenplaner.jpg" alt="Routenplaner mit Zwischenpunkten, Übernachtungs-Vorschlag" width="900">
</p>

**Planungsgebiet:** Deutschland, Österreich, Schweiz, Norditalien, Monaco, Dänemark, Norwegen, Schweden sowie der Korridor Richtung Verdon / Provence / Katalonien.

---

## 🔍 Wie die Analyse funktioniert

```
GPX  →  10-m-Raster  →  Map-Matching auf OSM
                           ├─ Ereignisse: Ampeln, Vorfahrt, Kreisel, Bahnübergänge, Abbiegen
                           ├─ Kurven über Krümmung (Abbiegen/Kreisel gefiltert, Spitzkehren eigene Klasse,
                           │  Kurven auf holprigem/schmalem Belag zählen halb)
                           ├─ Ortsdurchfahrten
                           ├─ Landschaft links/rechts
                           ├─ POIs mit Fahrzeit
                           └─ 500-m-Abschnitte mit Achsen-Scores
```

**Hinweise, die RideAnalyzer erkennt:**

- 🌀 **Schlenker** – Bundes-/Landesstraße kurz verlassen und zurück (z. B. „Gröfelhof").
- 🪝 **Kurvige Passagen mit Haken** – z. B. „Eggeralm".

---

## 🗺️ Datenquellen

1. **Lokale OSM-DBs** – je Region eine Datei `data/osm/<region>.sqlite` (SQLite + R-Tree), gebaut aus Geofabrik-Extrakten (`tourakel_osm_regions` in `plan-regionen.yml`).
   Der Container baut fehlende/fällige Regionen selbst (`build_db.py`, `nice 10`, Knoten-Index als Datei), Region für Region und jeweils **atomar**. Ein Container-Neustart kostet höchstens die gerade laufende Region; fertige Regionen sind sofort nutzbar und werden nicht neu gebaut. Neubau nach 30 Tagen.
   Status: `GET /api/info` (`osm_building`, `osm_pending`, `osm_error`).
2. **Overpass-API** als Rückfall für Teilstücke außerhalb der DB-Gebiete (je ≈20 km, Cache in `data/cache`, 14 Tage). Öffentliche Instanzen sind unter Last unzuverlässig (502/leere Antworten) – leere Antworten werden **nicht** gecacht.

> Die alte Sammel-DB `data/osm.sqlite` (v0.1) wird weiter genutzt, bis sie fällig ist, und gelöscht, sobald alle Regionen eigene Dateien haben.

Weitere Quellen: Copernicus DEM GLO-90 (EU/ESA), Tankerkönig (CC BY 4.0), prix-carburants.gouv.fr, data.gouv.fr.

---

## 🚀 Schnellstart (lokal)

**Tests:**

```bash
python -m pytest -q tests && node --test tests/js/*.cjs
```

**App von Hand starten (aus `app/`):**

```bash
OSM_AUTOBUILD=0 \
OSM_DB=/pfad/osm.sqlite \
CACHE_DIR=/tmp/c \
uvicorn main:app --port 8765

# http://127.0.0.1:8765/?demo=barnim lädt die Beispieltour
```

**Betrieb in Produktion:** Container `tourakel` und `tourakel-ride` (uvicorn :8000) hinter einem Reverse-Proxy.

**Eigener Server mit Routenplaner:** [`ROUTING.md`](ROUTING.md) führt durch Routing-Daten, Compose-Datei, Login und HTTPS – auch als Grundlage für [Tourakel Navi für Android](https://github.com/richy-0815/tourakel-navi) und [fürs iPad](https://github.com/richy-0815/tourakel-navi-ios).

---

## 👤 Registrierung &amp; Admin

Logins liegen in `data/users.json` (Verwaltung im Admin-Bereich `/admin` oder `users.py`).
Seit **v0.20.0** kann man sich unter `/registrieren` selbst eintragen (Link auf der Anmeldeseite):

- Der Login bekommt die App der Domain und bleibt gesperrt (`pending`).
- Die Oberadmins sehen den Pending-Login unter `/admin` und schalten ihn mit **✅ Freischalten** frei (Nutzer bekommt eine Mail) – oder löschen ihn.
- Ohne Mail-Versand: `docker exec tourakel-ride python users.py frei NAME`.

<p align="center">
  <img src="docs/screenshots/admin.jpg" alt="Admin: Login-Verwaltung mit Status-Badges (Test-Logins)" width="900">
</p>

Pro Login gibt es Status-Badges: `Oberadmin`, `Gruppen-Admin`, `Startpasswort`, `N Fehlversuche`, `Newsletter`, `Versionen`, `gesperrt`. Gruppen wie `riders_only_*` erlauben geteilte Touren.

---

## 📜 Lizenz

Copyright © 2026 Richard Petrick

Dieses Programm ist freie Software unter der **GNU Affero General Public License v3.0** ([`LICENSE`](LICENSE), SPDX `AGPL-3.0-only`). Du darfst es nutzen, ändern und weitergeben – auch kommerziell. Bedingungen:

- Copyright- und Lizenzhinweise bleiben erhalten (Quelle nennen).
- Wer eine geänderte Fassung weitergibt **oder als Webdienst betreibt**, stellt den vollständigen Quellcode unter derselben Lizenz bereit.

Fremde Bestandteile behalten ihre eigene Lizenz, siehe [`THIRD-PARTY.md`](THIRD-PARTY.md). Andere Lizenzbedingungen (z. B. für eine geschlossene kommerzielle Nutzung) nur nach Absprache.

---

## 🤝 Mitmachen

Dieses Repo zeigt immer nur den aktuellen Stand als einen Commit. Entwickelt wird woanders, nach jedem Update wird der Inhalt hier ersetzt.

Fehlermeldungen und Vorschläge gern als **Issue**.
Pull-Requests werden nur mit unterschriebenem **Contributor License Agreement (CLA)** angenommen – damit das Projekt seine Lizenz später selbst anpassen kann.

---

<p align="center">
  <sub>Made with ☕, 🚐 und OpenStreetMap-Mitwirkenden (ODbL).</sub>
</p>
