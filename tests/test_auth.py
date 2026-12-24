# -*- coding: utf-8 -*-
"""
Tests fuer auth.py: Login-Flow, Bruteforce-Schutz, Open-Redirect-Schutz
und die login_required/admin_required-Decorators.
"""
import re

import pytest

from auth import _safe_next_target, _bf_locked, _bf_record, _bf_clear, _login_fails


def _get_csrf(client, path):
    r = client.get(path)
    m = re.search(r'name="csrf_token" value="([^"]+)"', r.get_data(as_text=True))
    return m.group(1) if m else None


# ── _safe_next_target: Open-Redirect-Schutz ──────────────────────────────────

@pytest.mark.parametrize("value,expected", [
    ("/dashboard", "/dashboard"),
    ("/tips?week=3", "/tips?week=3"),
    ("/", "/"),
    (None, None),
    ("", None),
    ("https://evil.example/phish", None),
    ("http://evil.example", None),
    ("//evil.example/phish", None),
    ("javascript:alert(1)", None),
    ("/tips\r\nX-Test: 1", None),
])
def test_safe_next_target(value, expected):
    assert _safe_next_target(value) == expected


# ── Bruteforce-Schutz ─────────────────────────────────────────────────────────

def test_bruteforce_lock_after_max_attempts():
    name = "bf-test-user"
    _login_fails.pop(name, None)
    try:
        for _ in range(7):
            _bf_record(name)
        assert not _bf_locked(name), "sollte unter dem Limit noch nicht gesperrt sein"
        _bf_record(name)  # 8. Fehlversuch
        assert _bf_locked(name), "sollte ab 8 Fehlversuchen gesperrt sein"
    finally:
        _bf_clear(name)


def test_bruteforce_clear_resets_lock():
    name = "bf-test-user-2"
    try:
        for _ in range(8):
            _bf_record(name)
        assert _bf_locked(name)
        _bf_clear(name)
        assert not _bf_locked(name)
    finally:
        _bf_clear(name)


def test_bruteforce_is_per_username_case_insensitive():
    name_lower = "bf-case-test"
    name_upper = "BF-CASE-TEST"
    _bf_clear(name_lower)
    try:
        for _ in range(8):
            _bf_record(name_lower)
        assert _bf_locked(name_upper), "Sperre sollte unabhaengig von Gross-/Kleinschreibung gelten"
    finally:
        _bf_clear(name_lower)


# ── Login-Flow (End-to-End ueber den Test-Client) ────────────────────────────

