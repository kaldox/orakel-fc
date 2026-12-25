# -*- coding: utf-8 -*-
"""
Tests fuer die Joker-Regeln (nur vor Anpfiff bzw. fuer kommende Spieltage,
Comeback nur untere Tabellenhaelfte, Sabotage nur gegen Mitspielende), den
Risiko-Tipp und die Zeitzone der Tipp-Sperre.
"""
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from werkzeug.security import generate_password_hash

from extensions import db
from models import JokerPlay, JokerType, Match, Membership, Player, Tip, now_local
from routes import public
from routes.public import open_matchdays


def mkplayer(name, competition):
    p = Player(name=name, pw_hash=generate_password_hash("pw123456"))
    db.session.add(p)
    db.session.commit()
    db.session.add(Membership(player_id=p.id, competition_id=competition.id, plays=True))
    db.session.commit()
    return p


def mkmatch(competition, md, minutes, home="A", away="B", score=None):
    m = Match(competition_id=competition.id, matchday=md, stage="T", home=home, away=away,
              kickoff=now_local() + timedelta(minutes=minutes))
    if score:
        m.home_goals, m.away_goals = score
        m.finished = True
    db.session.add(m)
    db.session.commit()
    return m


def joker(competition, effect):
    return JokerType.query.filter_by(competition_id=competition.id, auto_effect=effect).first()


def login(client, name):
    client.post("/login", data={"name": name, "password": "pw123456"})
    return client


def test_offene_spieltage_numerisch_sortiert_und_ohne_angepfiffene(app, competition):
    mkmatch(competition, "1", -600)
    mkmatch(competition, "2", -10)      # laeuft gerade
    mkmatch(competition, "2", 300)
    for md in ("10", "3", "Finale", "²"):   # "²".isdigit() ist True, int("²") scheitert
        mkmatch(competition, md, 3000)
    assert open_matchdays(competition) == ["3", "10", "Finale", "²"]


def test_spieltag_joker_nicht_fuer_begonnenen_spieltag(app, client, competition):
    mkplayer("Anna", competition)
    mkmatch(competition, "1", -600, score=(1, 0))
    mkmatch(competition, "2", 600)
    login(client, "Anna")
    lucky = joker(competition, "lucky")
    client.post("/jokers", data={"joker_type_id": lucky.id, "matchday": "1"})
    assert JokerPlay.query.count() == 0
    client.post("/jokers", data={"joker_type_id": lucky.id, "matchday": "2"})
    assert JokerPlay.query.one().matchday == "2"


def test_spiel_joker_nicht_nach_anpfiff(app, client, competition):
    mkplayer("Anna", competition)
    past = mkmatch(competition, "1", -30)
    future = mkmatch(competition, "1", 600)
    login(client, "Anna")
    double = joker(competition, "double")
    client.post("/jokers", data={"joker_type_id": double.id, "match_id": past.id})
    assert JokerPlay.query.count() == 0
    client.post("/jokers", data={"joker_type_id": double.id, "match_id": future.id})
    assert JokerPlay.query.one().match_id == future.id


def test_all_in_nicht_fuer_begonnenen_spieltag(app, client, competition):
    """All-In verdreifacht den ganzen Tag. Waere er bis zum letzten Spiel offen,
    koennte man die schon sicheren Punkte des Spieltags verdreifachen."""
    mkplayer("Anna", competition)
    mkmatch(competition, "1", -600, score=(1, 0))
    late = mkmatch(competition, "1", 600, home="Spaetspiel")
    fresh = mkmatch(competition, "2", 3000, home="Naechstes")
    login(client, "Anna")
    allin = joker(competition, "allin")
    client.post("/jokers", data={"joker_type_id": allin.id, "match_id": late.id})
    assert JokerPlay.query.count() == 0
    html = client.get("/jokers").get_data(as_text=True)
    card = html.split('name="joker_type_id" value="%d"' % allin.id)[1].split("</form>")[0]
    assert "Naechstes" in card and "Spaetspiel" not in card
    client.post("/jokers", data={"joker_type_id": allin.id, "match_id": fresh.id})
    assert JokerPlay.query.one().match_id == fresh.id


