# -*- coding: utf-8 -*-
"""
Computer-Gegner ("Bots") fuer ORAKEL FC.

Damit macht das Tippspiel auch allein Spass: Die Spielleitung schaltet pro
Turnier beliebig viele Bots dazu, die automatisch tippen und ganz normal in
der Tabelle stehen. Jeder Bot verfolgt eine simple, nachvollziehbare
Strategie - wer sie schlaegt, war besser als Statistik, Heimvorteil, Remis
oder Zufall.

Regeln (bewusst wie bei Menschen):
- Ein Bot tippt erst kurz vor dem Anpfiff (BOT_LEAD), damit das Form-Orakel
  die neuesten Ergebnisse kennt - und nie nach dem Anpfiff. Was ein Bot
  verpasst (z.B. weil die App aus war), bleibt ungetippt.
- Bots spielen keine Joker und keine Risiko-Tipps, haben keine Missionen und
  koennen sich nicht einloggen.
- Bot-Tipps zaehlen nicht zur "Tipp der Gruppe"-Verteilung und sind erst
  nach dem Anpfiff sichtbar.
"""
import random
import secrets
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from extensions import db
from models import Match, Membership, Player, Tip, now_local
from stats import head_to_head, recommend_tip, team_form

BOT_LEAD = timedelta(hours=2)

# Reihenfolge = Anzeige-Reihenfolge im Admin-Bereich.
BOTS = {
    "form": {"name": "🤖 Form-Orakel",
             "desc": "Tippt nach der Form der letzten Spiele – wie der Tipp-Vorschlag beim Tippen."},
    "home": {"name": "🤖 Heimvorteil",
             "desc": "Tippt immer 2:1 für die Heimmannschaft."},
    "draw": {"name": "🤖 Remis-König",
             "desc": "Tippt immer 1:1."},
    "random": {"name": "🤖 Zufall",
               "desc": "Würfelt ein typisches Fußball-Ergebnis (häufige Ergebnisse kommen öfter)."},
}

# Grob nach der Haeufigkeit realer Ergebnisse gewichtet (Profi-Ligen).
_RANDOM_SCORES = [
    ((1, 1), 11), ((1, 0), 10), ((2, 1), 9), ((2, 0), 8), ((0, 1), 7), ((1, 2), 7),
    ((0, 0), 7), ((2, 2), 5), ((3, 1), 5), ((0, 2), 5), ((3, 0), 4), ((1, 3), 3),
    ((3, 2), 3), ((2, 3), 2), ((0, 3), 2), ((4, 1), 2), ((4, 0), 2), ((1, 4), 1),
]


def ensure_bot(strategy):
    """Bot-Spieler fuer eine Strategie holen bzw. beim ersten Mal anlegen."""
    if strategy not in BOTS:
        raise ValueError("Unbekannte Bot-Strategie: %r" % strategy)
    bot = Player.query.filter_by(is_bot=True, bot_strategy=strategy).first()
    if bot:
        return bot
    name = BOTS[strategy]["name"]
    if Player.query.filter_by(name=name).first():
        name = "%s (Bot)" % name
    # Zufaelliges, nirgends gespeichertes Passwort; login() lehnt Bots
    # ohnehin ab - doppelt haelt besser.
    bot = Player(name=name, pw_hash=generate_password_hash(secrets.token_urlsafe(32)),
                 is_admin=False, plays=True, is_bot=True, bot_strategy=strategy)
    db.session.add(bot)
    db.session.commit()
    return bot


def active_bot_strategies(competition):
    """Strategien der Bots, die in diesem Turnier mitspielen."""
    rows = (db.session.query(Player.bot_strategy)
            .join(Membership, Membership.player_id == Player.id)
            .filter(Player.is_bot.is_(True), Membership.competition_id == competition.id,
                    Membership.plays.is_(True)).all())
    return {r[0] for r in rows}


