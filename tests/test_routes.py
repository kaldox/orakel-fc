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