def test_login_required_redirects_to_login(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_admin_seite_ohne_anmeldung_fuehrt_zum_login_und_zurueck(client):
    assert client.get("/admin/matches").headers["Location"] == "/login?next=/admin/matches"
    r = client.post("/login?next=/admin/matches", data={"name": "admin", "password": "test-admin-password"})
    assert r.headers["Location"] == "/admin/matches"


def test_login_fuehrt_nicht_auf_eine_reine_post_adresse(client):
    assert client.post("/wettbewerb/wechseln", data={"competition_id": 1}).headers["Location"] == "/login"


def test_login_with_correct_credentials_succeeds(client):
    r = client.post("/login", data={"name": "admin", "password": "test-admin-password"},
                    follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["Location"] == "/"


def test_login_with_wrong_password_fails(client):
    r = client.post("/login", data={"name": "admin", "password": "falsch"},
                    follow_redirects=True)
    assert r.status_code == 200
    # Kein Redirect zum Dashboard -> immer noch auf der Login-Seite
    assert "Name oder Passwort stimmt nicht" in r.get_data(as_text=True) or \
           "doesn" in r.get_data(as_text=True).lower() or \
           "name" in r.get_data(as_text=True).lower()


def test_login_redirect_ignores_external_next(client):
    """Open-Redirect-Regressionstest: ?next= mit fremder Domain wird ignoriert."""
    r = client.post("/login?next=https://evil.example/phish",
                    data={"name": "admin", "password": "test-admin-password"},
                    follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["Location"] == "/", "Open-Redirect nicht blockiert!"


def test_login_redirect_allows_internal_next(client):
    r = client.post("/login?next=/tips",
                    data={"name": "admin", "password": "test-admin-password"},
                    follow_redirects=False)
    assert r.headers["Location"] == "/tips"


def test_admin_required_blocks_non_admin(app, client):
    from extensions import db
    from models import Player
    from werkzeug.security import generate_password_hash

    with app.app_context():
        db.session.add(Player(name="normalo", pw_hash=generate_password_hash("x"),
                              is_admin=False, plays=True))
        db.session.commit()

    client.post("/login", data={"name": "normalo", "password": "x"})
    r = client.get("/admin")
    assert r.status_code == 403


def test_logout_clears_session(client):
    client.post("/login", data={"name": "admin", "password": "test-admin-password"})
    assert client.get("/").status_code == 200
    client.get("/logout")
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


# ── Sitzungen und Startpruefung ──────────────────────────────────────────────

def _person(name, password, competition):
    from extensions import db
    from models import Membership, Player
    from werkzeug.security import generate_password_hash
    p = Player(name=name, pw_hash=generate_password_hash(password))
    db.session.add(p)
    db.session.commit()
    db.session.add(Membership(player_id=p.id, competition_id=competition.id, plays=True))
    db.session.commit()
    return p


def _login(app, name, password):
    c = app.test_client()
    c.post("/login", data={"name": name, "password": password})
    assert c.get("/").status_code == 200
    return c


def test_passwortwechsel_beendet_die_anderen_sitzungen(app, competition):
    _person("Anna", "altes-pw", competition)
    here, elsewhere = _login(app, "Anna", "altes-pw"), _login(app, "Anna", "altes-pw")
    here.post("/passwort", data={"current": "altes-pw", "new": "neues-pw", "confirm": "neues-pw"})
    assert here.get("/").status_code == 200
    assert "/login" in elsewhere.get("/").headers["Location"]


def test_neues_passwort_durch_die_spielleitung_beendet_sitzungen(app, admin_login, competition):
    anna = _person("Anna", "altes-pw", competition)
    session = _login(app, "Anna", "altes-pw")
    admin_login.post("/admin/players", data={"action": "resetpw", "id": anna.id, "password": "neues-pw"})
    assert "/login" in session.get("/").headers["Location"]
    # Das eigene Passwort setzt man dort, ohne sich selbst abzumelden.
    admin_login.post("/admin/players", data={"action": "resetpw", "id": 1, "password": "admin-neu"})
    assert admin_login.get("/admin").status_code == 200


def test_neues_konto_erbt_keine_alte_sitzung(app, admin_login, competition):
    """SQLite vergibt die id der zuletzt angelegten, geloeschten Person neu."""
    tom = _person("Tom", "toms-pw", competition)
    old_id, old_session = tom.id, _login(app, "Tom", "toms-pw")
    admin_login.post("/admin/players", data={"action": "delete", "id": old_id})
    assert _person("Neu", "neues-pw", competition).id == old_id
    assert "/login" in old_session.get("/").headers["Location"]


def _env_example(key):
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    return re.search(r"^%s=(.+)$" % key, text, re.M).group(1).strip()


def test_kein_start_mit_dem_beispielwert_fuer_secret_key(app, monkeypatch):
    """Der Wert steht im oeffentlichen Repo. Damit laesst sich ein Admin-Cookie faelschen."""
    import importlib
    import app as app_module
    monkeypatch.setenv("SECRET_KEY", _env_example("SECRET_KEY"))
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        importlib.reload(app_module)


def test_kein_admin_mit_dem_beispielpasswort(app, monkeypatch):
    import app as app_module
    from models import Player
    Player.query.delete()
    monkeypatch.setenv("ADMIN_PASSWORD", _env_example("ADMIN_PASSWORD"))
    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
        app_module.seed()
    assert Player.query.count() == 0


def test_bestehender_admin_behaelt_das_beispielpasswort_nicht(app, monkeypatch):
    """Aeltere Versionen liessen es zu. Nach dem Update kaeme sonst weiter jeder damit hinein."""
    import app as app_module
    from werkzeug.security import check_password_hash, generate_password_hash
    from extensions import db
    from models import Player
    example, admin = _env_example("ADMIN_PASSWORD"), Player.query.filter_by(is_admin=True).one()
    before = admin.pw_hash
    app_module.seed()
    assert admin.pw_hash == before  # ein eigenes Passwort bleibt, egal was in der .env steht

    admin.pw_hash = generate_password_hash(example)
    db.session.commit()
    monkeypatch.setenv("ADMIN_PASSWORD", example)
    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
        app_module.seed()
    monkeypatch.setenv("ADMIN_PASSWORD", "ein-eigenes-passwort")
    app_module.seed()
    assert check_password_hash(admin.pw_hash, "ein-eigenes-passwort")


def test_kein_admin_mit_leerem_passwort(app, monkeypatch):
    import app as app_module
    from models import Player
    Player.query.delete()
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
        app_module.seed()
