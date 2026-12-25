# -*- coding: utf-8 -*-
"""
Tests fuer den Solo-Modus: Admin spielt selbst mit, Computer-Gegner (bots.py)
und der Hintergrund-Job (jobs.py).
"""
from datetime import timedelta

from sqlalchemy import text
from werkzeug.security import generate_password_hash

import bots
from extensions import db
from models import Match, Membership, Player, Tip, now_local
from bots import (BOT_LEAD, BOTS, active_bot_strategies, bot_tip, bot_tips_for_match,
                  ensure_bot, place_bot_tips, set_bot_active)
from scoring import compute_standings
from stats import tip_distribution


def mkmatch(competition, home="A", away="B", minutes=60, md="1", score=None):
    """Spiel mit Anpfiff in `minutes` Minuten (negativ = in der Vergangenheit)."""
    m = Match(competition_id=competition.id, matchday=md, stage="T", home=home, away=away,
              kickoff=now_local() + timedelta(minutes=minutes))
    if score:
        m.home_goals, m.away_goals = score
        m.finished = True
    db.session.add(m)
    db.session.commit()
    return m


def admin():
    return Player.query.filter_by(is_admin=True).first()


# --- Admin spielt selbst mit -------------------------------------------------

def test_admin_kann_selbst_mitspielen_und_wieder_austreten(app, admin_login, competition):
    m = mkmatch(competition, minutes=-200, score=(2, 1))
    db.session.add(Tip(player_id=admin().id, match_id=m.id, home=2, away=1))
    db.session.commit()
    assert all(r["player"].id != admin().id for r in compute_standings(competition))

    admin_login.post("/admin/solo", data={"action": "selfplay", "on": "1"})
    rows = compute_standings(competition)
    mine = next(r for r in rows if r["player"].id == admin().id)
    assert mine["total"] == 8  # exakter Tipp zaehlt

    admin_login.post("/admin/solo", data={"action": "selfplay", "on": "0"})
    assert all(r["player"].id != admin().id for r in compute_standings(competition))
    # Tipps bleiben beim Austreten erhalten
    assert Tip.query.filter_by(player_id=admin().id).count() == 1


def test_admin_startseite_zeigt_solo_karte(admin_login):
    html = admin_login.get("/admin").get_data(as_text=True)
    assert 'action="/admin/solo"' in html
    for b in BOTS.values():
        assert b["name"] in html


# --- Computer-Gegner ---------------------------------------------------------

def test_bots_ueber_admin_an_und_abmelden(app, admin_login, competition):
    admin_login.post("/admin/solo", data={"action": "bots", "bot": ["form", "draw"]})
    assert active_bot_strategies(competition) == {"form", "draw"}
    admin_login.post("/admin/solo", data={"action": "bots", "bot": ["random"]})
    assert active_bot_strategies(competition) == {"random"}
    # Bots tauchen nicht in der Spielerverwaltung auf
    html = admin_login.get("/admin/players").get_data(as_text=True)
    assert BOTS["random"]["name"] not in html


def test_abgewaehlte_bots_bleiben_nach_neustart_aus(app, admin_login, competition):
    import app as app_module
    admin_login.post("/admin/solo", data={"action": "bots", "bot": ["form"]})
    app_module.seed()  # laeuft bei jedem Start der App
    assert active_bot_strategies(competition) == {"form"}


def test_ensure_bot_legt_jeden_bot_nur_einmal_an(app):
    a = ensure_bot("home")
    b = ensure_bot("home")
    assert a.id == b.id and a.is_bot and a.bot_strategy == "home"


def test_bot_kann_sich_nicht_einloggen(app, client):
    bot = ensure_bot("draw")
    bot.pw_hash = generate_password_hash("bekannt")  # selbst mit bekanntem Passwort nicht
    db.session.commit()
    r = client.post("/login", data={"name": bot.name, "password": "bekannt"})
    assert r.status_code == 200  # Login-Seite mit Fehlermeldung, kein Redirect
    with client.session_transaction() as s:
        assert "pid" not in s


