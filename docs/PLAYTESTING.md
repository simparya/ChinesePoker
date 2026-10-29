# Play with friends and cross-check results

This repository includes its own browser playtest interface, using exactly the
same evaluator, scoring and trained model as the CSV experiments. This avoids
assuming another site's Chinese Poker variant matches the competition rules.
No third-party site or permitted bot API has been verified for this project.

## Two friends and two bots

From the repository root:

```sh
python -m chinese_poker.web --host 0.0.0.0 --port 8000
```

On your own machine, open the server's address in a browser on port 8000.
Your friend can use that machine's LAN address on the same network. Allow the
port through the local firewall if necessary. Select two human players and
create a deal. Share the displayed room code; your friend enters it to join.
Choose a row for every card and lock the arrangement. The server rejects fouls.
Both players lock before any opponent hands are revealed. Results show each
row's points, combined score, final place and simulated reward.

Choose one human to play against three bots, or up to four humans.
The bots use the same learned model and candidate budget as the simulator.
After finishing, download the deal JSON for cross-checking. It contains the
revealed arrangements and scores, without seat access tokens. Select Leave /
new deal to play again. Leaving abandons that seat; create a new room if needed.

Each room is a single deal, expires after two hours, and lives only in server
memory. Restarting loses rooms. Keep your seat in its original browser tab;
there is no account or seat-recovery system. There is no real-money handling.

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
