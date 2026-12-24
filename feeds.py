# -*- coding: utf-8 -*-
"""
Spielplan und Ergebnisse automatisch von OpenLigaDB (https://www.openligadb.de).

OpenLigaDB ist eine freie, von der Community gepflegte Fussball-Datenbank
(kein API-Schluessel, keine Anmeldung). Ergebnisse stehen dort meist kurz
nach Abpfiff - deutlich aktueller als openfootball, das nur unregelmaessig
nachgezogen wird. Damit muss die Spielleitung (gerade im Solo-Betrieb)
keine Resultate mehr von Hand eintragen.

Was ein Abgleich (sync_competition) tut:
- neue Spiele anlegen (z.B. beim ersten Mal den ganzen Spielplan),
- Verschiebungen uebernehmen (Anstosszeit), solange das Spiel nicht gewertet ist,
- Ergebnisse eintragen, die noch fehlen. Von Hand eingetragene Ergebnisse
  werden NIE ueberschrieben - weicht die Quelle ab, steht das im Status.

Gewertet wird das Ergebnis nach Verlaengerung, ohne Elfmeterschiessen (wie in
den meisten Tippspielen ueblich).
"""
import json
import urllib.request
from datetime import datetime

from extensions import db
from models import Match, now_local, to_local, utcnow

OPENLIGADB_URL = "https://api.openligadb.de/getmatchdata/{league}/{season}"
USER_AGENT = "ORAKEL-FC (self-hosted Tippspiel; https://github.com/kaldox/orakel-fc)"

# Kuratierte Auswahl: Kuerzel, die OpenLigaDB jede Saison zuverlaessig fuehrt
# (geprueft 2026-11). Andere Kuerzel lassen sich im Admin-Bereich frei
# eintragen (Liste: https://api.openligadb.de/getavailableleagues).
PRESETS = [
    ("bl1", "1. Bundesliga", "league"),
    ("bl2", "2. Bundesliga", "league"),
    ("bl3", "3. Liga", "league"),
    ("dfb", "DFB-Pokal", "cup"),
    ("ucl", "Champions League", "swiss"),
]
PRESET_FORMAT = {key: fmt for key, _label, fmt in PRESETS}

# Ein Spiel gilt als "faellig" fuer einen Ergebnis-Abgleich ab so vielen
# Minuten nach Anpfiff (90 + Pause + Nachspielzeit; Verlaengerung kommt beim
# naechsten Lauf).
RESULT_AFTER_MINUTES = 115


class FeedError(Exception):
    """Quelle nicht erreichbar oder Antwort unbrauchbar."""


def current_season(today=None):
    """Startjahr der laufenden Saison: ab Juli die neue, davor die alte."""
    today = today or now_local()
    return str(today.year if today.month >= 7 else today.year - 1)


def fetch(league, season, timeout=20):
    url = OPENLIGADB_URL.format(league=league, season=season)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:  # Netzwerk, HTTP-Fehler, kaputtes JSON
        raise FeedError("OpenLigaDB nicht erreichbar (%s)" % e) from e
    if not isinstance(data, list):
        raise FeedError("Unerwartete Antwort von OpenLigaDB")
    return data


def final_score(results):
    """Ergebnis nach Verlaengerung, sonst nach 90 Minuten; nie das
    Elfmeterschiessen. None, wenn (noch) keins vorliegt."""
    by_kind = {r.get("resultTypeKind"): r for r in results or []}
    for kind in ("AfterExtraTime", "After90Minutes"):
        r = by_kind.get(kind)
        if r and r.get("pointsTeam1") is not None and r.get("pointsTeam2") is not None:
            return int(r["pointsTeam1"]), int(r["pointsTeam2"])
    # Aeltere Datensaetze ohne resultTypeKind: nach Namen
    for r in results or []:
        if r.get("resultName") == "Endergebnis":
            return int(r["pointsTeam1"]), int(r["pointsTeam2"])
    return None


def _is_knockout(group_name):
    name = (group_name or "").lower()
    return not any(k in name for k in ("spieltag", "gruppe", "liga"))


def _kickoff(raw):
    utc = raw.get("matchDateTimeUTC")
    if utc:
        return to_local(datetime.fromisoformat(utc.replace("Z", "+00:00")))
    # Ohne UTC-Angabe: deutsche Ortszeit (= Schweizer Zeit) annehmen.
    return datetime.fromisoformat(raw["matchDateTime"])


