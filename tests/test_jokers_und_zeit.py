# -*- coding: utf-8 -*-
"""
Tests fuer die Joker-Regeln (nur vor Anpfiff bzw. fuer kommende Spieltage,
Comeback nur untere Tabellenhaelfte, Sabotage nur gegen Mitspielende) und
die Zeitzone der Tipp-Sperre.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from werkzeug.security import generate_password_hash

from extensions import db
from models import JokerPlay, JokerType, Match, Membership, Player, Tip, now_local
from routes.public import open_matchdays


def mkplayer(name, competition):
    p = Player(name=name, pw_hash=generate_password_hash("pw123456"))
    db.session.add(p)
    db.session.commit()
    db.session.add(Membership(player_id=p.id, competition_id=competition.id, plays=True))
    db.session.commit()
    return p


def mkmatch(competition, md, minutes, home="A", away="B", score=None):
    m = Match(competition_id=competition.id, matchday=md, stage="T", home=home, away=away,
              kickoff=now_local() + timedelta(minutes=minutes))
    if score:
        m.home_goals, m.away_goals = score
        m.finished = True
    db.session.add(m)
    db.session.commit()
    return m


def joker(competition, effect):
    return JokerType.query.filter_by(competition_id=competition.id, auto_effect=effect).first()


def login(client, name):
    client.post("/login", data={"name": name, "password": "pw123456"})
    return client


def test_offene_spieltage_numerisch_sortiert_und_ohne_angepfiffene(app, competition):
    mkmatch(competition, "1", -600)
    mkmatch(competition, "2", -10)      # laeuft gerade
    mkmatch(competition, "2", 300)
    for md in ("10", "3", "Finale"):
        mkmatch(competition, md, 3000)
    assert open_matchdays(competition) == ["3", "10", "Finale"]


def test_spieltag_joker_nicht_fuer_begonnenen_spieltag(app, client, competition):
    mkplayer("Anna", competition)
    mkmatch(competition, "1", -600, score=(1, 0))
    mkmatch(competition, "2", 600)
    login(client, "Anna")
    lucky = joker(competition, "lucky")
    client.post("/jokers", data={"joker_type_id": lucky.id, "matchday": "1"})
    assert JokerPlay.query.count() == 0
    client.post("/jokers", data={"joker_type_id": lucky.id, "matchday": "2"})
    assert JokerPlay.query.one().matchday == "2"


def test_spiel_joker_nicht_nach_anpfiff(app, client, competition):
    mkplayer("Anna", competition)
    past = mkmatch(competition, "1", -30)
    future = mkmatch(competition, "1", 600)
    login(client, "Anna")
    double = joker(competition, "double")
    client.post("/jokers", data={"joker_type_id": double.id, "match_id": past.id})
    assert JokerPlay.query.count() == 0
    client.post("/jokers", data={"joker_type_id": double.id, "match_id": future.id})
    assert JokerPlay.query.one().match_id == future.id


def test_sabotage_nur_gegen_mitspielende(app, client, competition):
    mkplayer("Anna", competition)
    outsider = Player(name="Fremd", pw_hash="x")
    db.session.add(outsider)
    db.session.commit()
    mkmatch(competition, "1", 600)
    login(client, "Anna")
    sab = joker(competition, "sabotage")
    client.post("/jokers", data={"joker_type_id": sab.id, "matchday": "1", "target_player_id": outsider.id})
    assert JokerPlay.query.count() == 0


def test_comeback_joker_nur_untere_tabellenhaelfte(app, client, competition):
    anna, ben = mkplayer("Anna", competition), mkplayer("Ben", competition)
    played = mkmatch(competition, "1", -600, score=(2, 0))
    db.session.add_all([Tip(player_id=anna.id, match_id=played.id, home=2, away=0),
                        Tip(player_id=ben.id, match_id=played.id, home=0, away=2)])
    db.session.commit()
    mkmatch(competition, "2", 600)
    triple = joker(competition, "triple")

    login(client, "Anna")                       # Platz 1 von 2
    client.post("/jokers", data={"joker_type_id": triple.id, "matchday": "2"})
    assert JokerPlay.query.count() == 0
    client.get("/logout")
    login(client, "Ben")                        # Platz 2 von 2
    client.post("/jokers", data={"joker_type_id": triple.id, "matchday": "2"})
    assert JokerPlay.query.one().player_id == ben.id


def test_now_local_ist_schweizer_zeit_unabhaengig_von_der_systemzeit():
    expected = datetime.now(ZoneInfo("Europe/Zurich")).replace(tzinfo=None)
    assert abs((now_local() - expected).total_seconds()) < 5


def test_tipp_sperre_greift_zum_anpfiff_in_ortszeit(app, competition):
    m = mkmatch(competition, "1", 1)
    assert not m.locked
    m.kickoff = now_local() - timedelta(seconds=1)
    assert m.locked
