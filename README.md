<div align="center">

# ORAKEL FC ⚽🔮

**Dein selbst gehostetes Tippspiel für die Freundesrunde – WM, EM, Bundesliga, Champions League und mehr, auch parallel.**

[![CI](https://github.com/kaldox/orakel-fc/actions/workflows/ci.yml/badge.svg)](https://github.com/kaldox/orakel-fc/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![Self-hosted](https://img.shields.io/badge/self--hosted-%E2%9C%93-success)
![UI](https://img.shields.io/badge/UI-EN%20%2F%20DE-informational)
[![Version](https://img.shields.io/badge/version-1.4.0-informational)](CHANGELOG.md)

**🇩🇪 Deutsch** · [🇬🇧 English](README.en.md)

</div>

> *Reden ist Silber. Richtig tippen ist Gold. Falsch tippen ist Kaffeeküche.*

Mit **Jokern, geheimen Missionen, Challenges, Sonderwertungen und Chaos-Events** – und du kannst es jederzeit im Browser mit **neuen Ideen erweitern**, ohne eine Zeile Code. Nicht jedermanns Sache? Ein Schalter macht daraus ein **schlichtes Tippspiel**. Eine kompakte **Flask + SQLite**-App, alles in **einem Docker-Container**: läuft auf einem Raspberry Pi oder beliebigen Server, hinter einem Reverse-Proxy (HTTPS).

## Features

- ⚽ **Tippen** mit Sperre zum Anpfiff, Risiko-Tipp pro Spieltag (×2 / −4)
- 📊 **Info-Panel pro Spiel**: bisherige Form beider Teams, Kopf-an-Kopf-Bilanz und wie die Gruppe tippt – alles aus Turnier-eigenen Daten, keine externe API nötig
- 🎮 **Solo-Modus**: allein gegen **Computer-Gegner** spielen (Form-Orakel, Heimvorteil, Remis-König, Zufall) – die Spielleitung tippt auf Wunsch selbst mit
- ⚡ **Spielplan & Ergebnisse automatisch** von [OpenLigaDB](https://www.openligadb.de) (Bundesliga, 2./3. Liga, DFB-Pokal, Champions League u. v. m.) – Ergebnisse kurz nach Abpfiff, ohne Abtippen
- 🏟️ **Mehrere Turniere/Ligen parallel** möglich (z. B. Bundesliga + Pokal gleichzeitig) – bei nur einem Turnier bleibt alles wie gewohnt einfach, ohne Umschalter
- 🏆 **Live-Tabelle** mit deterministischer Wertung (Tendenz/Differenz/Exakt, K.-o.- und Außenseiter-Bonus) – funktioniert für Liga, Pokal, Gruppenphase+K.o. oder Schweizer Modus gleichermaßen
- 🃏 **Joker** mit automatischen Effekten (Verdoppeln, Sabotage, Schutzschild, Tausch, …) – frei erweiterbar
- 🔮 **Geheime Missionen**, 🎯 **Wochen-Challenges**, 🏅 **Sonderwertungen**, 🌀 **Chaos-Events** – alles im Browser editierbar
- 🎚️ **Nur-Tippspiel-Schalter** – blendet alle Extras mit einem Klick aus (klassisches Tippspiel)
- 🌍 **Zweisprachig** (Deutsch / Englisch), folgt dem Browser und jederzeit umschaltbar
- 📱 **Mobil-optimiert**: untere Tab-Leiste, große Buttons, Erstlogin-Tutorial, Hilfe-Seite
- 🛠️ **Admin-Bereich**: Spieler, Spielplan (inkl. JSON-Import), Ergebnisse, Punkte-Anpassungen, Passwort-Reset
- 🔒 **Sicherheit**: CSRF-Schutz, Bruteforce-Bremse beim Login, sinnvolle Sicherheitsheader, gehärtete Session-Cookies

## Screenshots

| Tabelle | Joker | Hilfe |
|:---:|:---:|:---:|
| ![Tabelle](docs/table.png) | ![Joker](docs/joker.png) | ![Hilfe](docs/help.png) |

## Dokumentation

Ausführliche Anleitungen stehen im **[Wiki](../../wiki)**: Installation, Betrieb im Internet mit HTTPS, Saison-Ablauf, Wertungsregeln, Backups & Updates sowie eine FAQ.

Ein Helfer-Skript (`import_helper.py`) lädt Spielpläne von [openfootball](https://github.com/openfootball) und erzeugt die Import-Datei – nicht nur für die WM, sondern auch für EM, Champions League, Europa League und Conference League (`python3 import_helper.py --list` zeigt alle Presets).

## Mehrere Turniere/Ligen

ORAKEL FC ist nicht auf die WM festgelegt: Unter **Admin → Turniere** legst du
beliebig viele Turniere an (z. B. „Bundesliga 25/26“ und „DFB-Pokal“
gleichzeitig) – jedes mit eigenem Spielplan, eigenen Jokern/Missionen/Awards
und eigener Tabelle. Ein Format (Liga, Pokal, Gruppenphase+K.o., Schweizer
Modus) bestimmt nur die Vorbelegung der Spieltag-/Phasen-Bezeichnung, die
Wertung ist für alle gleich. Spieler:innen haben einen Login und können in
mehreren Turnieren gleichzeitig mitspielen.

Bei genau **einem** aktiven Turnier (der Normalfall für die meisten
Freundesrunden) ändert sich an der Bedienung nichts – kein Umschalter, kein
Extra-Klick. Der Umschalter in der Navigation erscheint erst, sobald ein
zweites Turnier aktiv ist. Bestehende Installationen werden beim Update
automatisch in ein Default-Turnier überführt, alle Daten bleiben erhalten.

Spielpläne für WM, EM, Champions League, Europa League und Conference League
lädt `import_helper.py` direkt von openfootball (siehe unten); für jede
andere Liga/jeden anderen Pokal reicht der bereits eingebaute generische
JSON-Import unter *Admin → Spiele*.

---

## 1. Schnellstart (Docker)

```bash
# 1. Ins Projektverzeichnis wechseln
cd orakel-fc

# 2. Konfiguration anlegen und anpassen
cp .env.example .env
nano .env          # SECRET_KEY + ADMIN_PASSWORD setzen!

# 3. Starten
docker compose up -d --build
```

Die App lauscht jetzt auf **`127.0.0.1:8090`** (nur lokal – nach außen geht es über nginx, siehe Schritt 3).

Logs ansehen / stoppen:
```bash
docker compose logs -f
docker compose down
```

### SECRET_KEY erzeugen
```bash
openssl rand -hex 32
```

---

## 2. Erster Login

Öffne `http://<pi-ip>:8090/login` (oder gleich deine Domain nach Schritt 3) und melde dich mit den Daten aus deiner `.env` an (Standard: `admin` / dein `ADMIN_PASSWORD`).

Der Admin-Account **spielt selbst nicht mit** (taucht also nicht in der Tabelle auf). Lege im Admin-Bereich unter **Spieler** alle Mitspieler:innen an – jede:r bekommt Name + Passwort.

---

## 3. Hinter deinen nginx hängen

Du hast Domain + nginx schon – es fehlt nur ein vhost:

```bash
# 1. In der Datei orakel-fc.nginx.conf die Domain anpassen, dann:
sudo cp orakel-fc.nginx.conf /etc/nginx/sites-available/orakel-fc
sudo ln -s /etc/nginx/sites-available/orakel-fc /etc/nginx/sites-enabled/

# 2. Testen + neu laden
sudo nginx -t && sudo systemctl reload nginx

# 3. HTTPS holen (certbot ergänzt den 443-Block automatisch)
sudo certbot --nginx -d orakel.deine-domain.tld
```

DNS-A-Record der Subdomain auf deine IP zeigen lassen (bei dynamischer Heim-IP per DDNS/Domain-API aktuell halten).

---

## 4. Saison-Ablauf

| Schritt | Wo | Was |
|--------|-----|-----|
| **Spieler anlegen** | Admin → Spieler | Name + Passwort für jede:n |
| **Spielplan einlesen** | Admin → Spiele | Wettbewerb wählen und automatisch holen, einzeln anlegen **oder** als JSON importieren |
| **Geheime Missionen verteilen** | Admin → Missionen zuweisen | Jede:r kriegt eine – sieht nur die eigene |
| **Getippt wird** | von den Spieler:innen unter „Tippen" | Sperrt automatisch zum Anpfiff |
| **Ergebnisse eintragen** | Admin → Spiele | Automatisch (OpenLigaDB) oder von Hand: Tor:Tor, ggf. „Überraschung"/„KO" anhaken |
| **Joker** | Spieler unter „Joker", Admin sieht „Gespielte Joker" | Auto-Effekte rechnen sich selbst |
| **Sonderfälle** | Admin → Anpassungen | Manueller Bonus/Malus mit Begründung |
| **Challenge-/Award-Gewinner** | Admin → Katalog | Gewinner:in auswählen, Punkte fließen automatisch |

### Solo-Modus & Computer-Gegner
Unter **Admin → Solo & Computer-Gegner**:

- **Selbst mitspielen**: Du tippst mit deinem Admin-Konto und stehst in der Tabelle.
- **Computer-Gegner** dazuschalten. Sie tippen 2 Stunden vor Anpfiff automatisch, stehen ganz normal in der Tabelle und zeigen ihre Tipps nach dem Anpfiff im ℹ️ beim Spiel:

| Bot | Strategie |
|---|---|
| 🤖 Form-Orakel | Form der letzten Spiele (wie der Tipp-Vorschlag) |
| 🤖 Heimvorteil | immer 2:1 |
| 🤖 Remis-König | immer 1:1 |
| 🤖 Zufall | typisches Fußball-Ergebnis, nach Häufigkeit gewürfelt |

Bots spielen keine Joker und keine Risiko-Tipps, können sich nicht einloggen und zählen nicht zur „Tipp der Gruppe"-Verteilung.

### Spielplan & Ergebnisse automatisch (OpenLigaDB)
Unter **Admin → Spiele → Spielplan & Ergebnisse automatisch** einen Wettbewerb wählen (oder ein beliebiges
[OpenLigaDB-Kürzel](https://api.openligadb.de/getavailableleagues) eintragen) – die App holt den Spielplan und trägt
danach alle paar Minuten Ergebnisse und Verschiebungen nach. Gewertet wird das Ergebnis nach Verlängerung, ohne
Elfmeterschießen. Von Hand eingetragene Ergebnisse werden nie überschrieben; weicht die Quelle ab, steht das im Status.
Dafür braucht der Container ausgehenden Zugriff auf `api.openligadb.de`.

### Spielplan-Import (JSON)
Unter *Admin → Spiele* eine Liste einfügen:
```json
[
  {"home":"Mexiko","away":"Polen","kickoff":"2026-06-11T18:00","matchday":"1","stage":"Gruppe A"},
  {"home":"Kanada","away":"Schweiz","kickoff":"2026-06-12T21:00","matchday":"1","stage":"Gruppe B","knockout":false}
]
```
Pflichtfelder: `home`, `away`, `kickoff` (`YYYY-MM-DDTHH:MM`). Optional: `matchday`, `stage`, `knockout`. Für WM, EM, Champions League, Europa League und Conference League erzeugt `import_helper.py` diese Datei automatisch (siehe oben); für jede andere Liga/jeden anderen Pokal formst du deinen Spielplan einmalig selbst in dieses Format um.

```bash
python3 import_helper.py --list                                          # verfügbare Turniere
python3 import_helper.py --competition champions-league --season 2026-27
python3 import_helper.py --competition euro2028
```

---

## 5. ⭐ Mit eigenen Ideen erweitern (der Clou)

Alle „Kataloge" sind **im Browser editierbar** – kein Deploy nötig. Im Admin-Bereich gibt es je eine Seite zum Anlegen/Bearbeiten/Löschen für:

- **Joker** · **Missionen** · **Challenges** · **Sonderwertungen (Awards)** · **Chaos-Events**

Neue Idee = neuer Eintrag, fertig. Du kannst klein starten und über die Saison immer mehr dazupacken.

### Joker-Auto-Effekte
Beim Anlegen eines Jokers wählst du ein `auto_effect`. Die App rechnet diese automatisch:

| Effekt | Wirkung |
|--------|---------|
| `double` | Verdoppelt die Punkte **eines gewählten Spiels** |
| `triple` | Verdreifacht **einen ganzen Spieltag** |
| `allin` | Tagesertrag auf 1 Spiel: Tendenz trifft → ×3, sonst 0 |
| `lucky` | 0 Punkte an einem Spieltag → trotzdem 3 Trostpunkte |
| `sabotage` | Halbiert die Tagespunkte eines Gegners |
| `shield` | Macht einen Spieltag immun gegen Sabotage |
| `swap` | Schlechtester Spieltag zählt wie der Liga-Durchschnitt |
| `manual` | Kein Automatismus – du wertest ihn über **Anpassungen** |

Für alles Kreative, das sich nicht automatisieren lässt (Chaos-Joker, Wett-Einsätze, Kaffeeküchen-Bußen): einfach `manual` wählen und die Punkte unter **Admin → Anpassungen** mit Begründung buchen (positiv = Bonus, negativ wie `-4` = Malus).

---

## 6. Wertungssystem

**Pro Tipp:**
- Richtige Tendenz: **3**
- Richtige Tordifferenz: **5**
- Exaktes Ergebnis: **8**

**Boni (nur bei richtiger Tendenz):**
- K.-o.-Spiel: **+2**
- Als „Überraschung" markiert: **+3**

**Risiko-Tipp** (max. 1 pro Spieltag): richtig → **×2**, falsch → **−4**.

Dazu kommen Missions-, Challenge- und Award-Punkte sowie manuelle Anpassungen. Die Tabelle aktualisiert sich live.

---

## 7. Backup & Update

**Alle Daten** liegen in einer einzigen Datei: `./data/orakel.db`.
```bash
# Backup
cp data/orakel.db data/orakel-backup-$(date +%F).db
```

**Update** (Daten bleiben erhalten, da im Volume):
```bash
git pull        # oder neue Dateien einspielen
docker compose up -d --build
```

---

## 8. Sicherheit

- **`SECRET_KEY`** und **`ADMIN_PASSWORD`** in `.env` unbedingt ändern.
- Der Container ist an `127.0.0.1` gebunden – von außen nur über nginx + HTTPS erreichbar.
- Die App läuft im Container als eigener Benutzer `orakel`, nicht als root. Bestehende `data/`-Ordner übernimmt sie beim Start automatisch.
- Für eine kleine Freundesrunde (5–15 Leute) ist 1 Worker + SQLite ideal. Erst bei sehr vielen gleichzeitigen Schreibzugriffen lohnt ein Umstieg auf Postgres.

---

## 9. Tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pip install pytest
python3 -m pytest tests/      # 111 Tests: Wertung, Login, Routen, Turniere, Import, Statistik, Bots, OpenLigaDB, Joker-Regeln
```

---

## Projektstruktur

```
orakel-fc/
├── app.py                  # App-Setup: Konfiguration, Extensions, Blueprint-Registrierung
├── extensions.py           # db, csrf (Flask-Extension-Instanzen)
├── models.py                # SQLAlchemy-Modelle (Player, Match, Tip, Joker, Competition, …)
├── competitions.py          # Turnier-Auswahl (aktuelles Turnier, Umschalter, Mitgliedschaften)
├── auth.py                  # Login, Bruteforce-Schutz, Open-Redirect-Schutz, Decorators
├── scoring.py                # Wertungs-Engine (Punkteberechnung, Tabelle)
├── settings.py                # Key/Value-Einstellungen (z. B. Nur-Tippspiel-Modus)
├── security.py                # HTTP-Sicherheitsheader
├── i18n_helpers.py            # Sprachauswahl-Logik (nutzt i18n.py)
├── i18n.py                    # Übersetzungstabelle (Deutsch → Englisch)
├── catalog_config.py          # Gemeinsame Konfiguration für Joker-Effekte & Admin-Kataloge
├── bots.py                    # Computer-Gegner (Strategien, automatische Tipps)
├── feeds.py                   # Spielplan & Ergebnisse von OpenLigaDB
├── jobs.py                    # Hintergrund-Job (Bot-Tipps, Ergebnis-Abgleich)
├── routes/
│   ├── public.py            # Routen für Spieler:innen (Tippen, Joker, Tabelle, …)
│   └── admin.py              # Admin-Routen (Spieler, Spielplan, Kataloge, Anpassungen)
├── templates/              # alle HTML-Seiten
├── static/style.css        # ORAKEL-Design (dunkel, grün/gold)
├── tests/                    # pytest-Suite (Wertung, Auth, Routen, Turniere, Import, Solo, Feeds)
├── import_helper.py          # Spielplan-Import: WM/EM/Champions League/Europa League/…
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── orakel-fc.nginx.conf    # fertiger nginx-Server-Block
└── .env.example            # Konfig-Vorlage
```

Viel Spaß – und möge der/die beste Orakel gewinnen. 🏆

---

## Lizenz

Veröffentlicht unter der **MIT-Lizenz** (siehe `LICENSE`). Du darfst die Software frei
nutzen, anpassen und weitergeben. Pull Requests und Ideen sind willkommen.

## Mitwirken / Eigene Instanz

1. Repo klonen, `cp .env.example .env` und Werte setzen (`SECRET_KEY`, `ADMIN_PASSWORD`).
2. `docker compose up -d --build` – App läuft auf `127.0.0.1:8090`.
3. Für den Internet-Betrieb einen Reverse-Proxy mit HTTPS davorsetzen (Nginx Proxy Manager,
   Caddy oder nginx + certbot) – Schritt für Schritt in `BETRIEB.md`.

> Hinweis: `.env` und der `data/`-Ordner (Datenbank) sind in `.gitignore` ausgeschlossen
> und gehören **nie** ins Repository.
