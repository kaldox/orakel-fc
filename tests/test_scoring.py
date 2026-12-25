# -*- coding: utf-8 -*-
"""
Tests fuer die Wertungs-Engine (scoring.py) von ORAKEL FC.

Deckt Basis-Tippauswertung (Tendenz/Differenz/Exakt), KO- und
Ueberraschungsbonus, Risiko-Verdopplung sowie den Verdoppler-Joker ab.
Identische Szenarien wie der urspruengliche Skript-Test, jetzt als
pytest-Faelle mit Fixtures statt eigener check()-Funktion.
"""
import re
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from extensions import db
from models import (Adjustment, Challenge, JokerPlay, JokerType, Match, Membership,
                    Mission, MissionAssignment, Player, Tip)
from scoring import compute_standings


def mkplayer(name, competition):
    p = Player(name=name, pw_hash=generate_password_hash("x"), plays=True)
    db.session.add(p)
    db.session.commit()
    db.session.add(Membership(player_id=p.id, competition_id=competition.id, plays=True))
    db.session.commit()
    return p


def mkmatch(competition, md, home, away, hg, ag, ko=False, surprise=False, days_ago=1):
    m = Match(competition_id=competition.id, matchday=md, stage="Test", home=home, away=away,
              kickoff=datetime.now() - timedelta(days=days_ago),
              home_goals=hg, away_goals=ag, finished=True,
              is_knockout=ko, surprise=surprise)
    db.session.add(m)
    db.session.commit()
    return m


def tip(player, match, h, a, risk=False):
    db.session.add(Tip(player_id=player.id, match_id=match.id,
                       home=h, away=a, is_risk=risk))
    db.session.commit()


def row_for(rows, player):
    return next(r for r in rows if r["player"].id == player.id)


def test_basis_wertung_tendenz_differenz_exakt_ko_ueberraschung(app, competition):
    """Szenario A: reine Tippauswertung ohne Joker."""
    with app.app_context():
        anna = mkplayer("Anna", competition)
        ben = mkplayer("Ben", competition)

        m1 = mkmatch(competition, "1", "CH", "BR", 2, 1)                          # 2:1
        m2 = mkmatch(competition, "2", "DE", "FR", 0, 1, ko=True, surprise=True)  # 0:1, KO + Ueberraschung

        tip(anna, m1, 2, 1)   # exakt -> 8
        tip(anna, m2, 0, 1)   # exakt + KO(+2) + Ueberraschung(+3) -> 13
        tip(ben, m1, 1, 0)    # Tendenz Heimsieg, Differenz 1 == 1 -> 5
        tip(ben, m2, 1, 0)    # falsche Tendenz -> 0

        rows = compute_standings(competition)

        assert row_for(rows, anna)["tips"] == 21
        assert row_for(rows, anna)["total"] == 21
        assert row_for(rows, ben)["tips"] == 5
        assert row_for(rows, ben)["total"] == 5
        assert rows[0]["player"].name == "Anna"


def test_risiko_tipp_und_verdoppler_joker(app, competition):
    """Szenario B: Risiko-Tipp (x2 bei Treffer) + Verdoppler-Joker auf einen Spieltag."""
    with app.app_context():
        anna = mkplayer("Anna", competition)
        ben = mkplayer("Ben", competition)

        m1 = mkmatch(competition, "1", "CH", "BR", 2, 1)
        m2 = mkmatch(competition, "2", "DE", "FR", 0, 1, ko=True, surprise=True)

        tip(anna, m1, 2, 1)             # 8
        tip(anna, m2, 0, 1)             # 13 (Basis)
        tip(ben, m1, 1, 0, risk=True)   # 5 -> Risiko korrekt -> x2 = 10
        tip(ben, m2, 1, 0)              # 0

        # Anna spielt Verdoppler auf m2 -> Tagespunkte von Spieltag "2" verdoppeln sich: 13 -> 26
        dbl = JokerType.query.filter_by(auto_effect="double", competition_id=competition.id).first()
        db.session.add(JokerPlay(competition_id=competition.id, player_id=anna.id, joker_type_id=dbl.id,
                                 match_id=m2.id, matchday="2"))
        db.session.commit()

        rows = compute_standings(competition)
        ra, rb = row_for(rows, anna), row_for(rows, ben)

        assert ra["tips"] == 21           # unverdoppelte Tipp-Summe bleibt gleich
        assert ra["joker"] == 13          # 26 - 13 Joker-Bonus
        assert ra["total"] == 34          # 8 + 26
        assert rb["tips"] == 10           # Risiko x2
        assert rb["joker"] == 0
        assert rb["total"] == 10


def test_zwei_turniere_bleiben_getrennt(app, competition, second_competition):
    """Punkte/Tabellen zweier paralleler Turniere duerfen sich nicht vermischen."""
    with app.app_context():
        anna = mkplayer("Anna", competition)
        # Gleicher Name waere durch die Unique-Constraint auf Player.name verboten -
        # ein Spieler kann aber Mitglied in mehreren Turnieren sein.
        db.session.add(Membership(player_id=anna.id, competition_id=second_competition.id, plays=True))
        db.session.commit()

        m1 = mkmatch(competition, "1", "CH", "BR", 2, 1)
        m2 = mkmatch(second_competition, "1", "DE", "FR", 1, 1)

        tip(anna, m1, 2, 1)   # exakt im ersten Turnier -> 8
        tip(anna, m2, 2, 0)   # falsche Tendenz (Heimsieg statt Remis) im zweiten Turnier -> 0

        rows1 = compute_standings(competition)
        rows2 = compute_standings(second_competition)

        assert row_for(rows1, anna)["total"] == 8
        assert row_for(rows2, anna)["total"] == 0


