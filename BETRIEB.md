# Betrieb & Produktion – ORAKEL FC

Diese Anleitung beschreibt den laufenden Betrieb: HTTPS, Reverse Proxy, Zertifikate,
Sicherheit, Backups und Updates. Als Beispiel dient dieser Aufbau:

- ein Raspberry Pi mit Docker
- Nginx Proxy Manager (NPM) als Reverse Proxy, ebenfalls als Container
- die Domain `example.com`, Port 80 und 443 im Router auf den Pi weitergeleitet
- ORAKEL FC und NPM im gemeinsamen Docker-Netz `proxy`

Das Netz `proxy` muss vor dem ersten Start vorhanden sein: `docker network create proxy`.
Der NPM-Container muss ebenfalls daran hängen, sonst erreicht er die App nicht. In den
Befehlen unten heißt er `Nginx_Proxy_Manager`; wie er bei dir heißt, zeigt `docker ps`.

> NPM übernimmt HTTPS, Reverse Proxy und die Erneuerung der Zertifikate. Ein eigenes
> nginx, Caddy oder certbot auf dem Pi brauchst du dann nicht. Die mitgelieferte Datei
> `orakel-fc.nginx.conf` ist für ein nginx gedacht, das direkt auf dem Server läuft.

---

## 1. Architektur in einem Bild

```
Browser (Handy/PC)
   │  https://orakel.example.com
   ▼
Öffentliches DNS  →  A-Record auf deine WAN-IP
   ▼
Router  →  Portweiterleitung 80/443 auf den Pi (192.168.1.50)
   ▼
Nginx Proxy Manager  →  TLS/HTTPS, wählt per Hostname den Dienst
   ▼  (Docker-Netz "proxy", per Container-Name)
orakel-fc  →  gunicorn :8090  →  Flask  →  SQLite (/app/data/orakel.db)
```

Die App veröffentlicht nur einen lokalen Port (`127.0.0.1:8090`), der vom Pi selbst aus
erreichbar ist. Alle anderen kommen über NPM. Liegt auf 8090 schon ein anderer Dienst,
ändert `ORAKEL_BIND` in der `.env` den Port, zum Beispiel `127.0.0.1:8097`.

---

## 2. HTTPS / Let's Encrypt (über NPM)

Im NPM-Web-UI unter **Hosts → Proxy Hosts → Add Proxy Host**:

**Reiter Details**
- Domain Names: `orakel.example.com`
- Scheme: `http`
- Forward Hostname / IP: `orakel-fc`  (Container-Name, **nicht** die IP)
- Forward Port: `8090`  (interner Port)
- Block Common Exploits: **an**
- Websockets Support: **an**

**Reiter SSL**
- SSL Certificate: **Request a new SSL Certificate**
- Force SSL: **an**
- HTTP/2 Support: **an**
- HSTS Enabled: **an** (sorgt dafür, dass Browser nur noch HTTPS nutzen)
- Let's-Encrypt-AGB akzeptieren → **Save**

Läuft die Seite über HTTPS, in der `.env` `COOKIE_SECURE=1` setzen und
`docker compose up -d` ausführen. Der Browser schickt das Login-Cookie dann nur noch
verschlüsselt.

Voraussetzungen, damit das Zertifikat ausgestellt werden kann:
- DNS-A-Record der Subdomain zeigt auf deine WAN-IP.
- Router leitet Port **80 und 443** auf den Pi weiter (80 wird für die Domain-Prüfung gebraucht).

---

## 3. Automatische Zertifikatserneuerung

**Nichts zu tun** – NPM erneuert Let's-Encrypt-Zertifikate automatisch (rund 30 Tage
vor Ablauf, Gültigkeit je 90 Tage). Kontrolle bei Bedarf:

