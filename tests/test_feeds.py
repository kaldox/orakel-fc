# -*- coding: utf-8 -*-
"""
Tests fuer den automatischen Spielplan/Ergebnis-Abgleich (feeds.py).
Ohne Netzwerk: OpenLigaDB-Antworten sind hier nachgebaut (Struktur wie die
echte API, Stand 2026-11).
"""
import io
import re
import threading
from datetime import datetime, timedelta

import pytest

import feeds
from extensions import db
from models import Competition, Match, now_local, utcnow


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


def _sync(competition, *matches):
    """Abgleich mit diesen Spielen. Liefert die Zaehler, die nicht null sind, bzw. None."""
    stats = feeds.sync_competition(competition, fetcher=lambda league, season: list(matches))
    return stats and {k: n for k, n in stats.items() if n}


def _match(mid):
    return Match.query.filter_by(ext_id="oldb:%d" % mid).one()


def test_erster_abgleich_legt_spielplan_an_und_traegt_ergebnisse_ein(app, competition):
    _feed(competition)
    data = [oldb_match(10, "Bayern", "Dortmund", "2026-11-01T14:30:00Z", finished=True,
                       results=[HT + (1, 0), FT + (3, 1)]),
            oldb_match(11, "Köln", "Mainz", "2026-11-08T14:30:00Z")]
    assert _sync(competition, *data) == {"added": 2, "results": 1}
    done = _match(10)
    assert (done.home_goals, done.away_goals, done.finished) == (3, 1, True)
    assert competition.feed_status == "2 Spiele neu, 1 Ergebnisse eingetragen"
    # Zweiter Lauf mit denselben Daten: nichts doppelt
    assert _sync(competition, *data) == {}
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


def test_korrektur_und_annullierung_der_quelle_kommen_an(app, competition):
    _feed(competition)

    def played(*score):
        return oldb_match(50, "A", "B", "2026-11-01T14:30:00Z", finished=True, results=[FT + score])
    _sync(competition, played(3, 3))
    assert _sync(competition, played(4, 5)) == {"corrected": 1}
    assert (_match(50).home_goals, _match(50).away_goals) == (4, 5)
    assert _sync(competition, oldb_match(50, "A", "B", "2026-11-01T14:30:00Z")) == {"corrected": 1}
    assert _match(50).has_result is False and _match(50).home_goals is None
    assert _sync(competition, played(0, 2)) == {"results": 1}
    # Beendet, aber (noch) ohne lesbares Ergebnis: das vorhandene bleibt.
    assert _sync(competition, oldb_match(50, "A", "B", "2026-11-01T14:30:00Z", finished=True)) == {}
    assert (_match(50).home_goals, _match(50).away_goals) == (0, 2)


def test_von_hand_geaendertes_oder_geleertes_ergebnis_bleibt(app, admin_login, competition):
    _feed(competition)
    data = [oldb_match(mid, "A%d" % mid, "B", "2026-11-01T14:30:00Z", finished=True, results=[FT + (2, 1)])
            for mid in (51, 52)]
    _sync(competition, *data)
    admin_login.post("/admin/result/%d" % _match(51).id, data={"home_goals": "0", "away_goals": "2"})
    admin_login.post("/admin/result/%d" % _match(52).id, data={"home_goals": "", "away_goals": ""})
    assert _sync(competition, *data) == {"conflicts": 2}
    assert (_match(51).home_goals, _match(51).away_goals) == (0, 2)
    assert _match(52).has_result is False


@pytest.mark.parametrize("dazwischen", [[], [()]], ids=["direkt korrigiert", "erst zurueckgenommen"])
def test_geleertes_ergebnis_kommt_wieder_wenn_die_quelle_korrigiert(app, admin_login, competition, dazwischen):
    _feed(competition)

    def match(score):
        return oldb_match(57, "A", "B", "2026-11-01T14:30:00Z", finished=bool(score),
                          results=[FT + score] if score else [])
    _sync(competition, match((1, 0)))
    admin_login.post("/admin/result/%d" % _match(57).id, data={"home_goals": "", "away_goals": ""})
    for score in dazwischen:
        assert _sync(competition, match(score)) == {}
    assert _sync(competition, match((2, 1))) == {"results": 1}
    assert (_match(57).home_goals, _match(57).away_goals) == (2, 1)


