# -*- coding: utf-8 -*-
"""Oeffentliche Routen (fuer eingeloggte Spieler, nicht Admin-spezifisch)."""
import threading

from flask import (Blueprint, render_template, request, redirect, url_for,
                   session, flash, abort)
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import (ChaosEvent, JokerPlay, JokerType, Match, Membership,
                     Mission, MissionAssignment, Player, Tip, Award, Challenge, now_local)
from auth import (current_player, login_required, start_session, _bf_locked,
                  _bf_record, _bf_clear, _safe_next_target)
from competitions import require_competition, self_membership, switch_competition
from scoring import compute_standings
from bots import place_bot_tips
from stats import match_stats
from i18n_helpers import t
from catalog_config import EFFECT_HELP

public = Blueprint("public", __name__)

# So viele kommende Spieltage zeigt die Tippen-Seite standardmaessig.
TIPS_OPEN_DAYS = 3

# Tipps und Joker einzeln pruefen und speichern. Die App ist ein Prozess mit mehreren
# Threads: Zwei gleichzeitige Anfragen saehen sonst beide denselben Joker noch frei.
_write_lock = threading.Lock()


@public.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        pw = request.form.get("password", "")
        if name and _bf_locked(name):
            flash(t("Zu viele Fehlversuche. Bitte warte ein paar Minuten und versuch es erneut."), "error")
            return render_template("login.html")
        p = Player.query.filter_by(name=name).first()
        if p and not p.is_bot and check_password_hash(p.pw_hash, pw):
            _bf_clear(name)
            start_session(p)
            target = _safe_next_target(request.args.get("next")) or url_for("public.dashboard")
            return redirect(target)
        if name:
            _bf_record(name)
        flash(t("Name oder Passwort stimmt nicht."), "error")
    return render_template("login.html")


@public.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("public.login"))


@public.route("/wettbewerb/wechseln", methods=["POST"])
@login_required
def switch_competition_route():
    cid = request.form.get("competition_id")
    if cid and switch_competition(int(cid)):
        flash(t("Turnier gewechselt."), "ok")
    else:
        flash(t("Turnier nicht verfügbar."), "error")
    return redirect(request.referrer or url_for("public.dashboard"))


@public.route("/")
@login_required
def dashboard():
    comp = require_competition()
    place_bot_tips()
    rows = compute_standings(comp)
    me = current_player()
    my_mission = None
    a = MissionAssignment.query.filter_by(competition_id=comp.id, player_id=me.id).first()
    if a:
        my_mission = (db.session.get(Mission, a.mission_id), a)
    my_jokers = JokerPlay.query.filter_by(competition_id=comp.id, player_id=me.id).all()
    chaos = ChaosEvent.query.filter_by(competition_id=comp.id, active=True).all()
    return render_template("dashboard.html", rows=rows, my_mission=my_mission,
                           my_jokers=my_jokers, chaos=chaos,
                           joker_types={j.id: j for j in JokerType.query.filter_by(competition_id=comp.id).all()},
                           matches={m.id: m for m in Match.query.filter_by(competition_id=comp.id).all()})


@public.route("/tips", methods=["GET", "POST"])
@login_required
def tips():
    comp = require_competition()
    me = current_player()
    if request.method == "POST":
        m = db.session.get(Match, int(request.form["match_id"]))
        if not m or m.competition_id != comp.id:
            abort(404)
        # Meldungen stehen oben auf der Seite, zum Spiel springt sie deshalb nur, wenn alles klappt
        back = url_for("public.tips", alle=request.args.get("alle"))
        if m.locked:
            flash(t("Anpfiff vorbei – dieser Tipp ist gesperrt."), "error")
            return redirect(back)
        try:
            h = int(request.form["home"]); a = int(request.form["away"])
        except (ValueError, KeyError):
            flash(t("Bitte gültige Zahlen eintippen."), "error")
            return redirect(back)
        risk = bool(request.form.get("risk"))
        with _write_lock:
            saved = _save_tip(me, m, max(0, h), max(0, a), risk)
        if risk and not saved.is_risk:
            flash(t("Tipp ohne Risiko gespeichert: Das Spiel mit deinem Risiko-Tipp an diesem Spieltag "
                    "hat schon begonnen."), "error")
            return redirect(back)
        flash(t("Tipp gespeichert."), "ok")
        return redirect(back + "#m%d" % m.id)

    place_bot_tips()
    all_matches = Match.query.filter_by(competition_id=comp.id).order_by(Match.kickoff, Match.id).all()
    match_ids = [m.id for m in all_matches]
    mytips = {tp.match_id: tp for tp in (Tip.query.filter(Tip.player_id == me.id,
                                          Tip.match_id.in_(match_ids)).all() if match_ids else [])}
    groups = {}
    for m in all_matches:
        groups.setdefault(m.matchday, []).append(m)
    # Ganze Saison (z.B. 306 Bundesliga-Spiele) waere auf dem Handy eine
    # endlose Liste: standardmaessig nur den zuletzt gespielten und die
    # naechsten Spieltage zeigen, der Rest auf Klick. Sortiert nach dem
    # naechsten Anpfiff, damit sich verlegte Spiele nicht vordraengen.
    coming = list(dict.fromkeys(m.matchday for m in all_matches if not m.locked))[:TIPS_OPEN_DAYS]
    played = [m.matchday for m in all_matches if m.locked and m.matchday not in coming]
    # Nach einem Nachholspiel sind das zwei: dessen Spieltag und der letzte regulaere.
    regular = [md for md in groups if md in played]
    keep = coming + played[-1:] + regular[-1:]
    hidden = [md for md in groups if md not in keep] if request.args.get("alle") != "1" else []
    for md in hidden:
        del groups[md]
    shown = [m for ms in groups.values() for m in ms]
    stats = {m.id: match_stats(m, mytips.get(m.id)) for m in shown}
    return render_template("tips.html", groups=groups, mytips=mytips, stats=stats, now=now_local(),
                           hidden_days=len(hidden))


