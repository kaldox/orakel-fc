# -*- coding: utf-8 -*-
"""
Tests fuer den automatischen Spielplan/Ergebnis-Abgleich (feeds.py).
Ohne Netzwerk: OpenLigaDB-Antworten sind hier nachgebaut (Struktur wie die
echte API, Stand 2026-11).
"""
from datetime import datetime, timedelta

import feeds
from extensions import db
from models import Match, now_local, utcnow


def oldb_match(mid, home, away, utc, group="9. Spieltag", order=9, finished=False, results=()):
    return {
        "matchID": mid, "matchDateTime": utc.replace("Z", ""), "matchDateTimeUTC": utc,
        "team1": {"teamName": home}, "team2": {"teamName": away},
        "group": {"groupName": group, "groupOrderID": order},
        "matchIsFinished": finished,
        "matchResults": [
            {"resultTypeKind": kind, "resultName": name, "pointsTeam1": a, "pointsTeam2": b}
            for kind, name, a, b in results],
    }


FT = ("After90Minutes", "Endergebnis")
HT = ("HalfTime", "Halbzeit")
ET = ("AfterExtraTime", "Verlängerung")
PEN = ("AfterPenalties", "Elfmeterschießen")


def test_gewertet_wird_nach_verlaengerung_ohne_elfmeterschiessen():
    assert feeds.final_score([{"resultTypeKind": "HalfTime", "pointsTeam1": 1, "pointsTeam2": 0},
                              {"resultTypeKind": "After90Minutes", "pointsTeam1": 2, "pointsTeam2": 2},
                              {"resultTypeKind": "AfterExtraTime", "pointsTeam1": 3, "pointsTeam2": 3},
                              {"resultTypeKind": "AfterPenalties", "pointsTeam1": 8, "pointsTeam2": 9}]) == (3, 3)
    assert feeds.final_score([{"resultTypeKind": "After90Minutes", "pointsTeam1": 0, "pointsTeam2": 1}]) == (0, 1)
    assert feeds.final_score([{"resultName": "Endergebnis", "pointsTeam1": 4, "pointsTeam2": 0}]) == (4, 0)
    assert feeds.final_score([]) is None


def test_normalize_rechnet_utc_in_ortszeit_um_und_erkennt_ko_runden():
    rows = feeds.normalize([
        oldb_match(2, "Bayern", "Dortmund", "2026-11-07T17:30:00Z"),
        oldb_match(1, "Kiel", "Köln", "2026-08-15T13:30:00Z", group="1. Runde", order=1),
        oldb_match(3, "", "Platzhalter", "2026-12-01T19:00:00Z"),
    ])
    assert [r["ext_id"] for r in rows] == ["oldb:1", "oldb:2"]  # sortiert, Platzhalter raus
    sommer, winter = rows
    assert sommer["kickoff"] == datetime(2026, 8, 15, 15, 30)   # UTC+2
    assert winter["kickoff"] == datetime(2026, 11, 7, 18, 30)   # UTC+1
    assert sommer["knockout"] is True and winter["knockout"] is False
    assert winter["matchday"] == "9" and winter["stage"] == "9. Spieltag"


def test_ko_erkennung():
    assert not feeds._is_knockout("3. Spieltag")
    assert not feeds._is_knockout("Gruppenphase 2")
    for name in ("Playoffs", "Achtelfinale Hinspiele", "Endspiel", "2. Runde"):
        assert feeds._is_knockout(name), name


def test_saison_wechselt_im_juli():
    assert feeds.current_season(datetime(2026, 11, 5)) == "2026"
    assert feeds.current_season(datetime(2027, 3, 1)) == "2026"
    assert feeds.current_season(datetime(2027, 7, 1)) == "2027"


def _feed(competition):
    competition.feed_league, competition.feed_season, competition.feed_auto = "bl1", "2026", True
    db.session.commit()


def test_erster_abgleich_legt_spielplan_an_und_traegt_ergebnisse_ein(app, competition):
    _feed(competition)
    data = [oldb_match(10, "Bayern", "Dortmund", "2026-11-01T14:30:00Z", finished=True,
                       results=[HT + (1, 0), FT + (3, 1)]),
            oldb_match(11, "Köln", "Mainz", "2026-11-08T14:30:00Z")]
    stats = feeds.sync_competition(competition, fetcher=lambda league, season: data)
    assert stats == {"added": 2, "moved": 0, "results": 1, "conflicts": 0}
    done = Match.query.filter_by(ext_id="oldb:10").one()
    assert (done.home_goals, done.away_goals, done.finished) == (3, 1, True)
    assert competition.feed_status == "2 Spiele neu, 1 Ergebnisse eingetragen"
    # Zweiter Lauf mit denselben Daten: nichts doppelt
    stats = feeds.sync_competition(competition, fetcher=lambda league, season: data)
    assert stats == {"added": 0, "moved": 0, "results": 0, "conflicts": 0}
    assert Match.query.filter_by(competition_id=competition.id).count() == 2


