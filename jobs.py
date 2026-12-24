# -*- coding: utf-8 -*-
"""
Hintergrund-Job: Bot-Tipps abgeben und Ergebnisse von OpenLigaDB holen.

Ein schlanker Daemon-Thread statt Cron oder Task-Queue - passt zum
Ein-Container-Prinzip. Laeuft im (einzigen) gunicorn-Worker; gestartet wird
er in app.py, ausser ORAKEL_JOBS=0 (Tests). Fehler werden geloggt, der
Thread laeuft weiter.
"""
import logging
import threading
import time

log = logging.getLogger("orakel.jobs")
if not log.handlers:  # eigene Ausgabe ins Container-Log, unabhaengig von gunicorn
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[%(asctime)s] [orakel-jobs] %(levelname)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False

INTERVAL_SECONDS = 300
_started = False
_lock = threading.Lock()


def run_once(now=None):
    """Ein Durchlauf (auch direkt aus Tests aufrufbar)."""
    from bots import place_bot_tips
    from competitions import active_competitions
    from feeds import sync_competition, sync_due

    done = {"bot_tips": place_bot_tips(now), "synced": []}
    for comp in active_competitions():
        if sync_due(comp, now):
            stats = sync_competition(comp)
            done["synced"].append((comp.name, comp.feed_status))
            if stats and (stats["results"] or stats["added"]):
                # Neue Ergebnisse koennen den Form-Bot beeinflussen - gleich nachziehen.
                done["bot_tips"] += place_bot_tips(now)
    return done


def _loop(app):
    time.sleep(20)  # App erst fertig starten lassen
    while True:
        try:
            with app.app_context():
                done = run_once()
            if done["bot_tips"] or done["synced"]:
                log.info("%s", done)
        except Exception:
            log.exception("Hintergrund-Job fehlgeschlagen")
        time.sleep(INTERVAL_SECONDS)


def start(app):
    global _started
    with _lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_loop, args=(app,), name="orakel-jobs", daemon=True).start()
