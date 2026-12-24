# -*- coding: utf-8 -*-
"""
Rauchtests fuer die zentralen Routen: erreichbar nach Login, durchsetzen
von login_required/admin_required, Security-Header auf jeder Antwort.

Bewusst keine vollstaendigen Verhaltenstests jeder Route (das waere viel
Aufwand fuer wenig zusaetzlichen Schutz) - dieses Modul soll vor allem
verhindern, dass ein zukuenftiger Umbau (z.B. weitere Blueprint-Aenderungen)
eine Route still kaputt macht (404 statt 200, falscher Decorator etc.).
"""
import json

import pytest


PUBLIC_ROUTES = ["/tips", "/jokers", "/missions", "/challenges", "/awards",
                 "/passwort", "/hilfe"]

ADMIN_ROUTES = ["/admin", "/admin/players", "/admin/matches", "/admin/assign",
                "/admin/adjustments", "/admin/jokerplays", "/admin/catalog/jokers"]


@pytest.mark.parametrize("path", PUBLIC_ROUTES)
def test_public_route_requires_login(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


@pytest.mark.parametrize("path", PUBLIC_ROUTES)
def test_public_route_reachable_after_login(admin_login, path):
    r = admin_login.get(path)
    assert r.status_code == 200, f"{path} sollte nach Login erreichbar sein"


@pytest.mark.parametrize("path", ADMIN_ROUTES)
def test_admin_route_requires_login(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code in (302, 403)


@pytest.mark.parametrize("path", ADMIN_ROUTES)
def test_admin_route_reachable_for_admin(admin_login, path):
    r = admin_login.get(path)
    assert r.status_code == 200, f"{path} sollte fuer Admin erreichbar sein"


def test_dashboard_reachable_after_login(admin_login):
    r = admin_login.get("/")
    assert r.status_code == 200


def test_security_headers_present_on_every_response(admin_login):
    for path in ["/", "/login"] + PUBLIC_ROUTES:
        r = admin_login.get(path)
        assert r.headers.get("X-Content-Type-Options") == "nosniff", path
        assert r.headers.get("X-Frame-Options") == "SAMEORIGIN", path
        assert r.headers.get("Content-Security-Policy"), path


def test_unknown_route_returns_404(client):
    r = client.get("/does-not-exist")
    assert r.status_code == 404


def test_json_import_zweimal_legt_nichts_doppelt_an(app, admin_login):
    from models import Match
    plan = json.dumps([
        {"home": "Testland", "away": "Beispielland", "kickoff": "2030-06-08T18:00"},
        {"home": "Beispielland", "away": "Testland", "kickoff": "2030-06-12T18:00"},
    ])
    admin_login.post("/admin/matches/import", data={"payload": plan})
    seite = admin_login.post("/admin/matches/import", data={"payload": plan},
                             follow_redirects=True).get_data(as_text=True)
    with app.app_context():
        assert Match.query.count() == 2
    assert "2 matches already existed and were skipped." in seite


def test_ausgeschaltete_challenge_verschwindet_ausser_sie_zaehlt_schon(admin_login, competition):
    from extensions import db
    from models import Challenge
    first, second, third = Challenge.query.filter_by(competition_id=competition.id).limit(3).all()
    first.active = second.active = False
    second.winner_player_id = 1
    db.session.commit()
    seite = admin_login.get("/challenges").get_data(as_text=True)
    assert first.title not in seite
    assert second.title in seite and third.title in seite


def _spuren(player_id, match, competition):
    """Alles, was eine Person und ein Spiel in der Datenbank hinterlassen koennen."""
    from extensions import db
    from models import Adjustment, Challenge, JokerPlay, JokerType, Membership, Mission, MissionAssignment, Tip
    cid = competition.id
    joker = {j.auto_effect: j.id for j in JokerType.query.filter_by(competition_id=cid)}
    db.session.add_all([
        Membership(player_id=player_id, competition_id=cid, plays=True),
        Tip(player_id=player_id, match_id=match.id, home=1, away=0),
        JokerPlay(competition_id=cid, player_id=player_id, joker_type_id=joker["double"], match_id=match.id),
        JokerPlay(competition_id=cid, player_id=player_id, joker_type_id=joker["lucky"], matchday="1"),
        MissionAssignment(competition_id=cid, player_id=player_id, completed=True,
                          mission_id=Mission.query.filter_by(competition_id=cid).first().id),
        Adjustment(competition_id=cid, player_id=player_id, points=7)])
    Challenge.query.filter_by(competition_id=cid).first().winner_player_id = player_id
    db.session.commit()


def _spiel_und_person(competition):
    from datetime import datetime
    from extensions import db
    from models import Match, Player
    m = Match(competition_id=competition.id, home="A", away="B", kickoff=datetime(2026, 1, 1),
              home_goals=1, away_goals=0, finished=True)
    p = Player(name="Tom", pw_hash="x")
    db.session.add_all([m, p])
    db.session.commit()
    _spuren(p.id, m, competition)
    return m, p


def test_neues_konto_erbt_keine_punkte_einer_geloeschten_person(admin_login, competition):
    from models import Player
    from scoring import compute_standings
    _, tom = _spiel_und_person(competition)
    old_id = tom.id
    assert compute_standings(competition)[0]["total"] > 0
    admin_login.post("/admin/players", data={"action": "delete", "id": old_id})
    admin_login.post("/admin/players", data={"name": "Neu", "password": "neues-pw", "plays": "on"})
    assert Player.query.filter_by(name="Neu").one().id == old_id
    [row] = compute_standings(competition)
    assert (row["player"].name, row["total"], row["adjust"]) == ("Neu", 0, 0)


def test_geloeschtes_spiel_gibt_seine_joker_zurueck(admin_login, competition):
    from models import JokerPlay, Tip
    m, _ = _spiel_und_person(competition)
    admin_login.post("/admin/matches", data={"action": "delete", "id": m.id})
    assert Tip.query.count() == 0
    assert [jp.matchday for jp in JokerPlay.query.all()] == ["1"]     # nur der Spieltag-Joker bleibt


def test_neustart_raeumt_reste_geloeschter_personen_auf(app, competition):
    """Aeltere Versionen liessen sie liegen."""
    import app as app_module
    from extensions import db
    from models import Adjustment, Challenge, JokerPlay, Membership, MissionAssignment, Tip
    _, tom = _spiel_und_person(competition)
    db.session.delete(tom)
    db.session.commit()
    app_module.seed()
    for model in (Adjustment, JokerPlay, Membership, MissionAssignment, Tip):
        assert model.query.count() == 0, model.__name__
    assert Challenge.query.filter(Challenge.winner_player_id.isnot(None)).count() == 0


def test_person_anlegen_beachtet_haken_und_passwortlaenge(admin_login, competition):
    from models import Membership, Player
    admin_login.post("/admin/players", data={"name": "Kurz", "password": "12345", "plays": "on"})
    assert Player.query.filter_by(name="Kurz").first() is None
    admin_login.post("/admin/players", data={"name": "Pausiert", "password": "123456"})   # Haken entfernt
    admin_login.post("/admin/players", data={"name": "Dabei", "password": "123456", "plays": "on"})
    member = {m.player_id for m in Membership.query.filter_by(competition_id=competition.id)}
    ids = {p.name: p.id for p in Player.query.all()}
    assert ids["Dabei"] in member and ids["Pausiert"] not in member


def test_eigenes_liga_kuerzel_blockiert_die_auswahlliste_nicht(admin_login, competition):
    from extensions import db
    competition.feed_league, competition.feed_season = "oebl1", "2026"
    db.session.commit()
    seite = admin_login.get("/admin/matches").get_data(as_text=True)
    assert '<option value="oebl1" selected>oebl1</option>' in seite
    assert 'name="league_custom" placeholder="e.g. bl1" value=""' in seite


def test_spielleitung_sieht_wann_ein_joker_eingesetzt_wurde(admin_login, competition):
    from datetime import datetime
    from extensions import db
    from models import JokerPlay
    _spiel_und_person(competition)
    JokerPlay.query.first().created_at = datetime(2026, 7, 1, 12, 34)
    db.session.commit()
    assert "01.07. 14:34" in admin_login.get("/admin/jokerplays").get_data(as_text=True)


def test_doppelklick_endet_nicht_mit_fehler_500(admin_login, competition, monkeypatch):
    """Die zweite Anfrage prueft noch, bevor die erste gespeichert hat."""
    from models import Membership
    import routes.admin
    data = {"action": "selfplay", "on": "1"}
    assert admin_login.post("/admin/solo", data=data).status_code == 302
    monkeypatch.setattr(routes.admin, "self_membership", lambda *a: None)
    assert admin_login.post("/admin/solo", data=data).status_code == 302
    assert Membership.query.count() == 1