- NPM → **SSL Certificates**: dort siehst du je Zertifikat das Ablaufdatum und „Renew".
- Eine manuelle Erneuerung ist nur nötig, wenn etwas schiefgelaufen ist (dann „Renew Now").

Wichtig ist nur, dass Port 80 von außen erreichbar bleibt – sonst scheitert die Erneuerung.

---

## 4. Sicherheits-Header

Die App setzt die wichtigsten Sicherheitsheader selbst. Bei jeder Antwort werden gesetzt:

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: SAMEORIGIN`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: geolocation=(), microphone=(), camera=()`
- eine tolerante `Content-Security-Policy` (erlaubt Google Fonts + Inline-Styles)
- `Strict-Transport-Security` (HSTS), sobald der Zugriff über HTTPS läuft

Zusätzlich aktivierst du in NPM oben **Block Common Exploits**, **Force SSL** und
**HSTS** – das ist die Verstärkung auf Proxy-Ebene. Eigene Header bräuchtest du nur,
wenn du etwas verschärfen willst (Proxy-Host → **Advanced**, Feld „Custom Nginx
Configuration"). Doppelte Header schaden nicht.

> Eine strenge **Content-Security-Policy (CSP)** ist bewusst **nicht** vorgegeben:
> Die App lädt Schriften von Google Fonts und nutzt einige Inline-Styles/-Skripte.
> Eine zu strenge CSP würde das Layout zerschießen. Wer es trotzdem will, sollte
> `fonts.googleapis.com`/`fonts.gstatic.com` sowie `'unsafe-inline'` erlauben und gut testen.

Test der Header (von einem PC):
```bash
curl -sI https://orakel.example.com/ | grep -iE "strict-transport|x-frame|x-content|referrer"
```

---

## 5. Backups

Alle App-Daten stecken in **einer Datei**: `~/orakel-fc/data/orakel.db`
(Spieler, Tipps, Spiele, Joker, Ergebnisse). Zusätzlich lohnt ein Backup der
**NPM-Konfiguration** (Proxy-Hosts + Zertifikate).

### 5.1 Einfaches tägliches Backup der Spiel-Datenbank

Skript `~/backup-orakel.sh`:
```bash
#!/bin/bash
set -e
BACKUP_DIR=~/backups
mkdir -p "$BACKUP_DIR"
TS=$(date +%F_%H%M)

# Konsistente Kopie (auch wenn die App gerade schreibt):
docker exec orakel-fc python -c "import sqlite3; s=sqlite3.connect('/app/data/orakel.db'); d=sqlite3.connect('/app/data/_backup.db'); s.backup(d); d.close(); s.close()"
docker cp orakel-fc:/app/data/_backup.db "$BACKUP_DIR/orakel-$TS.db"
docker exec orakel-fc rm -f /app/data/_backup.db

# Backups älter als 30 Tage aufräumen
find "$BACKUP_DIR" -name 'orakel-*.db' -mtime +30 -delete
echo "Backup: $BACKUP_DIR/orakel-$TS.db"
```
Einmal von Hand starten (legt auch `~/backups` an), dann täglich um 03:00 per Cron:
```bash
chmod +x ~/backup-orakel.sh
~/backup-orakel.sh
crontab -e
# folgende Zeile einfügen:
0 3 * * * $HOME/backup-orakel.sh >> $HOME/backups/backup.log 2>&1
```

### 5.2 NPM-Daten sichern
NPM legt Konfiguration und Zertifikate in seinen Volumes/Ordnern ab (meist
`data/` und `letsencrypt/` im NPM-Verzeichnis). Sichere diese Ordner gelegentlich mit
(Pfad an dein NPM-Verzeichnis anpassen):
```bash
tar czf ~/backups/npm-$(date +%F).tgz -C ~/<npm-verzeichnis> data letsencrypt
```

### 5.3 Wiederherstellen der Spiel-Datenbank
```bash
cd ~/orakel-fc
docker compose down
sudo cp ~/backups/orakel-2026-06-15_0300.db data/orakel.db   # gewünschtes Backup
docker compose up -d
docker restart Nginx_Proxy_Manager
```
`sudo` ist nötig, weil `data/` dem App-Benutzer im Container gehört.

---

## 6. Updates einspielen

Neue Versionen stehen im [Changelog](CHANGELOG.md). Einspielen per Git:

```bash
# 1. Neuen Stand holen (data/ und .env sind nicht im Repo und bleiben unberührt):
cd ~/orakel-fc
git pull

# 2. Neu bauen + ggf. Migration + NPM auffrischen:
docker compose up -d --build
# Falls ein Migrationsskript mitgeliefert wird (z.B. fix_umlauts.py), einmal:
# docker compose exec orakel-fc python fix_umlauts.py
docker restart Nginx_Proxy_Manager
```

**Warum der NPM-Neustart?** Beim Neubau bekommt der Container eine neue interne
IP. NPM merkt sich die alte und liefert sonst „502 Bad Gateway". Ein Neustart von
NPM frischt das auf.

**Kontrolle nach dem Update:**
```bash
docker compose ps                                   # orakel-fc "healthy"
curl -sI https://orakel.example.com/login | head -1 # HTTP/1.1 200 OK
```

> `data/` (die Datenbank) und `.env` liegen nicht im Repo und werden beim Update
> nie überschrieben. Trotzdem vor größeren Updates ein Backup ziehen (Abschnitt 5).

> **Ab 1.4.0:** Steht in der `.env` noch der Beispielwert für `SECRET_KEY`, startet die App
> nicht. Einen eigenen Wert erzeugt `openssl rand -hex 32`. Dasselbe gilt, solange ein Admin
> das Beispielpasswort hat: `ADMIN_PASSWORD` ändern, beim nächsten Start gilt das neue.
> Bricht `git pull` wegen der `docker-compose.yml` ab, weil dort der Port geändert ist:
> `git checkout -- docker-compose.yml`, dann noch einmal `git pull`. Den Port legt jetzt
> `ORAKEL_BIND` in der `.env` fest. Nach dem Update melden sich alle einmal neu an.

> **Mehrere Turniere (ab 1.2.0):** Der Umstieg auf das neue
> Competition-Modell läuft beim ersten Start nach dem Update automatisch mit
> (fehlende Spalten werden ergänzt, ein Default-Turnier aus dem bisherigen
> `LEAGUE_NAME` angelegt, alle bestehenden Daten dorthin überführt). Kein
> zusätzliches Migrationsskript nötig – trotzdem gilt: vorher Backup ziehen.

---

## 7. Routine-Checks & Fehlersuche

| Symptom | Wahrscheinliche Ursache | Lösung |
|---------|------------------------|--------|
| 502 Bad Gateway | NPM hat alte Container-IP | `docker restart Nginx_Proxy_Manager` |
| Seite nicht erreichbar | Container aus / ungesund | `cd ~/orakel-fc && docker compose ps`, ggf. `up -d` |
| Zertifikat-Fehler | Port 80 nicht erreichbar / DNS falsch | Portweiterleitung & A-Record prüfen |
| „no configuration file provided" | Falscher Ordner | erst `cd ~/orakel-fc`, dann `docker compose …` |
| Container startet immer wieder neu, im Log steht `SECRET_KEY ist nicht gesetzt oder noch der Beispielwert` | kein eigener Schlüssel in der `.env` | Wert mit `openssl rand -hex 32` erzeugen, eintragen, `docker compose up -d` |
| dasselbe mit `ADMIN_PASSWORD ist leer oder noch der Beispielwert` | kein eigenes Admin-Passwort in der `.env` | Passwort eintragen, `docker compose up -d` |
| Änderungen wirken nicht | Image nicht neu gebaut | `docker compose up -d --build` |

Nützliche Befehle:
```bash
cd ~/orakel-fc
docker compose logs --tail=50      # App-Logs
docker compose ps                  # Status/Health
docker stats orakel-fc --no-stream # CPU/RAM
```

---

## 8. Spieler einladen (Vorlage)

Login läuft über **Name + Passwort**, das du als Spielleitung vergibst
(Admin → Spieler). Eine Einladung kann so aussehen:

```
🎉 Willkommen zum ORAKEL FC – unserem Tippspiel zur {TURNIER}!

Tippe die Spiele und sammle Punkte gegen den Rest der Truppe.

📱 Läuft direkt im Browser – nichts installieren
⚽ Tipp in wenigen Sekunden abgegeben
🃏 Coole Joker für extra Spannung
🏆 Laufende Rangliste

Dein Zugang:
🔗 Link:        https://orakel.example.com
👤 Benutzer:    {NAME}
🔑 Passwort:    {PASSWORT}

Tipp: Beim ersten Öffnen erscheint eine kurze Einführung. Viel Erfolg! 🍀
```

Ersetze `{TURNIER}`, `{NAME}` und `{PASSWORT}` passend. Jede:r kann das Passwort
danach selbst unter **Passwort** ändern (empfehlen!). Aus Sicherheitsgründen lassen
sich Passwörter nicht auslesen – wenn jemand seins vergisst, setzt du unter
**Admin → Spieler** ein neues.

---

## 9. Gut zu wissen

- **watchtower** aktualisiert nur Images aus einer Registry. ORAKEL FC wird lokal
  gebaut (kein Registry-Image) und daher **nicht** automatisch verändert – Updates
  machst du bewusst über Abschnitt 6.
- Für ~5–15 Mitspieler:innen sind 1 gunicorn-Worker + SQLite mehr als genug.
- Die App läuft im Container als eigener Benutzer `orakel`, nicht als root. Einen
  vorhandenen `data/`-Ordner übernimmt sie beim Start.
- Die Zeitsperre der Tipps richtet sich nach `APP_TIMEZONE` (Standard Europe/Zurich),
  unabhängig von der Zeitzone des Containers. Die Uhr selbst muss stimmen (`timedatectl`).
  Bis 1.3.3 galt die Container-Uhr (UTC) – Tipps wurden dadurch 1–2 Stunden zu spät gesperrt.
- Für Computer-Gegner und automatische Ergebnisse läuft in der App ein Hintergrund-Job
  (alle 5 Minuten). Er braucht ausgehenden Zugriff auf `api.openligadb.de`; abschalten mit
  `ORAKEL_JOBS=0` in der `.env`.