def test_all_in_wartet_auf_das_ergebnis_seines_spiels(app, competition):
    """Freitagsspiel gewertet, All-In liegt auf dem Sonntagsspiel: Bis dahin zaehlt
    der Tag wie ohne Joker. Frueher stuerzte die Tabelle fuer alle ab."""
    anna = mkplayer("Anna", competition)
    freitag = mkmatch(competition, "1", "A", "B", 2, 1)
    sonntag = mkmatch(competition, "1", "C", "D", None, None, days_ago=-1)
    sonntag.finished = False
    tip(anna, freitag, 2, 1)
    tip(anna, sonntag, 1, 0)
    allin = JokerType.query.filter_by(auto_effect="allin", competition_id=competition.id).first()
    db.session.add(JokerPlay(competition_id=competition.id, player_id=anna.id, joker_type_id=allin.id,
                             match_id=sonntag.id, matchday="1"))
    db.session.commit()
    assert row_for(compute_standings(competition), anna)["total"] == 8

    sonntag.home_goals, sonntag.away_goals, sonntag.finished = 3, 0, True   # Tendenz richtig
    db.session.commit()
    assert row_for(compute_standings(competition), anna)["total"] == (8 + 3) * 3

    sonntag.home_goals, sonntag.away_goals = 0, 3                           # Tendenz falsch
    db.session.commit()
    assert row_for(compute_standings(competition), anna)["total"] == 0


def test_gluecksjoker_zaehlt_auch_ohne_tipp(app, competition):
    """0 Punkte an einem Spieltag werden zu 3, auch wenn sie vom Nichttippen kommen."""
    anna, ben = mkplayer("Anna", competition), mkplayer("Ben", competition)
    m = mkmatch(competition, "1", "A", "B", None, None, days_ago=-1)
    m.finished = False
    lucky = JokerType.query.filter_by(auto_effect="lucky", competition_id=competition.id).first()
    for md in ("1", "2"):
        db.session.add(JokerPlay(competition_id=competition.id, player_id=anna.id, joker_type_id=lucky.id, matchday=md))
    db.session.commit()
    assert row_for(compute_standings(competition), anna)["total"] == 0      # noch kein Ergebnis

    m.home_goals, m.away_goals, m.finished = 2, 1, True
    db.session.commit()
    rows = compute_standings(competition)
    assert row_for(rows, anna)["total"] == 3 and row_for(rows, ben)["total"] == 0


def test_gleiche_punktzahl_gleicher_rang(app, competition):
    m = mkmatch(competition, "1", "A", "B", 2, 1)
    for name, home, away in (("Anna", 2, 1), ("Ben", 0, 2), ("Cem", 2, 1), ("Dora", 0, 1)):
        tip(mkplayer(name, competition), m, home, away)
    assert [(r["player"].name, r["rank"]) for r in compute_standings(competition)] == [
        ("Anna", 1), ("Cem", 1), ("Ben", 3), ("Dora", 3)]


def test_nur_tippspiel_zaehlt_tipps_und_anpassungen(app, competition):
    """Umstellen mitten im Turnier: Joker, Missionen und Challenges sind dann
    ausgeblendet und duerfen das Total nicht unsichtbar veraendern."""
    anna = mkplayer("Anna", competition)
    m = mkmatch(competition, "1", "A", "B", 2, 1)
    tip(anna, m, 2, 1)
    double = JokerType.query.filter_by(auto_effect="double", competition_id=competition.id).first()
    mission = Mission.query.filter_by(competition_id=competition.id).first()
    db.session.add_all([
        JokerPlay(competition_id=competition.id, player_id=anna.id, joker_type_id=double.id,
                  match_id=m.id, matchday="1"),
        MissionAssignment(competition_id=competition.id, player_id=anna.id, mission_id=mission.id,
                          completed=True),
        Adjustment(competition_id=competition.id, player_id=anna.id, points=-2)])
    Challenge.query.filter_by(competition_id=competition.id).first().winner_player_id = anna.id
    db.session.commit()
    assert row_for(compute_standings(competition), anna)["total"] == 16 + mission.points + 5 - 2

    competition.simple_mode = True
    db.session.commit()
    row = row_for(compute_standings(competition), anna)
    assert (row["tips"], row["joker"], row["missions"], row["challenges"], row["total"]) == (8, 0, 0, 0, 6)


def test_nur_tippspiel_zeigt_anpassungen_in_der_tabelle(app, admin_login, competition):
    """Sonst steht neben 8 Tipp-Punkten ein Total von 6, ohne Erklaerung."""
    anna = mkplayer("Anna", competition)
    tip(anna, mkmatch(competition, "1", "A", "B", 2, 1), 2, 1)
    competition.simple_mode = True
    db.session.commit()
    assert "Adj." not in admin_login.get("/").get_data(as_text=True)
    db.session.add(Adjustment(competition_id=competition.id, player_id=anna.id, points=-2))
    db.session.commit()
    html = admin_login.get("/").get_data(as_text=True)
    assert "Adj." in html and "Miss." not in html
    row = html.split("<b>Anna</b>")[1].split("</tr>")[0]
    assert re.findall(r">(-?\d+)<", row) == ["8", "-2", "6"]
