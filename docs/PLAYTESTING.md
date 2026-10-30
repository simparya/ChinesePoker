> Legacy single-deck interface. For the current 104-card four-player game, run
> `python -m streamlit run app.py` and follow the repository README.

# Play with friends and cross-check results

This repository includes its own browser playtest interface, using exactly the
same evaluator, scoring and trained model as the CSV experiments. This avoids
assuming another site's Chinese Poker variant matches the competition rules.
No third-party site or permitted bot API has been verified for this project.

## One human versus the saved model

From the repository root:

```sh
python -m chinese_poker.web --host 0.0.0.0 --port 8000
```

Open the server address in your browser and select **Deal 13 cards**. Only you
and one trained bot are in the game. You each receive 13 distinct cards from the
same shuffled deck; the remaining 26 are not used. Arrange back (5), middle (5),
front (3), maintaining back >= middle >= front, then select **Compare with bot**.
Illegal combinations are rejected without replacing your previous comparison.

The bot loads `artifacts/model.json` and selects from 64 legal candidates using
only its own cards. It commits before you submit and remains fixed for that deal.
The reveal shows both arrangements, their poker categories, each row's result,
and the total. Test scoring is +1 / 0 / -1 per row; there are no monetary payouts.
Four-player +3/+1/-1/-3 scoring remains in the simulation runner, not this test.

After revealing, change the dropdowns and select **Compare another arrangement**
to compare your alternative against the same bot. This makes controlled human
experiments possible but gives you knowledge unavailable in blind play. It does
not estimate a competitive win rate, adapt the bot to your choices or retrain the
model. Download each completed comparison JSON before replacing it to retain a
record. **Leave / new deal** starts over with new cards and a new bot decision.

Browser refresh restores your submitted layout. The current deal is kept in the
browser tab and expires on the server after two hours; server restarts lose it.
There is no account recovery or real-money handling. The previous multiplayer
room API remains for compatibility, but the website presents only the duel.

## Hosting for friends on different networks

Deploy the repository to a Python-capable host or small VM with this start command:

```sh
python -m chinese_poker.web --host 0.0.0.0 --port 8000
```

No pip install or build is needed. Run from the repository root with the included
`artifacts/model.json` and `chinese_poker/web.html`. Route the host's HTTPS frontend
to port 8000 and preserve the public Host header. `/health` returns JSON for checks.
Use **one process / one instance**: rooms are in memory and are not shared across
workers. GitHub Pages cannot run this Python backend; pushing the repository does
not deploy a playable site.

The included standard-library HTTP server is a private playtest prototype.
Use HTTPS and restrict access to your test group when hosting remotely. Public
production hosting needs an appropriate application server, request limits,
room persistence and authentication. This task does not create a hosting account,
open a public endpoint or deploy the service.

## External online platforms

Before integrating with another website, verify its actual 13-card variant,
row tie handling, foul rules, final payouts, and explicit support for automated
players through an API or sandbox. Human play availability alone does not establish
permission or technical support for a bot. The built-in room is the tested path
for this custom competition; no external platform integration is claimed.