def _save_tip(me, m, home, away, risk):
    """Tipp anlegen oder aendern. Pro Spieltag gibt es einen Risiko-Tipp: Ein noch
    offener wandert auf dieses Spiel, ein schon angepfiffener bleibt, wo er ist."""
    tp = Tip.query.filter_by(player_id=me.id, match_id=m.id).first()
    if not tp:
        tp = Tip(player_id=me.id, match_id=m.id)
        db.session.add(tp)
    tp.home, tp.away, tp.is_risk = home, away, False
    if risk:
        others = (db.session.query(Tip, Match).join(Match, Match.id == Tip.match_id)
                  .filter(Tip.player_id == me.id, Tip.is_risk.is_(True),
                          Match.competition_id == m.competition_id, Match.matchday == m.matchday).all())
        if not any(om.locked for _, om in others):
            for other, _ in others:
                other.is_risk = False
            tp.is_risk = True
    db.session.commit()
    return tp


@public.route("/jokers", methods=["GET", "POST"])
@login_required
def jokers():
    comp = require_competition()
    if comp.simple_mode:
        return redirect(url_for("public.dashboard"))
    me = current_player()
    if request.method == "POST":
        jt = db.session.get(JokerType, int(request.form["joker_type_id"]))
        if not jt or not jt.active or jt.competition_id != comp.id:
            abort(404)
        with _write_lock:
            error = _play_joker(jt, comp, me, request.form)
        if error:
            flash(error, "error")
        else:
            flash(t("Joker '{n}' aktiviert.", n=jt.name), "ok")
        return redirect(url_for("public.jokers"))

    types = JokerType.query.filter_by(active=True, competition_id=comp.id).order_by(JokerType.id).all()
    used = {}
    for jp in JokerPlay.query.filter_by(player_id=me.id, competition_id=comp.id).all():
        used[jp.joker_type_id] = used.get(jp.joker_type_id, 0) + 1
    upcoming = [m for m in Match.query.filter_by(competition_id=comp.id).order_by(Match.kickoff).all()
                if not m.locked]
    opponents = _opponents(comp, me)
    return render_template("jokers.html", types=types, used=used, upcoming=upcoming,
                           matchdays=open_matchdays(comp), opponents=opponents,
                           myplays=JokerPlay.query.filter_by(player_id=me.id, competition_id=comp.id).all(),
                           jt_map={j.id: j for j in JokerType.query.filter_by(competition_id=comp.id).all()},
                           m_map={m.id: m for m in Match.query.filter_by(competition_id=comp.id).all()},
                           help=EFFECT_HELP)


# Joker, die sich auf ein einzelnes Spiel beziehen bzw. auf einen ganzen Spieltag.
MATCH_JOKERS = ("double", "allin")
MATCHDAY_JOKERS = ("triple", "shield", "lucky", "sabotage")


def _matchday_sort_key(md):
    return (0, int(md), "") if str(md).isdecimal() else (1, 0, str(md))


def open_matchdays(comp):
    """Spieltage, an denen noch kein Spiel angepfiffen ist. Nur dafuer
    lassen sich Spieltag-Joker einsetzen - sonst koennte man z.B. den
    Verdreifacher nachtraeglich auf seinen besten Spieltag legen."""
    started, all_days = set(), set()
    for m in Match.query.filter_by(competition_id=comp.id).all():
        all_days.add(m.matchday)
        if m.locked:
            started.add(m.matchday)
    return sorted(all_days - started, key=_matchday_sort_key)


def _opponents(comp, me):
    member_ids = [m.player_id for m in Membership.query.filter_by(competition_id=comp.id, plays=True).all()]
    if not member_ids:
        return []
    return Player.query.filter(Player.id.in_(member_ids), Player.id != me.id).all()