def test_bots_tippen_nur_kurz_vor_anpfiff(app, competition):
    set_bot_active(competition, "home", True)
    soon = mkmatch(competition, minutes=30)
    later = mkmatch(competition, minutes=int(BOT_LEAD.total_seconds() // 60) + 60)
    past = mkmatch(competition, minutes=-30)

    assert place_bot_tips() == 1
    bot = ensure_bot("home")
    tipped = {t.match_id for t in Tip.query.filter_by(player_id=bot.id).all()}
    assert tipped == {soon.id}            # nicht zu frueh, nie nach Anpfiff
    assert place_bot_tips() == 0          # idempotent
    assert later.id not in tipped and past.id not in tipped


def test_zwei_laeufe_tippen_im_selben_moment(app, competition, monkeypatch):
    """Hintergrund-Job und Startseite. Der langsamere brach mit einem Fehler ab."""
    for strategy in ("home", "draw"):
        set_bot_active(competition, strategy, True)
    mkmatch(competition, minutes=30)
    tip = bots.bot_tip

    def other_run_was_faster(bot, match):
        with db.engine.begin() as conn:
            conn.execute(text("INSERT INTO tip (player_id, match_id, home, away) VALUES (:p, :m, 2, 1)"),
                         {"p": bot.id, "m": match.id})
        return tip(bot, match)
    monkeypatch.setattr(bots, "bot_tip", other_run_was_faster)
    assert place_bot_tips() == 0
    assert Tip.query.count() == 2


def test_abgemeldeter_bot_tippt_nicht(app, competition):
    set_bot_active(competition, "home", True)
    set_bot_active(competition, "home", False)
    mkmatch(competition, minutes=30)
    assert place_bot_tips() == 0


def test_feste_strategien(app, competition):
    m = mkmatch(competition)
    assert bot_tip(ensure_bot("home"), m) == (2, 1)
    assert bot_tip(ensure_bot("draw"), m) == (1, 1)


def test_zufalls_bot_ist_pro_spiel_reproduzierbar(app, competition):
    bot = ensure_bot("random")
    matches = [mkmatch(competition, home="H%d" % i, away="G%d" % i) for i in range(12)]
    first = [bot_tip(bot, m) for m in matches]
    assert first == [bot_tip(bot, m) for m in matches]
    assert all(h >= 0 and a >= 0 for h, a in first)
    assert len(set(first)) > 1  # wuerfelt wirklich


def test_form_bot_folgt_der_form_und_faellt_sonst_auf_heimvorteil_zurueck(app, competition):
    bot = ensure_bot("form")
    target = mkmatch(competition, home="Stark", away="Schwach", minutes=60)
    assert bot_tip(bot, target) == (2, 1)  # noch keine Datenbasis
    for i in range(3):
        mkmatch(competition, home="Stark", away="X%d" % i, minutes=-1440 * (i + 1), score=(3, 0))
        mkmatch(competition, home="Y%d" % i, away="Schwach", minutes=-1440 * (i + 1), score=(2, 0))
    assert bot_tip(bot, target) == (2, 0)  # klare Form -> deutlicher Heimsieg


def test_bots_stehen_in_der_tabelle(app, competition):
    set_bot_active(competition, "draw", True)
    m = mkmatch(competition, minutes=30)
    place_bot_tips()
    m.kickoff = now_local() - timedelta(hours=3)
    m.home_goals, m.away_goals, m.finished = 1, 1, True
    db.session.commit()
    row = next(r for r in compute_standings(competition) if r["player"].is_bot)
    assert row["total"] == 8


def test_bot_tipps_zaehlen_nicht_zur_gruppe_und_sind_erst_nach_anpfiff_sichtbar(app, competition):
    set_bot_active(competition, "draw", True)
    m = mkmatch(competition, minutes=30)
    place_bot_tips()
    assert tip_distribution(m.id) is None    # nur der Bot hat getippt
    assert bot_tips_for_match(m) == []       # vor Anpfiff geheim
    m.kickoff = now_local() - timedelta(minutes=1)
    db.session.commit()
    assert bot_tips_for_match(m) == [{"name": BOTS["draw"]["name"], "home": 1, "away": 1}]


def test_tippen_seite_zeigt_bot_tipps_nach_anpfiff(app, admin_login, competition):
    set_bot_active(competition, "home", True)
    m = mkmatch(competition, home="Basel", away="Zürich", minutes=30)
    place_bot_tips()
    m.kickoff = now_local() - timedelta(minutes=5)
    db.session.commit()
    html = admin_login.get("/tips").get_data(as_text=True)
    assert BOTS["home"]["name"] + " 2:1" in html


# --- Hintergrund-Job ---------------------------------------------------------

def test_job_durchlauf_gibt_bot_tipps_ab_und_laesst_turniere_ohne_quelle_in_ruhe(app, competition):
    import jobs
    set_bot_active(competition, "draw", True)
    mkmatch(competition, minutes=45)
    done = jobs.run_once()
    assert done["bot_tips"] == 1 and done["synced"] == []


def test_job_fehler_in_einem_turnier_haelt_den_rest_nicht_auf(app, competition, second_competition, monkeypatch):
    import feeds
    import jobs
    for c in (competition, second_competition):
        c.feed_league, c.feed_auto = "bl1", True
    db.session.commit()
    set_bot_active(competition, "draw", True)
    mkmatch(competition, minutes=45)

    def sync(comp):
        if comp.id == competition.id:
            raise ValueError("unerwartete Antwort")
    monkeypatch.setattr(feeds, "sync_competition", sync)
    done = jobs.run_once()
    assert done["bot_tips"] == 1 and [name for name, _ in done["synced"]] == [second_competition.name]


def test_form_bot_tippt_erst_nach_dem_abgleich(app, competition, monkeypatch):
    """Sonst kennt er die Ergebnisse nicht, die derselbe Lauf gerade holt."""
    import feeds
    import jobs
    competition.feed_league, competition.feed_auto = "bl1", True
    db.session.commit()
    set_bot_active(competition, "form", True)
    target = mkmatch(competition, home="Stark", away="Schwach", minutes=60)

    def sync(comp):
        for i in range(3):
            mkmatch(comp, home="Stark", away="X%d" % i, minutes=-1440 * (i + 1), score=(3, 0))
            mkmatch(comp, home="Y%d" % i, away="Schwach", minutes=-1440 * (i + 1), score=(2, 0))
    monkeypatch.setattr(feeds, "sync_competition", sync)
    jobs.run_once()
    tip = Tip.query.filter_by(match_id=target.id).one()
    assert (tip.home, tip.away) == (2, 0)


# --- Tippen-Seite bei einer ganzen Saison ------------------------------------

def test_tippen_seite_zeigt_nur_aktuelle_spieltage(app, admin_login, competition):
    for md in range(1, 4):      # abgeschlossen
        mkmatch(competition, home="F%d" % md, away="G%d" % md, md=str(md), minutes=-1440 * (10 - md), score=(1, 0))
    for md in range(4, 10):     # offen
        mkmatch(competition, home="O%d" % md, away="P%d" % md, md=str(md), minutes=1440 * md)
    html = admin_login.get("/tips").get_data(as_text=True)
    assert "F3 " in html and "F2 " not in html          # nur der letzte abgeschlossene
    assert "O6 " in html and "O7 " not in html          # nur die naechsten 3 offenen
    assert "/tips?alle=1" in html
    html = admin_login.get("/tips?alle=1").get_data(as_text=True)
    assert "F1 " in html and "O9 " in html


def test_tippen_seite_zeigt_naechsten_spieltag_trotz_verlegter_spiele(app, admin_login, competition):
    """Nachholspiele halten alte Spieltage offen. Sie duerfen den naechsten
    Spieltag nicht verdraengen."""
    for md in range(1, 5):
        mkmatch(competition, home="F%d" % md, md=str(md), minutes=-1440 * (10 - md), score=(1, 0))
        mkmatch(competition, home="Nachholspiel%d" % md, md=str(md), minutes=1440 * (60 + md))
    for md in range(5, 10):
        mkmatch(competition, home="O%d" % md, md=str(md), minutes=1440 * (md - 4))
    html = admin_login.get("/tips").get_data(as_text=True)
    assert all("O%d " % md in html for md in (5, 6, 7)) and "O8 " not in html
    assert "F4 " in html and "F3 " not in html          # der zuletzt gespielte bleibt sichtbar


def test_abgesagtes_spiel_haelt_seinen_spieltag_nicht_offen(app, admin_login, competition):
    """Anpfiff vorbei, aber nie ein Ergebnis: belegte frueher auf Dauer einen der drei Plaetze."""
    for md in (1, 2):
        mkmatch(competition, home="F%d" % md, md=str(md), minutes=-1440 * (10 - md))
    for md in range(3, 7):
        mkmatch(competition, home="O%d" % md, md=str(md), minutes=1440 * md)
    html = admin_login.get("/tips").get_data(as_text=True)
    assert "O5 " in html and "O6 " not in html
    assert "F2 " in html and "F1 " not in html


def test_speichern_bleibt_in_der_ansicht_aller_spieltage(app, admin_login, competition):
    m = mkmatch(competition, minutes=600)
    data = {"match_id": m.id, "home": 1, "away": 0}
    assert admin_login.post("/tips?alle=1", data=data).headers["Location"] == "/tips?alle=1#m%d" % m.id
    assert admin_login.post("/tips", data=data).headers["Location"] == "/tips#m%d" % m.id


def test_laufendes_nachholspiel_ist_sichtbar(app, admin_login, competition):
    """Sein Spieltag ist der zuletzt gespielte, der letzte regulaere bleibt daneben stehen."""
    for md in range(1, 4):
        mkmatch(competition, home="F%d" % md, md=str(md), minutes=-1440 * (10 - md), score=(1, 0))
    mkmatch(competition, home="Nachholspiel", md="1", minutes=-30)
    mkmatch(competition, home="O4", md="4", minutes=1440)
    html = admin_login.get("/tips").get_data(as_text=True)
    assert "Nachholspiel " in html and "F3 " in html and "F2 " not in html
