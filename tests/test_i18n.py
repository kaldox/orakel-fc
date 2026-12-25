# -*- coding: utf-8 -*-
"""Jeder Text der Oberfläche braucht eine englische Übersetzung."""
import ast
import re
from pathlib import Path

import catalog_config
import competitions
from i18n import TR_EN

ROOT = Path(__file__).resolve().parent.parent
T_IN_VORLAGE = re.compile(r"""\bt\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")


def _texte():
    for f in (ROOT / "templates").glob("*.html"):
        for m in T_IN_VORLAGE.finditer(f.read_text(encoding="utf-8")):
            yield ast.literal_eval(m.group(1)), f.name
    for f in [*ROOT.glob("*.py"), *(ROOT / "routes").glob("*.py")]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Call) and getattr(n.func, "id", None) == "t"
                    and n.args and isinstance(n.args[0], ast.Constant)):
                yield n.args[0].value, f.name
    for _, label in catalog_config.EFFECTS:
        yield label, "catalog_config.py"
    for preset in competitions.FORMAT_PRESETS.values():
        for label in preset.values():
            yield label, "competitions.py"


def test_alle_texte_sind_uebersetzt():
    texte = list(_texte())
    assert len(texte) > 300  # Suche greift noch
    assert sorted({(text, datei) for text, datei in texte if text not in TR_EN}) == []


def test_platzhalter_stimmen_in_beiden_sprachen():
    platzhalter = re.compile(r"\{\w+\}")
    for de, en in TR_EN.items():
        assert set(platzhalter.findall(de)) == set(platzhalter.findall(en)), de


def test_turnierformate_erscheinen_auf_englisch(admin_login):
    seite = admin_login.get("/admin/wettbewerbe").get_data(as_text=True)
    assert "League phase + knockout" in seite
    assert "Schweizer Modus" not in seite


def test_passwort_seite_auf_englisch(admin_login):
    seite = admin_login.get("/passwort").get_data(as_text=True)
    assert "Current password" in seite and "Passwort" not in seite.split("<h1>")[1].split("</form>")[0]
