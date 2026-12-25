# Changelog

Alle nennenswerten Änderungen an ORAKEL FC, neueste Version zuerst.
Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionen nach
[Semantic Versioning](https://semver.org/lang/de/). Die Git-Historie beginnt am 14.08.2026
neu (Stand 1.1.1); Version 1.0.0 ist über ihren Tag weiter erreichbar, von 1.1.0 gibt es
keinen eigenen Commit mehr. Die Versionen ab 1.1.1 wurden nachträglich aus der Git-Historie
zugeordnet; das Datum ist jeweils das des letzten Commits der Version.

| Version | Datum | Das Wichtigste |
|---|---|---|
| [1.4.0](#140--2026-12-24) | 2026-12-24 | Solo-Modus mit Computer-Gegnern, Spielplan & Ergebnisse automatisch (OpenLigaDB), Tipp-Sperre in Ortszeit, Joker-Regeln und Sitzungen abgesichert |
| [1.3.3](#133--2026-11-05) | 2026-11-05 | Container ohne root, Flask-WTF 1.3.0, Docker-Test in der CI, Doku aufgeräumt |
| [1.3.2](#132--2026-09-26) | 2026-09-26 | gunicorn-Sicherheitsupdate, Start-Test in der CI |
| [1.3.1](#131--2026-09-02) | 2026-09-02 | Sicherheitsrichtlinie, Beitragsleitfaden, CI mit allen Tests |
| [1.3.0](#130--2026-08-16) | 2026-08-16 | Tipp-Vorschlag mit Begründung, Name ohne „2026" |
| [1.2.0](#120--2026-08-15) | 2026-08-15 | Mehrere Turniere parallel, Spielplan-Import für WM/EM/Europapokal, Info-Panel beim Tippen |
| [1.1.1](#111--2026-08-14) | 2026-08-14 | Flask-Sicherheitsupdate |
| [1.1.0](#110--2026-06-22) | 2026-06-22 | Code in Module aufgeteilt, 52 Tests, Betriebsanleitung |
| [1.0.0](#100--2026-06-07) | 2026-06-07 | Erste Version |

## [Unreleased]

## [1.4.0] – 2026-12-24

**Vor dem Update** ein Backup ziehen und in der `.env` nachsehen, ob bei `SECRET_KEY` und
`ADMIN_PASSWORD` eigene Werte stehen. Mit den Beispielwerten startet die App nicht mehr.
Wer in der `docker-compose.yml` den Port auf `8090:8090` geändert hat, nimmt das mit
`git checkout -- docker-compose.yml` zurück, sonst bricht `git pull` ab. An die Stelle tritt
`ORAKEL_BIND=8090` in der `.env`. Nach dem Update melden sich alle einmal neu an.

### Sicherheit
- **Gelöschte Konten wirkten nach:** Wurde das zuletzt angelegte Konto gelöscht, vergab SQLite
  dessen Nummer neu. Das nächste Konto erbte die Tipps, Joker und Punkte, und die alte Sitzung
  galt auch für das neue Konto. Beim Löschen geht jetzt alles mit. Reste aus früheren Versionen räumt
  der erste Start auf. Darunter können Sabotagen gelöschter Personen sein, dann ändert sich
  die Tabelle. Was ein neues Konto schon geerbt hat, bleibt.
- Ein neues Passwort beendet alle anderen Sitzungen der Person.
- Neue Konten brauchen ein Passwort mit mindestens 6 Zeichen. Beim Ändern galt das schon.
- Wer aus dem einzigen aktiven Turnier entfernt wurde, konnte dort weiter tippen und Joker
  gegen andere einsetzen.
- Kein Start mehr mit den Beispielwerten für `SECRET_KEY` und `ADMIN_PASSWORD` aus
  `.env.example`. Sie stehen im öffentlichen Repo, und mit dem Schlüssel lässt sich eine
  Admin-Sitzung fälschen. Hat ein Admin noch das Beispielpasswort, gilt beim nächsten Start
  das neue aus der `.env`. Ein in der App geändertes Passwort bleibt.

### Hinzugefügt
- **Solo-Modus:** Unter Admin → „Solo & Computer-Gegner“ kann die Spielleitung selbst
  mitspielen (eigene Mitgliedschaft im Turnier, kein zweites Konto nötig) und
  Computer-Gegner dazuschalten: Form-Orakel (Form der letzten Spiele, wie der
  Tipp-Vorschlag), Heimvorteil (immer 2:1), Remis-König (immer 1:1) und Zufall (typische
  Ergebnisse nach Häufigkeit, pro Spiel reproduzierbar). Bots tippen 2 Stunden vor
  Anpfiff, nie danach, spielen keine Joker/Risiko-Tipps, können sich nicht einloggen und
  zählen nicht zur „Tipp der Gruppe“. Ihre Tipps stehen nach Anpfiff im Info-Panel.
- **Spielplan & Ergebnisse automatisch** von OpenLigaDB (frei, ohne API-Schlüssel):
  Bundesliga, 2. und 3. Liga, DFB-Pokal, Champions League als Vorauswahl, jedes andere
  OpenLigaDB-Kürzel frei eintragbar. Holt den Spielplan, trägt Ergebnisse nach (nach
  Verlängerung, ohne Elfmeterschießen) und übernimmt Verschiebungen, Korrekturen und die
  Teams von K.-o.-Spielen, sobald sie feststehen. Von Hand eingetragene Ergebnisse bleiben,
  Abweichungen stehen im Status. Von Hand geänderte Anstoßzeiten und Teams gelten, bis
  OpenLigaDB etwas Neues meldet. Vorhandene Spiele werden über Teams + Datum verknüpft statt
  doppelt angelegt, gelöschte kommen nicht wieder. Je Turnier gilt ein Wettbewerb in einer
  Saison: Passt ein Spielplan nicht dazu, wird nichts übernommen.
- Hintergrund-Job (Thread im gunicorn-Worker, alle 5 Minuten) für Bot-Tipps und
  Ergebnis-Abgleich; `ORAKEL_JOBS=0` schaltet ihn ab.
- Tippen-Seite zeigt standardmäßig nur den zuletzt gespielten und die nächsten drei
  Spieltage (bei einer ganzen Bundesliga-Saison 36 statt 306 Spiele), alle per Link.
- `ORAKEL_BIND` in der `.env` legt fest, wo der Container lauscht (Standard
  `127.0.0.1:8090`; z. B. `8096` zum Ausprobieren im Heimnetz).
- „Gespielte Joker“ zeigt der Spielleitung, wann ein Joker eingesetzt wurde.
- 104 neue Tests (183 insgesamt): Bots, Solo, OpenLigaDB-Abgleich ohne Netzwerk,
  Joker-Regeln, Sitzungen, gelöschte Konten, Zeitzone, Navigation.

### Behoben
- **Tipp-Sperre 1–2 Stunden zu spät:** Anstoßzeiten sind Schweizer Zeit, der Container
  lief aber in UTC – Tipps blieben nach dem Anpfiff noch offen. Die App rechnet jetzt
  immer in `APP_TIMEZONE` (Standard Europe/Zurich), unabhängig von der Systemzeit.
  Neue Abhängigkeit `tzdata`.
- **All-In-Joker legte die Tabelle lahm:** Stand am selben Spieltag schon ein anderes
  Ergebnis fest, das des All-In-Spiels aber noch nicht, zeigte die Startseite allen nur
  „Internal Server Error“.
- **Risiko-Tipp nach dem Anpfiff loswerden:** Wer nach einem falschen Risiko-Tipp einen
  neuen für denselben Spieltag abgab, bekam die 4 Minuspunkte zurück. Ab Anpfiff bleibt er
  jetzt stehen.
- **Spieltag-Joker rückwirkend einsetzbar:** Verdreifacher, Glücksjoker, Schutzschild,
  Sabotage und All-In ließen sich für schon gespielte Spieltage zünden (z. B. ×3 auf den
  eigenen besten Spieltag). Jetzt nur noch für Spieltage, an denen noch kein Spiel
  angepfiffen ist; Verdoppler nur vor Anpfiff (auch serverseitig geprüft, nicht nur in
  der Auswahlliste).
- Comeback-Joker: Die Regel „nur untere Tabellenhälfte“ stand in der Beschreibung, wurde
  aber nicht geprüft. Jetzt durchgesetzt.
- Glücksjoker: Wer an dem Spieltag gar nicht getippt hatte, bekam die 3 Punkte nicht. Die Tabelle
  kann sich dadurch ändern.
- Sabotage nur noch gegen Mitspielende desselben Turniers.
- Mehrere gleichzeitige Klicks setzten einen Joker öfter ein als erlaubt.
- Gleich viele Punkte ergeben denselben Rang. Vorher stand vorne, wer zuerst angelegt wurde.
- „Nur Tippspiel“ blendete Joker, Missionen und Challenges aus, zählte sie aber weiter. In
  diesem Modus kann sich die Tabelle durch das Update ändern. Punkte-Anpassungen zählen dort
  weiter und haben jetzt eine eigene Spalte.
- **Neustart trug alle ins erste Turnier ein:** Wer dort abgemeldet war oder nur in einem
  anderen Turnier spielt, stand nach jedem Start der App wieder in der Tabelle. Wer dort noch zu
  Unrecht steht, lässt sich unter Admin → Spieler entfernen.
- Der Haken „Spielt mit?“ beim Anlegen einer Person hatte keine Wirkung.
- Ausgeschaltete Challenges standen weiter auf der Seite.
- „Passwort ändern“ gab es nur auf Deutsch.
- Auf dem Handy lag das Total der Tabelle außerhalb des Bildschirms, auf der Hilfeseite fehlten
  die Punkte. Die Hilfe sagte außerdem, jeder Joker gehe nur einmal, den Verdoppler gibt es zweimal.
- Ein Doppelklick auf „Anlegen“ endete mit „Internal Server Error“.
- **Einführung beim ersten Login** öffnet sich wieder, und die mobile Leiste markiert den
  aktiven Tab. Die Vorlage verglich mit veralteten Routennamen, beides tat deshalb nichts.
- **Tests leerten die Datenbank in `DATA_DIR`:** Die Umstellung auf eine In-Memory-Datenbank
  kam zu spät und blieb wirkungslos. Wer `pytest` neben echten Daten startete, verlor sie.
  Die Tests nutzen jetzt immer einen Wegwerf-Ordner.
- Spieltage in der Joker-Auswahl numerisch sortiert (1, 2, …, 10 statt 1, 10, 2).
- JSON-Import: Wer denselben Spielplan zweimal einfügte, hatte jedes Spiel doppelt.
  Vorhandene Spiele werden jetzt übersprungen.

### Geändert
- README auf Deutsch und Englisch neu geschrieben, mit aktuellen Screenshots. Ergänzt ist
  der fehlende Schritt `docker network create proxy`, ohne den der erste Start abbrach.
- Betriebsanleitung: Port-Angaben und Cron-Zeile für das Backup korrigiert.
- Admin-Seiten führen ohne Anmeldung zum Login statt zu „Forbidden“.
- `import_helper.py` richtet sich nach `APP_TIMEZONE`, wenn die Variable gesetzt ist.
- `PORT` steht nicht mehr in `.env.example`. Im Container gilt immer 8090, den Port nach
  außen ändert `ORAKEL_BIND`.
- Dependabot meldet einmal im Monat neue Versionen von Python-Paketen, GitHub Actions und
  dem Docker-Basis-Image.
- CI: `actions/checkout` v4 → v7 und `actions/setup-python` v5 → v7. Beide laufen auf
  Node.js 24; GitHub hatte vor dem auslaufenden Node.js 20 gewarnt. Die Tests laufen
  zusätzlich mit Python 3.13 und 3.14, der Workflow hat nur noch Leserechte.

## [1.3.3] – 2026-11-05

### Sicherheit
- Der Container läuft nicht mehr als root, sondern als eigener Benutzer `orakel`
  (UID 10001). Ein kleines Startskript übergibt `data/` an diesen Benutzer und gibt dann
  die root-Rechte ab. Bestehende Installationen, deren `data/` noch root gehört, laufen
  daher ohne Handgriff weiter. Der Programmcode im Container ist für die App nicht
  beschreibbar.
- gunicorn startet ohne Control Socket (`--no-control-socket`). Die Fernsteuerung
  `gunicornc` (seit gunicorn 25.1) wird nicht gebraucht; als Nicht-root-Benutzer hätte
  sie bei jedem Start einen Fehler ins Log geschrieben.

### Hinzugefügt
- CI: eigener Docker-Job. Baut das Image, startet es mit einem `data/`-Ordner, der root
  gehört (wie bei alten Installationen), und prüft: Login-Seite antwortet, gunicorn läuft
  als `orakel`, die Daten gehören `orakel`, kein Fehler im Log.
- `.gitattributes`: Shell-Skripte und Dockerfile bleiben auch bei Checkout auf Windows
  bei LF-Zeilenenden.

### Geändert
- Flask-WTF 1.2.1 → 1.3.0.
- `datetime.utcnow()` (seit Python 3.12 veraltet) durch eine gleichwertige Hilfsfunktion
  ersetzt. Gespeicherte Zeiten bleiben unverändert (UTC ohne Zeitzone), die
  124 Deprecation-Warnungen in den Tests sind weg.
- `.dockerignore` schließt Tests, Screenshots und CI-Dateien aus dem Image aus.
- Doku: Screenshots in der README eingeblendet, Testanzahl korrigiert (79), `BETRIEB.md`
  ohne „2026"/„WM", Update per `git pull` statt Zip, Hinweis auf die vorhandene
  „Passwort ändern"-Seite statt „kommt später".

## [1.3.2] – 2026-09-26

### Sicherheit
- gunicorn 22.0.0 → 26.2.0. 22.0.0 ist anfällig für Request Smuggling (CVE-2024-6827,
  behoben ab 23.0.0); 26.x härtet die HTTP-Verarbeitung weiter (Request-Target nach
  RFC 9112, Steuerzeichen in Headern, verbotene Trailer). Die strengeren Regeln lehnen nur
  fehlerhafte oder mehrdeutige Anfragen ab. Entfernt wurde seit 22 der Eventlet-Worker;
  ORAKEL FC nutzt gthread (`-w 1 --threads 4`) und ist davon nicht betroffen.

### Hinzugefügt
- CI: Start-Test mit echtem gunicorn wie im Container. Die App muss starten und die
  Login-Seite ausliefern (vorher prüften die Tests nur die Flask-App direkt).

## [1.3.1] – 2026-09-02

### Hinzugefügt
- `SECURITY.md`, `CONTRIBUTING.md` und CI-Workflow: Syntax-Check und alle Tests auf
  Python 3.11 und 3.12 bei jedem Push.

### Geändert
- Dokumentation mit echten Umlauten statt ae/oe/ue.

## [1.3.0] – 2026-08-16

### Hinzugefügt
- Tipp-Vorschlag im Info-Panel: Ergebnis mit Tendenz aus der Form (Sieg 3, Remis 1,
  Niederlage 0 Punkte, letzte 5 Spiele dieses Turniers), bei knappem Formvergleich
  entscheidet der direkte Vergleich. Nur aus App-eigenen Daten, deutlich als grobe
  Einschätzung ohne Gewähr gekennzeichnet. 4 neue Tests.

### Geändert
- Name „ORAKEL FC 2026" → „ORAKEL FC" (App-Name, Standard-Turnier, Manifest,
  `.env.example`), weil die App nicht mehr nur für die WM gedacht ist. Das GitHub-Repo heißt
  jetzt `orakel-fc` statt `orakel-fc-2026`.

## [1.2.0] – 2026-08-15

### Hinzugefügt
- Mehrere Turniere und Ligen parallel (Competition-Modell): eigene Spiele, Kataloge,
  Tabelle und Mitgliedschaften je Turnier. Bei genau einem aktiven Turnier bleibt die
  Oberfläche wie bisher (kein Umschalter), ab zwei aktiven Turnieren erscheint ein Wechsel
  in der Navigation. Neue Admin-Seite „Turniere". Bestehende Installationen werden beim
  ersten Start automatisch in ein Standard-Turnier übernommen. 5 neue Tests.
- `import_helper.py` (ersetzt `wm2026_import.py`): Spielplan-Import von openfootball mit
  Vorlagen für WM 2026, EM 2024/2028, Champions League, Europa League und Conference League
  (`--list` zeigt alle). Erkennt die Turnier- und Spieltag-Struktur automatisch (auch im
  football.txt-Format), rechnet Anstoßzeiten korrekt in Schweizer Zeit um und warnt vor
  noch offenen Teams und Terminen. 11 neue Tests ohne Netzwerkzugriff.
- Info-Panel pro Spiel auf der Tippen-Seite: bisherige Form beider Teams in diesem
  Turnier, direkter Vergleich und Tipp-Verteilung der Gruppe. Nur aus App-eigenen Daten.
  Die Gruppen-Verteilung wird erst sichtbar, nachdem man selbst getippt hat oder nach
  Anpfiff, damit niemand beeinflusst wird. 6 neue Tests.

### Behoben
- Das letzte aktive Turnier ließ sich archivieren. Danach wäre jede Admin-Seite, auch die
  Turnierverwaltung selbst, mit 403 gesperrt gewesen. Jetzt verhindert, mit Regressionstest.
- Mehrere Seiten zeigten fest „Spieltag" statt der Bezeichnung des Turniers (z. B. „Runde"
  bei Pokalen).

### Entfernt
- Baseldütsch-Übersetzung der README.

## [1.1.1] – 2026-08-14

### Sicherheit
- Flask auf 3.1.3 (CVE-2026-27205).

## [1.1.0] – 2026-06-22

### Hinzugefügt
- 52 Tests mit pytest.
- `BETRIEB.md` (Betriebsanleitung).

### Geändert
- `app.py` in 11 Module aufgeteilt.
- README überarbeitet (Deutsch, Englisch, Baseldütsch).

### Sicherheit
- `SECRET_KEY` ist Pflicht, Schutz vor Open Redirects.

## [1.0.0] – 2026-06-07

### Hinzugefügt
- Tippspiel mit Live-Tabelle, Jokern, Missionen und Challenges.
- CSRF-Schutz, Bremse gegen Passwort-Raten, Sicherheits-Header.
- Docker-Setup, Admin-Bereich, Import des WM-2026-Spielplans.
- Handy-Optimierung, PWA, zweisprachige Dokumentation.

[Unreleased]: https://github.com/kaldox/orakel-fc/compare/v1.4.0...HEAD
[1.4.0]: https://github.com/kaldox/orakel-fc/compare/v1.3.3...v1.4.0
[1.3.3]: https://github.com/kaldox/orakel-fc/compare/v1.3.2...v1.3.3
[1.3.2]: https://github.com/kaldox/orakel-fc/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/kaldox/orakel-fc/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/kaldox/orakel-fc/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/kaldox/orakel-fc/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/kaldox/orakel-fc/releases/tag/v1.1.1
[1.0.0]: https://github.com/kaldox/orakel-fc/releases/tag/v1.0.0