def test_haken_setzen_aendert_ein_inzwischen_geholtes_ergebnis_nicht(app, admin_login, competition):
    """Admin-Seite vor dem Abpfiff geladen, danach dort nur „Überr.“ angehakt."""
    _feed(competition)
    _sync(competition, oldb_match(58, "A", "B", "2026-11-01T14:30:00Z"))
    mid = _match(58).id
    page = admin_login.get("/admin/matches").get_data(as_text=True)
    form = dict(re.findall(r'<input[^>]* name="(home_goals|away_goals|loaded)"[^>]* value="([^"]*)"',
                           page.split("/admin/result/%d" % mid)[1].split("</form>")[0]))
    _sync(competition, oldb_match(58, "A", "B", "2026-11-01T14:30:00Z", finished=True, results=[FT + (2, 1)]))
    admin_login.post("/admin/result/%d" % mid, data=dict(form, surprise="on"))
    m = _match(58)
    assert (m.home_goals, m.away_goals, m.finished, m.surprise) == (2, 1, True, True)
    # Was wirklich eingetippt wurde, gilt.
    admin_login.post("/admin/result/%d" % mid, data=dict(form, home_goals="3", away_goals="1"))
    assert (_match(58).home_goals, _match(58).away_goals, _match(58).surprise) == (3, 1, False)


def test_von_hand_geaendertes_spiel_bleibt_bis_die_quelle_etwas_neues_meldet(app, competition):
    _feed(competition)
    _sync(competition, oldb_match(53, "A", "B", "2027-02-27T14:30:00Z"))
    _match(53).kickoff = datetime(2027, 2, 26, 20, 30)
    _match(53).home = "Anna United"
    db.session.commit()
    assert _sync(competition, oldb_match(53, "A", "B", "2027-02-27T14:30:00Z")) == {}
    assert _match(53).kickoff == datetime(2027, 2, 26, 20, 30) and _match(53).home == "Anna United"
    assert _sync(competition, oldb_match(53, "A", "B", "2027-03-02T19:30:00Z")) == {"moved": 1}
    assert _match(53).kickoff == datetime(2027, 3, 2, 20, 30)


def test_platzhalter_werden_durch_die_echten_teams_ersetzt(app, competition):
    _feed(competition)
    _sync(competition, oldb_match(54, "Sieger HF 1", "Sieger HF 2", "2027-05-22T18:00:00Z"))
    assert _sync(competition, oldb_match(54, "Köln", "Mainz", "2027-05-22T18:00:00Z")) == {"renamed": 1}
    assert (_match(54).home, _match(54).away) == ("Köln", "Mainz")


def test_geloeschtes_spiel_kommt_nicht_wieder(app, admin_login, competition):
    _feed(competition)
    data = [oldb_match(55, "A", "B", "2026-11-08T14:30:00Z"), oldb_match(56, "C", "D", "2026-11-08T14:30:00Z")]
    _sync(competition, *data)
    admin_login.post("/admin/matches", data={"action": "delete", "id": _match(55).id})
    assert _sync(competition, *data) == {}
    assert [m.home for m in Match.query.all()] == ["C"]
    # Von Hand neu angelegt, bekommt es seine Ergebnisse wieder von der Quelle.
    admin_login.post("/admin/matches", data={"home": "A", "away": "B", "kickoff": "2026-11-08T15:30"})
    assert _sync(competition, *data) == {} and _match(55).home == "A"
    # Automatik aus und neu einschalten holt geloeschte Spiele zurueck.
    admin_login.post("/admin/matches", data={"action": "delete", "id": _match(55).id})
    admin_login.post("/admin/feed", data={"action": "off"})
    _feed(competition)
    assert _sync(competition, *data) == {"added": 1}


def test_ohne_automatik_geloeschte_spiele_kommen_beim_einschalten_wieder(app, admin_login, competition):
    _feed(competition)
    data = [oldb_match(59, "A", "B", "2026-11-08T14:30:00Z")]
    _sync(competition, *data)
    admin_login.post("/admin/feed", data={"action": "off"})
    admin_login.post("/admin/matches", data={"action": "delete", "id": _match(59).id})
    _feed(competition)
    assert _sync(competition, *data) == {"added": 1}


def test_kuerzel_mit_umlaut(monkeypatch):
    urls = []
    monkeypatch.setattr(feeds.urllib.request, "urlopen",
                        lambda req, timeout: urls.append(req.full_url) or io.BytesIO(b"[]"))
    assert feeds.fetch("öbl", "2026") == []
    assert urls == ["https://api.openligadb.de/getmatchdata/%C3%B6bl/2026"]


def test_unlesbare_eintraege_werden_uebersprungen(app, competition):
    _feed(competition)
    ohne_datum = dict(oldb_match(57, "A", "B", "2026-11-08T14:30:00Z"), matchDateTime=None, matchDateTimeUTC=None)
    jahr_9999 = oldb_match(70, "A", "B", "9999-12-31T23:59:00Z")
    ohne_tore = oldb_match(58, "C", "D", "2026-11-01T14:30:00Z", finished=True, results=[("Unknown", "Endergebnis", None, None)])
    mit_versatz = dict(oldb_match(59, "E", "F", ""), matchDateTime="2026-11-08T15:30:00+01:00")
    assert _sync(competition, None, ohne_datum, jahr_9999, ohne_tore, mit_versatz) == {"added": 2}
    assert _match(58).has_result is False
    assert _match(59).kickoff == datetime(2026, 11, 8, 15, 30)