def test_joker_nur_fuer_mitspielende(app, admin_login, competition):
    """Die Spielleitung sieht jedes Turnier, spielt aber nicht automatisch mit."""
    anna = mkplayer("Anna", competition)
    mkmatch(competition, "1", 600)
    data = {"joker_type_id": joker(competition, "sabotage").id, "matchday": "1", "target_player_id": anna.id}
    admin_login.post("/jokers", data=data)
    assert JokerPlay.query.count() == 0
    admin_login.post("/admin/solo", data={"action": "selfplay", "on": "1"})
    admin_login.post("/jokers", data=data)
    assert JokerPlay.query.count() == 1


def test_joker_limit_gilt_auch_bei_gleichzeitigen_anfragen(app, competition, monkeypatch):
    mkplayer("Anna", competition)
    mkmatch(competition, "1", 600)
    lucky = joker(competition, "lucky").id
    clients = [login(app.test_client(), "Anna") for _ in range(3)]
    check = public._apply_joker_target

    def slow_check(*args):       # haelt die Luecke zwischen Pruefen und Speichern offen
        time.sleep(0.2)
        return check(*args)
    monkeypatch.setattr(public, "_apply_joker_target", slow_check)
    threads = [threading.Thread(target=c.post, args=("/jokers",),
                                kwargs={"data": {"joker_type_id": lucky, "matchday": "1"}}) for c in clients]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert JokerPlay.query.count() == 1


def test_sabotage_nur_gegen_mitspielende(app, client, competition):
    mkplayer("Anna", competition)
    outsider = Player(name="Fremd", pw_hash="x")
    db.session.add(outsider)
    db.session.commit()
    mkmatch(competition, "1", 600)
    login(client, "Anna")
    sab = joker(competition, "sabotage")
    client.post("/jokers", data={"joker_type_id": sab.id, "matchday": "1", "target_player_id": outsider.id})
    assert JokerPlay.query.count() == 0


def test_comeback_joker_nur_untere_tabellenhaelfte(app, client, competition):
    anna, ben = mkplayer("Anna", competition), mkplayer("Ben", competition)
    played = mkmatch(competition, "1", -600, score=(2, 0))
    db.session.add_all([Tip(player_id=anna.id, match_id=played.id, home=2, away=0),
                        Tip(player_id=ben.id, match_id=played.id, home=0, away=2)])
    db.session.commit()
    mkmatch(competition, "2", 600)
    triple = joker(competition, "triple")

    login(client, "Anna")                       # Platz 1 von 2
    client.post("/jokers", data={"joker_type_id": triple.id, "matchday": "2"})
    assert JokerPlay.query.count() == 0
    client.get("/logout")
    login(client, "Ben")                        # Platz 2 von 2
    client.post("/jokers", data={"joker_type_id": triple.id, "matchday": "2"})
    assert JokerPlay.query.one().player_id == ben.id


def test_comeback_joker_bei_gleichstand(app, client, competition):
    """Vor dem ersten Ergebnis haben alle 0 Punkte, niemand steht unten. Fuehrt
    danach eine Person, stehen alle anderen unten, auch mit gleich vielen Punkten."""
    anna, *_ = [mkplayer(name, competition) for name in ("Anna", "Ben", "Cem", "Dora")]
    mkmatch(competition, "2", 600)
    login(client, "Ben")
    data = {"joker_type_id": joker(competition, "triple").id, "matchday": "2"}
    client.post("/jokers", data=data)
    assert JokerPlay.query.count() == 0

    played = mkmatch(competition, "1", -600, score=(2, 0))
    db.session.add(Tip(player_id=anna.id, match_id=played.id, home=2, away=0))
    db.session.commit()
    client.post("/jokers", data=data)
    assert JokerPlay.query.count() == 1


