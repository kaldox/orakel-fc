# ORAKEL FC

Selbst gehostetes Tippspiel für die Freundesrunde: Bundesliga, Champions League, WM, EM oder eine eigene Liga. Spielplan und Ergebnisse holt die App selbst. Wer allein tippt, spielt gegen Computer-Gegner.

[![CI](https://github.com/kaldox/orakel-fc/actions/workflows/ci.yml/badge.svg)](https://github.com/kaldox/orakel-fc/actions/workflows/ci.yml)

Deutsch · [English](README.en.md)

![Tabelle nach 14 Spieltagen mit sieben Mitspielenden und zwei Computer-Gegnern](docs/screenshots/tabelle-de.png)

| Tippen | Joker | Computer-Gegner |
|:---:|:---:|:---:|
| <img src="docs/screenshots/tippen-de.png" width="250" alt="Tippseite mit Formkurve, Tipp-Vorschlag und den Tipps der Gruppe"> | <img src="docs/screenshots/joker-de.png" width="250" alt="Joker auswählen und einsetzen"> | <img src="docs/screenshots/solo-de.png" width="250" alt="Computer-Gegner im Admin-Bereich auswählen"> |

## Funktionen

- **Tippen bis zum Anpfiff**, danach ist gesperrt. Pro Spieltag geht ein Risiko-Tipp: doppelte Punkte oder 4 Punkte Abzug.
- **Spielplan und Ergebnisse automatisch** von [OpenLigaDB](https://www.openligadb.de), meist kurz nach Abpfiff. Von Hand eingetragene Ergebnisse überschreibt die App nie.
- **Computer-Gegner**, die nach Form, immer auf Heimsieg, immer auf Unentschieden oder zufällig tippen.
- **Info zu jedem Spiel**: Form beider Teams, direkte Duelle, Tipps der Gruppe und ein Vorschlag.
- **Joker, geheime Missionen, Challenges, Awards und Chaos-Events.** Alles lässt sich im Browser ändern und ergänzen. Ein Schalter blendet die Extras aus, dann bleibt ein klassisches Tippspiel.
- **Mehrere Turniere gleichzeitig**, jedes mit eigener Tabelle. Jede Person braucht nur einen Login.
- **Deutsch und Englisch**, für Handy und PC.

Die App ist mit Flask und SQLite gebaut und läuft in einem Container. Für eine Runde von 5 bis 15 Leuten reicht ein Raspberry Pi.

## Installation

Voraussetzung ist Docker mit Compose.

```bash
git clone https://github.com/kaldox/orakel-fc.git
cd orakel-fc
cp .env.example .env
nano .env                      # SECRET_KEY und ADMIN_PASSWORD setzen
docker network create proxy    # nur beim ersten Mal
docker compose up -d --build
```

Einen `SECRET_KEY` erzeugt `openssl rand -hex 32`. Das Netzwerk `proxy` verbindet die App mit einem Reverse-Proxy. Es muss auch ohne Proxy vorhanden sein, sonst startet Compose nicht.

Die App läuft danach unter `http://127.0.0.1:8090` und ist nur auf dem Server selbst erreichbar. Zum Ausprobieren im Heimnetz `ORAKEL_BIND=8096` in die `.env` schreiben, `docker compose up -d` wiederholen und `http://<server-ip>:8096` öffnen.

Anstoßzeiten und Tipp-Sperre richten sich nach mitteleuropäischer Zeit. Eine andere Zeitzone setzt `APP_TIMEZONE` in der `.env`.

## Erste Schritte

1. Mit `admin` und deinem `ADMIN_PASSWORD` anmelden.
2. **Admin → Spiele & Ergebnisse**: Wettbewerb wählen und auf „Speichern & jetzt abgleichen“ klicken.
3. **Admin → Spieler**: für jede Person ein Konto anlegen.
4. Wer allein spielt, klickt im Admin-Bereich auf „Selbst mitspielen“ und wählt Computer-Gegner aus.

Während der Saison verteilst du geheime Missionen unter **Missionen zuweisen**, trägst Gewinner von Challenges und Awards im jeweiligen Katalog ein und buchst alles Übrige mit Begründung unter **Punkte-Anpassungen**. Weitere Turniere legst du unter **Turniere** an. Sobald ein zweites aktiv ist, erscheint oben ein Umschalter.

## Punkte

| Tipp | Punkte |
|---|---|
| Richtige Tendenz | 3 |
| Richtige Tordifferenz | 5 |
| Exaktes Ergebnis | 8 |
| K.-o.-Spiel mit richtiger Tendenz | +2 |
| „Überraschung“ (markiert die Spielleitung) mit richtiger Tendenz | +3 |
| Risiko-Tipp | ×2 oder −4 |

Dazu kommen Punkte aus Jokern, Missionen, Challenges und Anpassungen. Awards sind Ehrentitel ohne Punkte. Nach einer Verlängerung zählt deren Ergebnis, das Elfmeterschießen nicht. Gleich viele Punkte ergeben denselben Rang.

<details>
<summary>Effekte für eigene Joker</summary>

Wer im Katalog einen Joker anlegt, wählt einen dieser Effekte. Die App rechnet ihn selbst aus. Den Verdoppler kann man bis zum Anpfiff des Spiels setzen, All-In und die Joker für einen Spieltag nur, solange an diesem Spieltag noch kein Spiel begonnen hat.

| Effekt | Wirkung |
|---|---|
| Verdoppler | verdoppelt die Punkte eines gewählten Spiels |
| Comeback | verdreifacht einen Spieltag, nur für die untere Tabellenhälfte |
| All-In | Tendenz im gewählten Spiel richtig: Tagespunkte ×3, sonst 0 |
| Glücksjoker | 0 Punkte an einem Spieltag werden zu 3 |
| Sabotage | halbiert die Tagespunkte einer anderen Person |
| Schutzschild | macht einen Spieltag immun gegen Sabotage |
| Tausch | der schlechteste Spieltag zählt wie der Durchschnitt der Runde |
| Manuell | kein Automatismus, Punkte über **Punkte-Anpassungen** |

</details>

## Wettbewerbe

Zur Auswahl stehen Bundesliga, 2. und 3. Liga, DFB-Pokal und Champions League. Alles Weitere geht über das [OpenLigaDB-Kürzel](https://api.openligadb.de/getavailableleagues), zum Beispiel `uel2026` für die Europa League oder `uecl2026` für die Conference League. Ein Turnier gehört zu einem Wettbewerb in einer Saison. Für die nächste legst du ein neues an.

Fehlt ein Wettbewerb dort, lässt sich der Spielplan unter **Spiele & Ergebnisse** als JSON einfügen:

```json
[
  {"home": "Mexiko", "away": "Polen", "kickoff": "2026-06-11T18:00", "matchday": "1", "stage": "Gruppe A"}
]
```

`home`, `away` und `kickoff` sind Pflicht, `matchday`, `stage` und `knockout` freiwillig. Für Welt- und Europameisterschaften erzeugt `import_helper.py` die Datei aus den Daten von [openfootball](https://github.com/openfootball), mit Anstoßzeiten in Schweizer Zeit. Für eine andere Zeitzone stellst du dem Befehl zum Beispiel `APP_TIMEZONE=Europe/London` voran.

```bash
python3 import_helper.py --list
python3 import_helper.py --competition euro2028
```

## Betrieb im Internet

Nur hinter einem Reverse-Proxy mit HTTPS und mit `COOKIE_SECURE=1` in der `.env`. Die [Betriebsanleitung](BETRIEB.md) zeigt das mit Nginx Proxy Manager, dazu Backups, Wiederherstellung und Fehlersuche. Für ein nginx direkt auf dem Server liegt [orakel-fc.nginx.conf](orakel-fc.nginx.conf) bei.

Alle Daten liegen in `data/orakel.db` und bleiben bei einem Update erhalten:

```bash
git pull
docker compose up -d --build
```

Was sich geändert hat, steht im [Changelog](CHANGELOG.md).

## Entwicklung

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python3 -m pytest
SECRET_KEY=dev python3 app.py    # http://127.0.0.1:8090, Login admin / admin
```

Hinweise für Beiträge stehen in [CONTRIBUTING.md](CONTRIBUTING.md). Sicherheitslücken bitte vertraulich melden, siehe [SECURITY.md](SECURITY.md).

## Lizenz

[MIT](LICENSE)