def set_bot_active(competition, strategy, active):
    """Bot in einem Turnier an- oder abmelden. Abmelden loescht keine
    Tipps - beim erneuten Anmelden steht der Bot wieder mit seinen alten
    Punkten in der Tabelle."""
    bot = ensure_bot(strategy)
    mem = Membership.query.filter_by(player_id=bot.id, competition_id=competition.id).first()
    if active and not mem:
        db.session.add(Membership(player_id=bot.id, competition_id=competition.id, plays=True))
    elif active and mem:
        mem.plays = True
    elif mem:
        db.session.delete(mem)
    db.session.commit()


def bot_tip(bot, match):
    """Tipp (heim, auswaerts) eines Bots fuer ein Spiel."""
    strategy = bot.bot_strategy
    if strategy == "home":
        return 2, 1
    if strategy == "draw":
        return 1, 1
    if strategy == "random":
        # Pro Bot und Spiel fest (reproduzierbar), aber nicht vorhersehbar.
        rng = random.Random("%s-%s" % (bot.id, match.id))
        scores, weights = zip(*_RANDOM_SCORES)
        return rng.choices(scores, weights=weights)[0]
    # "form": dieselbe Einschaetzung wie der Tipp-Vorschlag im Info-Panel,
    # nur aus Spielen vor diesem Anpfiff. Ohne Datenbasis (Saisonstart):
    # Heimvorteil.
    rec = recommend_tip(match,
                        team_form(match.competition_id, match.home, match.kickoff),
                        team_form(match.competition_id, match.away, match.kickoff),
                        head_to_head(match.competition_id, match.home, match.away, match.kickoff))
    if not rec:
        return 2, 1
    home, away = rec["score"].split(":")
    return int(home), int(away)


def place_bot_tips(now=None):
    """Alle faelligen Bot-Tipps abgeben: Spiele, die in den naechsten
    BOT_LEAD Stunden anpfeifen und fuer die der Bot noch nicht getippt hat.
    Idempotent und billig - darf bei jedem Seitenaufruf laufen. Liefert die
    Anzahl neu abgegebener Tipps."""
    now = now or now_local()
    bots = Player.query.filter_by(is_bot=True).all()
    new_tips = []
    for bot in bots:
        comp_ids = [m.competition_id for m in
                    Membership.query.filter_by(player_id=bot.id, plays=True).all()]
        if not comp_ids:
            continue
        due = Match.query.filter(Match.competition_id.in_(comp_ids),
                                 Match.kickoff > now, Match.kickoff <= now + BOT_LEAD).all()
        if not due:
            continue
        tipped = {t.match_id for t in Tip.query.filter(
            Tip.player_id == bot.id, Tip.match_id.in_([m.id for m in due])).all()}
        for m in due:
            if m.id in tipped:
                continue
            home, away = bot_tip(bot, m)
            new_tips.append(Tip(player_id=bot.id, match_id=m.id, home=home, away=away))
    if new_tips:
        # Erst hier in die Session: sonst schreibt schon die naechste Abfrage oben
        # (Autoflush), und der IntegrityError kaeme ausserhalb des try.
        try:
            db.session.add_all(new_tips)
            db.session.commit()
        except IntegrityError:
            # Paralleler Lauf (Hintergrund-Job + Seitenaufruf) war schneller -
            # dessen Tipps gelten, nichts verloren.
            db.session.rollback()
            return 0
    return len(new_tips)


def bot_tips_for_match(match):
    """Bot-Tipps zu einem Spiel fuers Info-Panel - erst nach dem Anpfiff,
    damit niemand einfach den Bot abschreibt."""
    if not match.locked:
        return []
    rows = (db.session.query(Player.name, Tip.home, Tip.away)
            .join(Tip, Tip.player_id == Player.id)
            .filter(Player.is_bot.is_(True), Tip.match_id == match.id)
            .order_by(Player.id).all())
    return [{"name": n, "home": h, "away": a} for n, h, a in rows]