def test_risiko_tipp_bleibt_nach_anpfiff_stehen(app, client, competition):
    """Sonst liesse sich ein verlorener Risiko-Tipp (-4) nachtraeglich auf ein
    anderes Spiel des Spieltags verschieben."""
    anna = mkplayer("Anna", competition)
    friday = mkmatch(competition, "1", -600, score=(0, 2))
    sunday = mkmatch(competition, "1", 600)
    db.session.add(Tip(player_id=anna.id, match_id=friday.id, home=2, away=0, is_risk=True))
    db.session.commit()
    login(client, "Anna")
    page = client.post("/tips", data={"match_id": sunday.id, "home": 1, "away": 0, "risk": "on"},
                       follow_redirects=True).get_data(as_text=True)
    assert "Prediction saved without risk" in page
    tips = {tp.match_id: tp for tp in Tip.query.all()}
    assert tips[friday.id].is_risk
    assert (tips[sunday.id].home, tips[sunday.id].away, tips[sunday.id].is_risk) == (1, 0, False)


def test_fehler_beim_tippen_bleibt_sichtbar(app, client, competition):
    """Meldungen stehen oben auf der Seite. Nach einem Fehler darf sie nicht zum Spiel hinunterspringen."""
    mkplayer("Anna", competition)
    started, coming = mkmatch(competition, "1", -10), mkmatch(competition, "2", 600)
    login(client, "Anna")

    def target(match, home):
        return client.post("/tips", data={"match_id": match.id, "home": home, "away": 0}).headers["Location"]

    assert "#" not in target(started, 1) and "#" not in target(coming, "x")
    assert target(coming, 1).endswith("#m%d" % coming.id)


def test_risiko_tipp_vor_anpfiff_verschiebbar_und_je_spieltag_einer(app, client, competition, second_competition):
    anna = mkplayer("Anna", competition)
    first, second = mkmatch(competition, "1", 600), mkmatch(competition, "1", 700)
    next_day, elsewhere = mkmatch(competition, "2", 3000), mkmatch(second_competition, "1", 600)
    db.session.add_all([Tip(player_id=anna.id, match_id=m.id, home=1, away=0, is_risk=True)
                        for m in (first, next_day, elsewhere)])
    db.session.commit()
    login(client, "Anna")
    client.post("/tips", data={"match_id": second.id, "home": 1, "away": 0, "risk": "on"})
    assert {tp.match_id for tp in Tip.query.filter_by(is_risk=True)} == {second.id, next_day.id, elsewhere.id}


def test_now_local_ist_schweizer_zeit_unabhaengig_von_der_systemzeit():
    expected = datetime.now(ZoneInfo("Europe/Zurich")).replace(tzinfo=None)
    assert abs((now_local() - expected).total_seconds()) < 5


def test_tipp_sperre_greift_zum_anpfiff_in_ortszeit(app, competition):
    m = mkmatch(competition, "1", 1)
    assert not m.locked
    m.kickoff = now_local() - timedelta(seconds=1)
    assert m.locked


def test_mit_ergebnis_ist_ein_spiel_gesperrt(app, competition):
    """Ergebnis schon eingetragen, Anpfiff steht (falsch) noch in der Zukunft."""
    assert mkmatch(competition, "1", 600, score=(2, 1)).locked


def test_ein_risiko_tipp_auch_bei_gleichzeitigen_anfragen(app, competition, monkeypatch):
    anna = mkplayer("Anna", competition)
    matches = [mkmatch(competition, "1", 600 + i).id for i in range(3)]
    db.session.add_all([Tip(player_id=anna.id, match_id=mid, home=1, away=0) for mid in matches])
    db.session.commit()
    clients = [login(app.test_client(), "Anna") for _ in matches]
    commit = db.session.commit

    def slow_commit():           # haelt die Luecke zwischen Pruefen und Speichern offen
        time.sleep(0.2)
        commit()
    monkeypatch.setattr(db.session, "commit", slow_commit)
    threads = [threading.Thread(target=c.post, args=("/tips",),
                                kwargs={"data": {"match_id": mid, "home": 1, "away": 0, "risk": "on"}})
               for c, mid in zip(clients, matches)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert Tip.query.filter_by(is_risk=True).count() == 1