def normalize(raw_matches):
    """OpenLigaDB-Spiele -> einheitliche dicts. Spiele ohne beide Teams
    (Platzhalter) werden uebersprungen."""
    rows = []
    for m in raw_matches:
        home = ((m.get("team1") or {}).get("teamName") or "").strip()
        away = ((m.get("team2") or {}).get("teamName") or "").strip()
        if not home or not away or not m.get("matchID"):
            continue
        group = m.get("group") or {}
        score = final_score(m.get("matchResults")) if m.get("matchIsFinished") else None
        rows.append({
            "ext_id": "oldb:%d" % m["matchID"],
            "home": home[:60], "away": away[:60],
            "kickoff": _kickoff(m),
            "matchday": str(group.get("groupOrderID") or "1"),
            "stage": (group.get("groupName") or "")[:40],
            "knockout": _is_knockout(group.get("groupName")),
            "score": score,
        })
    rows.sort(key=lambda r: r["kickoff"])
    return rows


def apply_rows(competition, rows, import_new=True):
    """Gleicht normalisierte Spiele mit der DB ab. Liefert Zaehler."""
    cid = competition.id
    linked = {m.ext_id: m for m in Match.query.filter(
        Match.competition_id == cid, Match.ext_id.isnot(None)).all()}
    stats = {"added": 0, "moved": 0, "results": 0, "conflicts": 0}
    for r in rows:
        m = linked.get(r["ext_id"])
        if not m:
            # Von Hand oder per JSON angelegtes Spiel: ueber Teams + Datum verknuepfen.
            for cand in Match.query.filter_by(competition_id=cid, home=r["home"], away=r["away"],
                                              ext_id=None).all():
                if abs((cand.kickoff - r["kickoff"]).days) <= 3:
                    m = cand
                    m.ext_id = r["ext_id"]
                    break
        if not m:
            if not import_new:
                continue
            m = Match(competition_id=cid, ext_id=r["ext_id"], home=r["home"], away=r["away"],
                      kickoff=r["kickoff"], matchday=r["matchday"],
                      stage=r["stage"] or competition.stage_label, is_knockout=r["knockout"])
            db.session.add(m)
            stats["added"] += 1
        elif not m.has_result and m.kickoff != r["kickoff"]:
            m.kickoff = r["kickoff"]
            stats["moved"] += 1
        if r["score"] is not None:
            if not m.has_result:
                m.home_goals, m.away_goals = r["score"]
                m.finished = True
                stats["results"] += 1
            elif (m.home_goals, m.away_goals) != tuple(r["score"]):
                stats["conflicts"] += 1
    return stats


def status_text(stats):
    parts = []
    if stats["added"]:
        parts.append("%d Spiele neu" % stats["added"])
    if stats["results"]:
        parts.append("%d Ergebnisse eingetragen" % stats["results"])
    if stats["moved"]:
        parts.append("%d Anstoßzeiten geändert" % stats["moved"])
    if stats["conflicts"]:
        parts.append("%d Ergebnisse weichen von deiner Eingabe ab (nicht überschrieben)" % stats["conflicts"])
    return ", ".join(parts) or "Alles aktuell"


def sync_competition(competition, import_new=True, fetcher=fetch):
    """Holt die Daten und gleicht sie ab. Fehler landen im Status statt als
    Exception, damit der Hintergrund-Job weiterlaeuft."""
    if not competition.feed_league:
        return None
    season = competition.feed_season or current_season()
    try:
        rows = normalize(fetcher(competition.feed_league, season))
    except FeedError as e:
        competition.feed_status = "Fehler: %s" % e
        competition.feed_synced_at = utcnow()
        db.session.commit()
        return None
    if not rows:
        competition.feed_status = ("Fehler: OpenLigaDB kennt für '%s' in der Saison %s keine Spiele"
                                   % (competition.feed_league, season))
        competition.feed_synced_at = utcnow()
        db.session.commit()
        return None
    stats = apply_rows(competition, rows, import_new=import_new)
    competition.feed_status = status_text(stats)
    competition.feed_synced_at = utcnow()
    db.session.commit()
    return stats


def sync_due(competition, now=None):
    """Lohnt sich ein automatischer Abgleich? Ja, wenn ein angepfiffenes
    Spiel noch kein Ergebnis hat (hoechstens alle 10 Minuten) oder der
    letzte Abgleich mehr als 6 Stunden her ist (Verschiebungen)."""
    if not (competition.feed_auto and competition.feed_league):
        return False
    last = competition.feed_synced_at
    if last is None:
        return True
    since = (utcnow() - last).total_seconds()
    if since >= 6 * 3600:
        return True
    if since < 600:
        return False
    now = now or now_local()
    from datetime import timedelta
    open_result = Match.query.filter(
        Match.competition_id == competition.id, Match.finished.isnot(True),
        Match.kickoff <= now - timedelta(minutes=RESULT_AFTER_MINUTES),
        Match.kickoff >= now - timedelta(days=3)).first()
    return open_result is not None
