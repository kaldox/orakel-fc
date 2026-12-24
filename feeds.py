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
- Anstosszeit und Teams uebernehmen, wenn die Quelle sie aendert. Was hier von
  Hand geaendert wurde, bleibt also, bis die Quelle etwas Neues meldet,
- Ergebnisse eintragen, korrigieren und zuruecknehmen. Von Hand eingetragene
  oder geleerte Ergebnisse werden NIE ueberschrieben - weicht die Quelle ab,
  steht das im Status.
Passt der Spielplan nicht ins Turnier (andere Saison, andere Teamnamen), wird
nichts uebernommen und die Automatik ausgeschaltet, siehe _mismatch().

Gewertet wird das Ergebnis nach Verlaengerung, ohne Elfmeterschiessen (wie in
den meisten Tippspielen ueblich).
"""
import json
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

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

# Hintergrund-Job und "Jetzt abgleichen" koennen gleichzeitig laufen. Ohne Sperre
# legen beide denselben Spielplan an.
_apply_lock = threading.Lock()


class FeedError(Exception):
    """Quelle nicht erreichbar oder Antwort unbrauchbar."""


def current_season(today=None):
    """Startjahr der laufenden Saison: ab Juli die neue, davor die alte."""
    today = today or now_local()
    return str(today.year if today.month >= 7 else today.year - 1)


def fetch(league, season, timeout=20):
    url = OPENLIGADB_URL.format(league=urllib.parse.quote(league), season=season)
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
    usable = [r for r in results or []
              if r.get("pointsTeam1") is not None and r.get("pointsTeam2") is not None]
    by_kind = {r.get("resultTypeKind"): r for r in usable}
    for kind in ("AfterExtraTime", "After90Minutes"):
        r = by_kind.get(kind)
        if r:
            return int(r["pointsTeam1"]), int(r["pointsTeam2"])
    # Aeltere Datensaetze ohne resultTypeKind: nach Namen
    for r in usable:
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
    local = datetime.fromisoformat(raw["matchDateTime"])
    return to_local(local) if local.tzinfo else local


def _row(m):
    home, away = m["team1"]["teamName"].strip(), m["team2"]["teamName"].strip()
    if not home or not away:
        return None
    group = m.get("group") or {}
    finished = bool(m.get("matchIsFinished"))
    return {
        "ext_id": "oldb:%d" % m["matchID"],
        "home": home[:60], "away": away[:60],
        "kickoff": _kickoff(m),
        "matchday": str(group.get("groupOrderID") or "1"),
        "stage": (group.get("groupName") or "")[:40],
        "knockout": _is_knockout(group.get("groupName")),
        "finished": finished,
        "score": final_score(m.get("matchResults")) if finished else None,
    }


def normalize(raw_matches):
    """OpenLigaDB-Spiele -> einheitliche dicts. Unvollstaendige Eintraege (ohne
    Teams, ohne Datum) werden uebersprungen, der Rest zaehlt trotzdem."""
    rows = []
    for m in raw_matches:
        try:
            r = _row(m)
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            continue
        if r:
            rows.append(r)
    rows.sort(key=lambda r: r["kickoff"])
    return rows


def _link(rows, matches):
    """Kennung der Quelle -> vorhandenes Spiel. Ohne passende Kennung (von Hand
    angelegt, importiert oder in der Quelle neu erfasst) zaehlen Teams und Datum."""
    by_id = {m.ext_id: m for m in matches if m.ext_id}
    found = {r["ext_id"]: by_id[r["ext_id"]] for r in rows if r["ext_id"] in by_id}
    taken = {m.id for m in found.values()}
    by_teams = {}
    for m in matches:
        if m.id not in taken:
            by_teams.setdefault((m.home, m.away), []).append(m)
    for r in rows:
        if r["ext_id"] in found:
            continue
        for m in by_teams.get((r["home"], r["away"]), []):
            if m.id not in taken and abs(m.kickoff - r["kickoff"]) <= timedelta(days=3):
                found[r["ext_id"]] = m
                taken.add(m.id)
                break
    return found


def _mismatch(rows, matches, found):
    """Grund, warum dieser Spielplan nicht in das Turnier gehoert, oder None."""
    known = {m.id for m in found.values()}
    linked = [m for m in matches if m.ext_id]
    if linked:
        if any(m.id in known for m in linked):
            return None
        return ("Dieses Turnier enthält schon Spiele einer anderen Liga oder Saison. "
                "Leg für diesen Spielplan ein neues Turnier an.")
    # Erster Abgleich: Was am selben Tag unter anderen Namen dasteht, waere sonst doppelt.
    pairs = [(len(_words(m.home, m.away) & _words(r["home"], r["away"])), m, r)
             for m in matches if m.id not in known
             for r in rows if r["ext_id"] not in found and r["kickoff"].date() == m.kickoff.date()]
    if not pairs:
        return None
    common, m, r = max(pairs, key=lambda p: p[0])
    example = "%s – %s" % (m.home, m.away)
    if common:
        example += ", dort %s – %s" % (r["home"], r["away"])
    return ("%d vorhandene Spiele haben andere Teamnamen als bei OpenLigaDB (z. B. %s) und wären sonst doppelt. "
            "Gleich die Namen an oder leg ein neues Turnier an." % (len({m.id for _, m, _ in pairs}), example))


def _words(*names):
    """Woerter ab vier Buchstaben, also ohne FC, SC, 1. und Aehnliches."""
    return {w for name in names for w in name.split() if len(w) > 3}


def _apply_row(m, r, stats):
    """Uebernimmt, was sich in der Quelle seit dem letzten Abgleich geaendert hat."""
    seen = json.loads(m.feed_state or "{}")
    state = {"home": r["home"], "away": r["away"], "kickoff": r["kickoff"].isoformat(), "score": seen.get("score")}
    if state["kickoff"] != seen.get("kickoff") and m.kickoff != r["kickoff"]:
        m.kickoff = r["kickoff"]
        stats["moved"] += 1
    teams = (r["home"], r["away"])
    if teams != (seen.get("home"), seen.get("away")) and teams != (m.home, m.away):
        m.home, m.away = teams
        stats["renamed"] += 1
    current = [m.home_goals, m.away_goals] if m.has_result else None
    score = list(r["score"]) if r["score"] else None
    if current:
        untouched = current == seen.get("score")
    else:  # leer, oder von Hand geloescht: das bleibt, solange die Quelle dasselbe meldet
        untouched = score != seen.get("score")
    if untouched and (score or not r["finished"]):
        state["score"] = score
        if current != score:
            m.home_goals, m.away_goals = score or (None, None)
            m.finished = score is not None
            stats["corrected" if current else "results"] += 1
    elif score and score != current:
        stats["conflicts"] += 1
    m.ext_id = r["ext_id"]
    m.feed_state = json.dumps(state, ensure_ascii=False)


def apply_rows(competition, rows, matches, found, import_new=True):
    """Gleicht normalisierte Spiele mit der DB ab. Liefert Zaehler."""
    stats = dict.fromkeys(("added", "results", "corrected", "moved", "renamed", "conflicts"), 0)
    for r in rows:
        m = found.get(r["ext_id"])
        if not m:
            if not import_new:
                continue
            m = Match(competition_id=competition.id, home=r["home"], away=r["away"],
                      kickoff=r["kickoff"], matchday=r["matchday"],
                      stage=r["stage"] or competition.stage_label, is_knockout=r["knockout"])
            db.session.add(m)
            stats["added"] += 1
        _apply_row(m, r, stats)
    return stats


STATUS_TEXTS = {
    "added": "%d Spiele neu",
    "results": "%d Ergebnisse eingetragen",
    "corrected": "%d Ergebnisse korrigiert",
    "moved": "%d Anstoßzeiten geändert",
    "renamed": "%d Spiele mit neuen Teamnamen",
    "conflicts": "%d Ergebnisse weichen von deiner Eingabe ab (nicht überschrieben)",
}


def status_text(stats):
    return ", ".join(text % stats[key] for key, text in STATUS_TEXTS.items() if stats[key]) or "Alles aktuell"


def sync_competition(competition, import_new=True, fetcher=fetch):
    """Holt die Daten und gleicht sie ab. Fehler landen im Status statt als
    Exception, damit der Hintergrund-Job weiterlaeuft."""
    if not competition.feed_league:
        return None
    league, season = competition.feed_league, competition.feed_season or current_season()
    error, stats = None, None
    try:
        rows = normalize(fetcher(league, season))
        if not rows:
            error = "OpenLigaDB kennt für '%s' in der Saison %s keine Spiele" % (league, season)
    except FeedError as e:
        error = str(e)
    with _apply_lock:
        db.session.expire_all()  # der Abruf dauert, inzwischen kann sich alles geaendert haben
        if (competition.feed_league, competition.feed_season or current_season()) != (league, season):
            return None
        if not error:
            matches = Match.query.filter_by(competition_id=competition.id).all()
            found = _link(rows, matches)
            ignored = set((competition.feed_ignored or "").split())
            rows = [r for r in rows if r["ext_id"] in found or r["ext_id"] not in ignored]
            reason = _mismatch(rows, matches, found)
            if reason:
                error = "Nichts übernommen, Automatik aus. " + reason
                competition.feed_league, competition.feed_auto = None, False
            else:
                stats = apply_rows(competition, rows, matches, found, import_new=import_new)
        competition.feed_status = "Fehler: %s" % error if error else status_text(stats)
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
    open_result = Match.query.filter(
        Match.competition_id == competition.id, Match.finished.isnot(True),
        Match.kickoff <= now - timedelta(minutes=RESULT_AFTER_MINUTES),
        Match.kickoff >= now - timedelta(days=3)).first()
    return open_result is not None