def _play_joker(jt, comp, me, form):
    """Joker einsetzen. Liefert eine Fehlermeldung oder None."""
    if not self_membership(me, comp):
        return t("Du spielst in diesem Turnier nicht mit.")
    if JokerPlay.query.filter_by(player_id=me.id, joker_type_id=jt.id).count() >= jt.max_per_player:
        return t("Joker '{n}' ist aufgebraucht.", n=jt.name)
    play = JokerPlay(competition_id=comp.id, player_id=me.id, joker_type_id=jt.id,
                     note=form.get("note", "")[:200])
    error = _apply_joker_target(play, jt, comp, me, form)
    if not error:
        db.session.add(play)
        db.session.commit()
    return error


def _apply_joker_target(play, jt, comp, me, form):
    """Prueft Ziel-Spiel/-Spieltag/-Person eines Joker-Einsatzes und setzt
    sie auf play. Liefert eine Fehlermeldung oder None."""
    eff = jt.auto_effect
    if eff in MATCH_JOKERS:
        mid = form.get("match_id", "")
        m = db.session.get(Match, int(mid)) if mid.isdecimal() else None
        if not m or m.competition_id != comp.id:
            return t("Bitte ein Spiel auswählen.")
        if m.locked:
            return t("Dieses Spiel hat schon begonnen – Joker nur vor Anpfiff.")
        if eff == "allin" and m.matchday not in open_matchdays(comp):
            return t("Dieser Spieltag hat schon begonnen – Joker nur für kommende Spieltage.")
        play.match_id, play.matchday = m.id, m.matchday
    elif eff in MATCHDAY_JOKERS:
        md = form.get("matchday", "")
        if md not in open_matchdays(comp):
            return t("Dieser Spieltag hat schon begonnen – Joker nur für kommende Spieltage.")
        play.matchday = md
        if eff == "sabotage":
            tid = form.get("target_player_id", "")
            if not tid.isdecimal() or int(tid) not in {o.id for o in _opponents(comp, me)}:
                return t("Bitte ein Ziel aus diesem Turnier auswählen.")
            play.target_player_id = int(tid)
        if eff == "triple":
            totals = {r["player"].id: r["total"] for r in compute_standings(comp)}
            ahead = sum(x > totals[me.id] for x in totals.values())
            behind = sum(x < totals[me.id] for x in totals.values())
            if not ahead or ahead < behind:
                return t("Der Comeback-Joker ist nur für die untere Tabellenhälfte.")
    return None


@public.route("/missions")
@login_required
def missions():
    comp = require_competition()
    if comp.simple_mode:
        return redirect(url_for("public.dashboard"))
    me = current_player()
    a = MissionAssignment.query.filter_by(competition_id=comp.id, player_id=me.id).first()
    mine = (db.session.get(Mission, a.mission_id), a) if a else None
    catalog = Mission.query.filter_by(active=True, competition_id=comp.id).order_by(Mission.id).all()
    return render_template("missions.html", mine=mine, catalog=catalog)


@public.route("/challenges")
@login_required
def challenges():
    comp = require_competition()
    if comp.simple_mode:
        return redirect(url_for("public.dashboard"))
    # Ausgeschaltete verschwinden, ausser sie zaehlen schon fuer jemanden.
    items = (Challenge.query.filter_by(competition_id=comp.id)
             .filter(db.or_(Challenge.active.is_(True), Challenge.winner_player_id.isnot(None)))
             .order_by(Challenge.id).all())
    return render_template("challenges.html", items=items,
                           pmap={p.id: p.name for p in Player.query.all()})


@public.route("/awards")
@login_required
def awards():
    comp = require_competition()
    if comp.simple_mode:
        return redirect(url_for("public.dashboard"))
    items = Award.query.filter_by(competition_id=comp.id).order_by(Award.id).all()
    return render_template("awards.html", items=items,
                           pmap={p.id: p.name for p in Player.query.all()})


@public.route("/passwort", methods=["GET", "POST"])
@login_required
def passwort():
    me = current_player()
    if request.method == "POST":
        cur = request.form.get("current", "")
        new = request.form.get("new", "")
        confirm = request.form.get("confirm", "")
        if not check_password_hash(me.pw_hash, cur):
            flash(t("Dein aktuelles Passwort stimmt nicht."), "error")
        elif len(new) < 6:
            flash(t("Das neue Passwort muss mindestens 6 Zeichen haben."), "error")
        elif new != confirm:
            flash(t("Die beiden neuen Passwörter stimmen nicht überein."), "error")
        else:
            me.pw_hash = generate_password_hash(new)
            db.session.commit()
            start_session(me)
            flash(t("Passwort geändert. ✓"), "ok")
            return redirect(url_for("public.passwort"))
    return render_template("passwort.html")


@public.route("/hilfe")
@login_required
def hilfe():
    comp = require_competition()
    jokers_list = JokerType.query.filter_by(active=True, competition_id=comp.id).order_by(JokerType.id).all()
    return render_template("hilfe.html", jokers=jokers_list, help=EFFECT_HELP)


@public.route("/lang/<code>")
def set_lang(code):
    if code in ("en", "de"):
        session["lang"] = code
    return redirect(request.referrer or url_for("public.dashboard"))
