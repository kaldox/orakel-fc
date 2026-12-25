# -*- coding: utf-8 -*-
"""Navigation, Tutorial und die Zusicherung, dass Tests nie echte Daten anfassen."""
import tempfile
from pathlib import Path

import pytest


def test_tests_laufen_in_wegwerf_datenbank(app):
    """Die Fixture leert die Datenbank nach jedem Test - sie darf deshalb nie
    auf data/ im Projekt oder im Container zeigen."""
    from extensions import db
    path = Path(db.engine.url.database).resolve()
    assert path.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert not path.is_relative_to(Path(__file__).resolve().parent.parent)


@pytest.mark.parametrize("url", ["/", "/tips", "/jokers", "/hilfe"])
def test_mobile_leiste_markiert_aktiven_tab(admin_login, url):
    html = admin_login.get(url).get_data(as_text=True)
    active = [line for line in html.splitlines() if 'class="bnav active"' in line]
    assert len(active) == 1
    assert 'href="%s"' % url in active[0]


def test_tutorial_oeffnet_nur_auf_der_startseite(admin_login):
    trigger = "localStorage.getItem('ofc_tut_seen')"
    assert trigger in admin_login.get("/").get_data(as_text=True)
    assert trigger not in admin_login.get("/tips").get_data(as_text=True)