def test_andere_saison_wird_nicht_dazugemischt(app, competition):
    """Neue Saison im selben Turnier: Beide Spielplaene haetten Spieltage 1 bis 34."""
    _feed(competition)
    _sync(competition, oldb_match(60, "A", "B", "2026-11-08T14:30:00Z"))
    assert _sync(competition, oldb_match(61, "A", "B", "2027-08-21T18:30:00Z")) is None
    assert Match.query.count() == 1
    assert "anderen Liga oder Saison" in competition.feed_status
    assert competition.feed_league is None and competition.feed_auto is False


def test_spielplan_mit_anderen_teamnamen_wird_nicht_verdoppelt(app, admin_login, competition):
    """Von Hand oder aus openfootball importiert, dort heissen Vereine anders."""
    _feed(competition)
    for home, away in (("Real Madrid CF", "Arsenal FC"), ("Ajax", "Benfica")):
        db.session.add(Match(competition_id=competition.id, home=home, away=away, kickoff=datetime(2026, 11, 4, 21, 0)))
    db.session.commit()
    data = [oldb_match(62, "Real Madrid", "Arsenal", "2026-11-04T20:00:00Z"),
            oldb_match(63, "Ajax", "Benfica", "2026-11-04T20:00:00Z")]
    assert _sync(competition, *data) is None
    assert Match.query.count() == 2 and Match.query.filter(Match.ext_id.isnot(None)).count() == 0
    assert competition.feed_status.startswith("Fehler: Nichts übernommen, Automatik aus. 1 vorhandene Spiele")
    assert "Real Madrid CF – Arsenal FC, dort Real Madrid – Arsenal" in competition.feed_status
    assert "Real Madrid CF – Arsenal FC" in admin_login.get("/admin/matches").get_data(as_text=True).split("<table>")[0]
    # Namen angeglichen: Jetzt passt der Spielplan.
    Match.query.filter_by(home="Real Madrid CF").one().home = "Real Madrid"
    Match.query.filter_by(home="Real Madrid").one().away = "Arsenal"
    _feed(competition)
    assert _sync(competition, *data) == {}
    assert Match.query.filter(Match.ext_id.isnot(None)).count() == 2


def test_neue_kennung_in_der_quelle_verdoppelt_nichts(app, competition):
    _feed(competition)
    _sync(competition, oldb_match(64, "A", "B", "2026-11-01T14:30:00Z", finished=True, results=[FT + (1, 0)]),
          oldb_match(65, "C", "D", "2026-11-01T14:30:00Z"))
    assert _sync(competition, oldb_match(66, "A", "B", "2026-11-01T14:30:00Z", finished=True, results=[FT + (1, 1)]),
                 oldb_match(65, "C", "D", "2026-11-01T14:30:00Z")) == {"corrected": 1}
    assert Match.query.count() == 2 and _match(66).away_goals == 1


def test_zwei_abgleiche_gleichzeitig_legen_nichts_doppelt_an(app, competition):
    """Hintergrund-Job und "Jetzt abgleichen" im selben Moment."""
    _feed(competition)
    cid, both_fetched = competition.id, threading.Barrier(2)
    data = [oldb_match(100 + i, "H%d" % i, "G%d" % i, "2026-11-08T14:30:00Z") for i in range(60)]

    def fetcher(league, season):
        both_fetched.wait(10)
        return data

    def run():
        with app.app_context():
            feeds.sync_competition(db.session.get(Competition, cid), fetcher=fetcher)
    threads = [threading.Thread(target=run) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert Match.query.count() == 60


def test_waehrend_des_abrufs_ausgeschaltet(app, competition):
    """Die Antwort gehoert dann zu einer Einstellung, die nicht mehr gilt."""
    _feed(competition)
    cid = competition.id

    def fetcher(league, season):
        def switch_off():
            with app.app_context():
                c = db.session.get(Competition, cid)
                c.feed_league, c.feed_auto, c.feed_status = None, False, None
                db.session.commit()
        th = threading.Thread(target=switch_off)
        th.start()
        th.join()
        return [oldb_match(67, "A", "B", "2026-11-08T14:30:00Z")]
    assert feeds.sync_competition(competition, fetcher=fetcher) is None
    assert Match.query.count() == 0 and competition.feed_status is None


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
