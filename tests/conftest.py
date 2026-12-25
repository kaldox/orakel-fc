# -*- coding: utf-8 -*-
"""
Gemeinsame pytest-Fixtures fuer ORAKEL FC.

Jeder Test bekommt eine frische Datenbank in einem Wegwerf-Ordner und eine
isolierte Flask-App-Instanz - Tests beeinflussen sich nicht gegenseitig und
ruehren nie an einer echten orakel.db.
"""
import atexit
import os
import shutil
import tempfile

# WICHTIG: Umgebungsvariablen muessen gesetzt sein, BEVOR app.py importiert
# wird (SECRET_KEY wird beim Modul-Import geprueft, siehe app.py).
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")
os.environ.setdefault("ADMIN_NAME", "admin")
# Kein Hintergrund-Thread in Tests; Jobs werden dort direkt aufgerufen.
os.environ["ORAKEL_JOBS"] = "0"
# Immer ueberschreiben, nicht setdefault: app.py oeffnet die Datenbank in DATA_DIR
# schon beim Import, und die Fixture unten leert sie nach jedem Test. Im Container
# zeigt DATA_DIR auf die echten Daten.
_TMP_DATA = tempfile.mkdtemp(prefix="orakel-test-")
os.environ["DATA_DIR"] = _TMP_DATA
atexit.register(shutil.rmtree, _TMP_DATA, ignore_errors=True)

import pytest


@pytest.fixture()
def app():
    """Frische App-Instanz mit leerer Datenbank pro Test."""
    import importlib
    import app as app_module
    importlib.reload(app_module)  # frischer Modulzustand pro Test

    app_module.app.config["TESTING"] = True
    # CSRF in den meisten Tests ausgeschaltet; test_auth.py prueft ihn separat.
    app_module.app.config["WTF_CSRF_ENABLED"] = False

    with app_module.app.app_context():
        app_module.db.create_all()
        app_module.seed()
        yield app_module.app
        app_module.db.session.remove()
        app_module.db.drop_all()
        app_module.db.engine.dispose()  # sonst haelt Windows die Datei fest


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def admin_login(client):
    """Loggt den Test-Client als den geseedeten Admin ein."""
    client.post("/login", data={"name": "admin", "password": "test-admin-password"})
    return client


@pytest.fixture()
def competition(app):
    """Die beim Seed automatisch angelegte Default-Competition.

    Kein eigenes app.app_context() hier: der app-Fixture haelt bereits einen
    Kontext offen (yield liegt innerhalb von "with app.app_context()"), ein
    zusaetzlicher verschachtelter Kontext wuerde beim Verlassen die Session
    zuruecksetzen (Flask-SQLAlchemy teardown_appcontext) und das
    zurueckgegebene Objekt "detached" hinterlassen.
    """
    from models import Competition
    return Competition.query.order_by(Competition.id).first()


@pytest.fixture()
def second_competition(app):
    """Ein zweites, unabhaengiges Turnier - fuer Isolations-Tests."""
    from extensions import db
    from models import Competition
    c = Competition(slug="second", name="Second Competition",
                    matchday_label="Spieltag", stage_label="Runde")
    db.session.add(c)
    db.session.commit()
    return c
