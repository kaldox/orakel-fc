# ORAKEL FC

A self-hosted football prediction game for your group of friends: Bundesliga, Champions League, World Cup, Euro or a league of your own. The app fetches the schedule and the results itself. If you play alone, you compete against computer opponents.

[![CI](https://github.com/kaldox/orakel-fc/actions/workflows/ci.yml/badge.svg)](https://github.com/kaldox/orakel-fc/actions/workflows/ci.yml)

[Deutsch](README.md) · English

![Standings after 14 matchdays with seven players and two computer opponents](docs/screenshots/tabelle-en.png)

| Predict | Jokers | Computer opponents |
|:---:|:---:|:---:|
| <img src="docs/screenshots/tippen-en.png" width="250" alt="Prediction page with recent form, a suggestion and the group's predictions"> | <img src="docs/screenshots/joker-en.png" width="250" alt="Choosing and playing a joker"> | <img src="docs/screenshots/solo-en.png" width="250" alt="Choosing computer opponents in the admin area"> |

## Features

- **Predictions until kick-off**, then they lock. One risk pick per matchday: double points or minus 4.
- **Automatic schedule and results** from [OpenLigaDB](https://www.openligadb.de), usually shortly after the final whistle. The app never overwrites a result you entered by hand.
- **Computer opponents** that predict by form, always a home win, always a draw, or at random.
- **Info for every match**: form of both teams, head-to-head record, the group's predictions and a suggestion.
- **Jokers, secret missions, challenges, awards and chaos events.** You can edit and add to all of them in the browser. One switch hides these extras and leaves a classic prediction game.
- **Several tournaments at once**, each with its own standings. Everyone needs only one login.
- **English and German**, for phone and desktop. The built-in jokers, missions and awards are in German; you can rename them in the browser.

The app is built with Flask and SQLite and runs in one container. A Raspberry Pi is enough for a group of 5 to 15 people.

## Installation

You need Docker with Compose.

```bash
git clone https://github.com/kaldox/orakel-fc.git
cd orakel-fc
cp .env.example .env
nano .env                      # set SECRET_KEY and ADMIN_PASSWORD
docker network create proxy    # first time only
docker compose up -d --build
```

`openssl rand -hex 32` generates a `SECRET_KEY`. The `proxy` network connects the app to a reverse proxy. It has to exist even if you don't use one, otherwise Compose won't start.

The app then runs at `http://127.0.0.1:8090` and is only reachable on the server itself. To try it on your home network, put `ORAKEL_BIND=8096` into `.env`, run `docker compose up -d` again and open `http://<server-ip>:8096`.

Kick-off times and the prediction lock follow Central European Time. Set `APP_TIMEZONE` in `.env` for a different time zone.

## First steps

1. Sign in with `admin` and your `ADMIN_PASSWORD`.
2. **Admin → Matches & results**: pick a competition and click "Save & sync now".
3. **Admin → Players**: create an account for each person.
4. Playing alone? Click "Play myself" in the admin area and choose computer opponents.

During the season you hand out secret missions under **Assign missions**, enter the winners of challenges and awards in the respective catalog, and book everything else with a reason under **Point adjustments**. You add more tournaments under **Tournaments**. Once a second one is active, a switcher appears at the top.

## Scoring

| Prediction | Points |
|---|---|
| Correct tendency (win, draw, loss) | 3 |
| Correct goal difference | 5 |
| Exact result | 8 |
| Knockout match with correct tendency | +2 |
| "Surprise" (flagged by the admin) with correct tendency | +3 |
| Risk pick | ×2 or −4 |

Points from jokers, missions, challenges and adjustments are added on top. Awards are honorary titles without points. The score after extra time counts, a penalty shoot-out does not. Players with equal points share a rank.

<details>
<summary>Effects for your own jokers</summary>

When you create a joker in the catalog, you pick one of these effects. The app calculates it for you. The doubler can be played until its match kicks off, all-in and the matchday jokers only before the first kick-off of that matchday.

| Effect | What it does |
|---|---|
| Doubler | doubles the points of one chosen match |
| Comeback | triples a matchday, only for the lower half of the standings |
| All-in | correct tendency in the chosen match: points of the day ×3, otherwise 0 |
| Lucky joker | turns 0 points on a matchday into 3 |
| Sabotage | halves another player's points for one matchday |
| Shield | makes a matchday immune to sabotage |
| Swap | your worst matchday counts like the group's average |
| Manual | no automation, book the points under **Point adjustments** |

</details>

## Competitions

Bundesliga, 2. Bundesliga, 3. Liga, DFB-Pokal and Champions League are available from a list. For anything else enter the [OpenLigaDB shortcut](https://api.openligadb.de/getavailableleagues), for example `uel2026` for the Europa League or `uecl2026` for the Conference League. A tournament belongs to one competition in one season. For the next season, add a new one.

If a competition is missing there, paste the schedule as JSON under **Matches & results**:

```json
[
  {"home": "Mexico", "away": "Poland", "kickoff": "2026-06-11T18:00", "matchday": "1", "stage": "Group A"}
]
```

`home`, `away` and `kickoff` are required, `matchday`, `stage` and `knockout` are optional. For World Cups and Euros, `import_helper.py` creates the file from [openfootball](https://github.com/openfootball) data, with kick-off times in Swiss time. For a different time zone, put `APP_TIMEZONE=Europe/London`, for example, in front of the command.

```bash
python3 import_helper.py --list
python3 import_helper.py --competition euro2028 --no-translate
```

## Running it on the internet

Only behind a reverse proxy with HTTPS, and with `COOKIE_SECURE=1` in `.env`. The [wiki](https://github.com/kaldox/orakel-fc/wiki) covers HTTPS and backups in English. The full [operations guide](BETRIEB.md) is in German. For nginx directly on the server there is [orakel-fc.nginx.conf](orakel-fc.nginx.conf).

All data lives in `data/orakel.db` and survives an update:

```bash
git pull
docker compose up -d --build
```

The [changelog](CHANGELOG.md) (in German) lists what changed.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python3 -m pytest
SECRET_KEY=dev python3 app.py    # http://127.0.0.1:8090, login admin / admin
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request. Please report security issues privately, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
