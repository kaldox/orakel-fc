# -*- coding: utf-8 -*-
"""
Datenbankmodelle fuer ORAKEL FC.

Alle SQLAlchemy-Modelle an einer Stelle, getrennt von Routen und Logik.
"""
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text

from extensions import db

# Zeitzone, in der Anstosszeiten gespeichert und verglichen werden. Bewusst
# unabhaengig von der Systemzeit: Ein Docker-Container laeuft sonst in UTC und
# wuerde Tipps 1-2 Stunden zu spaet sperren.
APP_TIMEZONE = os.environ.get("APP_TIMEZONE") or "Europe/Zurich"
_TZ = ZoneInfo(APP_TIMEZONE)


def now_local():
    """Aktuelle Wanduhrzeit in APP_TIMEZONE, ohne Zeitzonen-Info - im selben
    Format wie Match.kickoff gespeichert ist."""
    return datetime.now(_TZ).replace(tzinfo=None)


def to_local(dt_utc):
    """UTC-Zeitpunkt (aware oder naiv als UTC gemeint) -> naive Ortszeit."""
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    return dt_utc.astimezone(_TZ).replace(tzinfo=None)


def utcnow():
    """Aktuelle UTC-Zeit ohne Zeitzonen-Info (so wie bisher in der DB gespeichert).

    Ersetzt das veraltete datetime.utcnow(), Werte bleiben identisch.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    pw_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    plays = db.Column(db.Boolean, default=True)  # veraltet, ungenutzt seit Membership.plays (Abwaertskompatibilitaet)
    created_at = db.Column(db.DateTime, default=utcnow)
    # Computer-Gegner (siehe bots.py): kein Login moeglich, tippt automatisch.
    is_bot = db.Column(db.Boolean, default=False)
    bot_strategy = db.Column(db.String(20))


class Competition(db.Model):
    """Ein Turnier/eine Liga (z.B. 'WM 2026', 'Bundesliga 25/26', 'DFB-Pokal').
    Klammer um Spiele, Kataloge und Anpassungen - erlaubt mehrere parallele
    Tippspiele in derselben Installation."""
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    # Nur Vorbelegung/Beschriftung, keine eigene Wertungslogik pro Format.
    format = db.Column(db.String(20), default="league")  # league | cup | group_knockout | swiss
    matchday_label = db.Column(db.String(30), default="Spieltag")
    stage_label = db.Column(db.String(30), default="Phase")
    simple_mode = db.Column(db.Boolean, default=False)
    active = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)
    # Automatischer Spielplan/Ergebnisse (siehe feeds.py). feed_league ist das
    # OpenLigaDB-Kuerzel (z.B. "bl1"), feed_season das Startjahr ("2026").
    feed_league = db.Column(db.String(40))
    feed_season = db.Column(db.String(10))
    feed_auto = db.Column(db.Boolean, default=False)
    feed_synced_at = db.Column(db.DateTime)
    feed_status = db.Column(db.String(300))
    # Hier geloeschte Spiele (Match.ext_id, durch Leerzeichen getrennt), damit der
    # naechste Abgleich sie nicht wieder anlegt.
    feed_ignored = db.Column(db.Text)


class Membership(db.Model):
    """Teilnahme eines Spielers an einem Turnier (ersetzt Player.plays)."""
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"), nullable=False)
    plays = db.Column(db.Boolean, default=True)
    __table_args__ = (db.UniqueConstraint("player_id", "competition_id"),)


class Match(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    matchday = db.Column(db.String(20), default="1")
    stage = db.Column(db.String(40), default="Gruppe")
    home = db.Column(db.String(60), nullable=False)
    away = db.Column(db.String(60), nullable=False)
    kickoff = db.Column(db.DateTime, nullable=False)
    home_goals = db.Column(db.Integer)
    away_goals = db.Column(db.Integer)
    is_knockout = db.Column(db.Boolean, default=False)
    surprise = db.Column(db.Boolean, default=False)
    finished = db.Column(db.Boolean, default=False)
    # ID des Spiels in der externen Quelle (z.B. "oldb:83221"), damit
    # Verschiebungen und Ergebnisse dem richtigen Spiel zugeordnet werden.
    ext_id = db.Column(db.String(40))
    # JSON: was die Quelle zuletzt gemeldet hat (home, away, kickoff) und welches
    # Ergebnis der Abgleich zuletzt geschrieben hat (score). Daran erkennt feeds.py
    # den Unterschied zwischen "Quelle geaendert" und "von Hand geaendert".
    feed_state = db.Column(db.Text)

    @property
    def has_result(self):
        return self.finished and self.home_goals is not None and self.away_goals is not None

    @property
    def locked(self):
        return bool(self.finished) or now_local() >= self.kickoff


class Tip(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    match_id = db.Column(db.Integer, db.ForeignKey("match.id"), nullable=False)
    home = db.Column(db.Integer, nullable=False)
    away = db.Column(db.Integer, nullable=False)
    is_risk = db.Column(db.Boolean, default=False)
    __table_args__ = (db.UniqueConstraint("player_id", "match_id"),)


class JokerType(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    name = db.Column(db.String(80), nullable=False)
    emoji = db.Column(db.String(8), default="")
    description = db.Column(db.Text, default="")
    auto_effect = db.Column(db.String(20), default="manual")
    max_per_player = db.Column(db.Integer, default=1)
    active = db.Column(db.Boolean, default=True)


class JokerPlay(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    joker_type_id = db.Column(db.Integer, db.ForeignKey("joker_type.id"), nullable=False)
    match_id = db.Column(db.Integer, db.ForeignKey("match.id"))
    matchday = db.Column(db.String(20))
    target_player_id = db.Column(db.Integer, db.ForeignKey("player.id"))
    note = db.Column(db.String(200), default="")
    created_at = db.Column(db.DateTime, default=utcnow)


class Mission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    name = db.Column(db.String(80), nullable=False)
    emoji = db.Column(db.String(8), default="")
    description = db.Column(db.Text, default="")
    points = db.Column(db.Integer, default=8)
    active = db.Column(db.Boolean, default=True)


class MissionAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    mission_id = db.Column(db.Integer, db.ForeignKey("mission.id"), nullable=False)
    completed = db.Column(db.Boolean, default=False)


class Challenge(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    week = db.Column(db.String(30), default="Woche 1")
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, default="")
    points = db.Column(db.Integer, default=5)
    winner_player_id = db.Column(db.Integer, db.ForeignKey("player.id"))
    active = db.Column(db.Boolean, default=True)


class Award(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    name = db.Column(db.String(80), nullable=False)
    emoji = db.Column(db.String(8), default="")
    description = db.Column(db.Text, default="")
    winner_player_id = db.Column(db.Integer, db.ForeignKey("player.id"))


class ChaosEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    name = db.Column(db.String(80), nullable=False)
    emoji = db.Column(db.String(8), default="")
    description = db.Column(db.Text, default="")
    active = db.Column(db.Boolean, default=False)
    activated_at = db.Column(db.DateTime)


class Adjustment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"))
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    matchday = db.Column(db.String(20))
    points = db.Column(db.Integer, default=0)
    reason = db.Column(db.String(200), default="")
    created_at = db.Column(db.DateTime, default=utcnow)


class Setting(db.Model):
    """Einfacher Schluessel/Wert-Speicher fuer App-Einstellungen."""
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.String(200), default="")


# Verweise, ohne deren Ziel eine Zeile sinnlos ist: (Tabelle, Spalte, Ziel).
_REFERENCES = [
    ("membership", "player_id", "player"),
    ("tip", "player_id", "player"),
    ("tip", "match_id", "match"),
    ("joker_play", "player_id", "player"),
    ("joker_play", "target_player_id", "player"),
    ("joker_play", "match_id", "match"),
    ("joker_play", "joker_type_id", "joker_type"),
    ("mission_assignment", "player_id", "player"),
    ("mission_assignment", "mission_id", "mission"),
    ("adjustment", "player_id", "player"),
]


def remove_orphans():
    """Loescht, was auf geloeschte Personen, Spiele, Joker oder Missionen zeigt.
    SQLite vergibt die hoechste id nach dem Loeschen wieder: Das naechste Konto haette
    sonst die Tipps und Punkte der geloeschten Person. Der Aufrufer macht den Commit."""
    db.session.flush()
    for table, column, target in _REFERENCES:
        # IS NOT NULL: Ist die Zieltabelle leer, waere sonst auch NULL "nicht enthalten".
        db.session.execute(text('DELETE FROM "%s" WHERE %s IS NOT NULL AND %s NOT IN (SELECT id FROM "%s")'
                                % (table, column, column, target)))
    for table in ("challenge", "award"):
        db.session.execute(text("UPDATE %s SET winner_player_id = NULL "
                                "WHERE winner_player_id NOT IN (SELECT id FROM player)" % table))