def test_verschiebung_wird_uebernommen_handergebnis_nie_ueberschrieben(app, competition):
    _feed(competition)
    feeds.sync_competition(competition, fetcher=lambda l, s: [
        oldb_match(20, "A", "B", "2026-11-08T14:30:00Z"),
        oldb_match(21, "C", "D", "2026-11-01T14:30:00Z")])
    by_hand = Match.query.filter_by(ext_id="oldb:21").one()
    by_hand.home_goals, by_hand.away_goals, by_hand.finished = 2, 2, True
    db.session.commit()

    stats = feeds.sync_competition(competition, fetcher=lambda l, s: [
        oldb_match(20, "A", "B", "2026-11-09T19:30:00Z"),                       # verschoben
        oldb_match(21, "C", "D", "2026-11-01T14:30:00Z", finished=True, results=[FT + (1, 0)])])
    assert stats["moved"] == 1 and stats["conflicts"] == 1 and stats["results"] == 0
    assert Match.query.filter_by(ext_id="oldb:20").one().kickoff == datetime(2026, 11, 9, 20, 30)
    assert (by_hand.home_goals, by_hand.away_goals) == (2, 2)


def test_von_hand_angelegtes_spiel_wird_verknuepft_statt_doppelt_angelegt(app, competition):
    _feed(competition)
    manual = Match(competition_id=competition.id, home="A", away="B", kickoff=datetime(2026, 11, 8, 15, 0))
    db.session.add(manual)
    db.session.commit()
    stats = feeds.sync_competition(competition, fetcher=lambda l, s: [
        oldb_match(30, "A", "B", "2026-11-08T14:30:00Z")])
    assert stats["added"] == 0
    assert manual.ext_id == "oldb:30"


def test_quelle_nicht_erreichbar_landet_im_status(app, competition):
    _feed(competition)

    def broken(league, season):
        raise feeds.FeedError("OpenLigaDB nicht erreichbar (Timeout)")
    assert feeds.sync_competition(competition, fetcher=broken) is None
    assert competition.feed_status.startswith("Fehler: OpenLigaDB nicht erreichbar")
    assert feeds.sync_competition(competition, fetcher=lambda l, s: []) is None
    assert "keine Spiele" in competition.feed_status


def test_sync_due(app, competition):
    assert not feeds.sync_due(competition)            # keine Quelle
    _feed(competition)
    assert feeds.sync_due(competition)                # noch nie abgeglichen
    competition.feed_synced_at = utcnow()
    db.session.commit()
    assert not feeds.sync_due(competition)            # gerade erst
    competition.feed_synced_at = utcnow() - timedelta(minutes=20)
    db.session.commit()
    assert not feeds.sync_due(competition)            # kein Spiel wartet auf ein Ergebnis
    db.session.add(Match(competition_id=competition.id, home="A", away="B",
                         kickoff=now_local() - timedelta(minutes=130)))
    db.session.commit()
    assert feeds.sync_due(competition)                # Spiel vorbei, Ergebnis fehlt
    competition.feed_auto = False
    db.session.commit()
    assert not feeds.sync_due(competition)


def test_admin_feed_formular(app, admin_login, competition, monkeypatch):
    calls = []

    def fake_fetch(league, season, timeout=20):
        calls.append((league, season))
        return [oldb_match(40, "A", "B", "2026-11-08T14:30:00Z")]
    monkeypatch.setattr(feeds, "fetch", fake_fetch)
    monkeypatch.setattr(feeds.sync_competition, "__defaults__", (True, fake_fetch))

    r = admin_login.post("/admin/feed", data={"action": "save", "league": "bl1", "season": "2026", "auto": "on"},
                         follow_redirects=True)
    assert r.status_code == 200
    assert calls == [("bl1", "2026")]
    assert competition.feed_league == "bl1" and competition.feed_auto is True
    assert Match.query.filter_by(ext_id="oldb:40").count() == 1

    # Ungueltige Eingaben werden abgelehnt
    admin_login.post("/admin/feed", data={"action": "save", "league": "bl1", "season": "26/27"})
    admin_login.post("/admin/feed", data={"action": "save", "league": "../etc"})
    assert len(calls) == 1

    admin_login.post("/admin/feed", data={"action": "off"})
    assert competition.feed_league is None and competition.feed_auto is False
    assert Match.query.filter_by(ext_id="oldb:40").count() == 1  # Spiele bleiben
