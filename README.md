# Chinese Poker

Arrange 13 cards into three poker hands and play against a computer dealer.
The two practice apps use **two decks** and award tied rows to the dealer.
The same engine powers a research pipeline for comparing strategies on identical deals.
Play and evaluation run locally without an OpenAI API key.

| Goal | Where to start | How to read the score |
| --- | --- | --- |
| Practice against one dealer | [Triple-Down Poker · Flask](#head-to-head-with-flask) | Win at least two of three rows to win the round. |
| Inspect a four-player table | [Streamlit](#four-player-practice-with-streamlit) | The dealer plays you and two bots for nine row comparisons. |
| Check the published results | [Audit the pilot](#audit-the-pilot) | Compare mean dealer wins out of nine across nine policies. |
| Train or compare dealers | [Training](#train-and-evaluate) · [Research](#dealer-research) | Estimate score differences on matched deals. |

The [legacy single-deck game](#legacy-single-deck-game) has separate rules, data and scoring.

## Setup

Use Python 3.12. Run the commands from the repository root and install the
dependencies for the section you choose. Both apps include ready-to-use policies.

```sh
git clone https://github.com/simparya/ChinesePoker.git
cd ChinesePoker
python -m venv .venv
source .venv/bin/activate
```

In Windows PowerShell, skip the `source` line. After creating `.venv`, use
`.\.venv\Scripts\python.exe` in place of `python` in every command below.
For example, run `.\.venv\Scripts\python.exe -m pip install -r requirements-play.txt`.
This works without running an activation script.

## Four-player practice with Streamlit

```sh
python -m pip install -r requirements-play.txt
python -m streamlit run app.py
```

Open the URL printed by Streamlit. Choose the dealer level and round seed, then
select **Start game / new round**. Swap cards or assign them to rows. Submit a
legal layout to see all four hands and the dealer’s nine results. Change the
seed for a different deal.

Download the completed round as JSON. [The app](app.py) also appends completed
rounds to `outputs/human_games/games.jsonl`. These practice logs contain revealed
hands and stay separate from tournament data.

**Run paired policy comparison** scores three saved trees and the full optimizer
on fresh hypothetical tables using the same dealer hand. Those estimates can
differ from the score you just saw against the actual players.

## Head-to-head with Flask

Install the browser game dependencies and generate a local key for round tokens.

```sh
python -m pip install -r public_web/requirements.txt
export POKER_ROUND_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
python -m flask --app public_web.server run
```

In PowerShell, replace the `export` line with the following command.

```powershell
$env:POKER_ROUND_KEY = .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Open [localhost:5000](http://127.0.0.1:5000). Select **Deal hand**, tap two cards
to swap them, then use **Check layout** to validate your rows while the dealer’s
cards stay hidden. **Reveal hands** shows the result, row explanations and a JSON
download. **Compare dealers** groups revealed rounds by level and lists balanced
fallback rounds separately. Refreshing clears the hand and session totals.

<details>
<summary>Flask API and deployment</summary>

[The server](public_web/server.py) serves the [browser client](public_web/index.html)
at `/`. Use `GET /health` for a process check. Test `POST /api/new` with JSON
`{}` to verify that a round can start. It defaults to Medium and accepts an
optional `difficulty`.

For `POST /api/validate` and `POST /api/submit`, send `token` and `rows`.
Convert the returned card objects into arrays of physical IDs in front, middle,
back order. The encrypted token expires after two hours. It can be replayed
within that window. Keep `POKER_ROUND_KEY` secret and stable across instances.
Changing it invalidates existing rounds. [Vercel](pyproject.toml) uses
`public_web.server:app`.

</details>

## Two-deck rules and dealer levels

Each of the 52 faces has two distinct physical copies, A and B. Use each of
your 13 cards exactly once. The **front** takes three cards and supports high
card, pair and trips. The **middle** and **back** take five each. Arrange them
so **back ≥ middle ≥ front**. Suits have equal rank.

The [default rules](config/rules.yaml) are provisional. They allow equal row
strengths and both copies of a face in one row, and forbid five of a kind.
The alternate settings are `equal_rows_legal: false`, `duplicate_faces: forbid_within_row`
and `five_of_a_kind: highest`. Saved policies must match the active rules.
See the [playbook](rules.md) and [worked hands](QUICK_RULES.md).

| Level | How the dealer chooses |
| --- | --- |
| Easy | Samples a random legal layout. |
| Medium | Uses the balanced heuristic. |
| Hard | Applies the saved [balanced decision tree](outputs/models/balanced.json). |
| Expert | Scores every legal layout against hypothetical opponents. Flask uses four tables. Streamlit defaults to 16 and accepts 2–512. |

The [live dealer](agents/live_dealer.py) receives its own cards and public
settings. It checks the chosen layout before committing it and independently
recounts Expert’s sampled score. Some failures allow one verified balanced
fallback. If the app cannot obtain a valid decision within its limits, it
rejects the round. See the [safety checks and measurements](docs/safety/ledger.md).

## Audit the pilot

Verify the committed [datasets](outputs/datasets/) and [tournament](outputs/results/tournament.csv)
without training or simulating new hands.

```sh
python -m pip install -r requirements.txt
python -m evaluation.audit --output outputs
```

The [audit](evaluation/audit.py) checks for shared training and test hands by
physical ID, regardless of card order. It matches every policy to the recorded
table for its deal and population, verifies legal layouts, and recomputes row
wins, totals, the five-win flag and the foul flag. A successful run writes
[`results/audit.json`](outputs/results/audit.json) under the output directory.
Check the command’s exit status. A previous audit file can survive a failed rerun.

The [pilot report](outputs/results/report.md) covers **96 training hands** and
**24 independent test deals**. Six opponent populations per deal give 144 tables
and nine policies per table give 1,296 scored records. Overall confidence
intervals use the 24 deals as the independent observations.

For example, Monte Carlo averaged **5.75** rows won out of nine and the balanced
heuristic averaged **5.625**. The [summary](outputs/results/summary.csv) reports
`paired_gap_vs_mc` as Monte Carlo minus the policy, so the balanced gap is
+0.125 rows. The probability of winning at least five rows is a separate metric.
This small pilot cannot establish which policy will win on future deals.

## Train and evaluate

Install `requirements.txt` as above. Choose a fresh output directory because
[`main.py`](main.py) defaults to the tracked `outputs/` directory. This small
run checks that training, evaluation and reporting work together.

```sh
python main.py train --train-deals 4 --budget 2 --output ../poker-demo
python main.py evaluate --test-deals 2 --budget 2 --opponent-budget 2 --output ../poker-demo
```

Open `../poker-demo/results/report.md`. With two test deals, expect 12 tables
and 108 policy records. Use this run to check the pipeline only.

| Command | Inputs and outputs |
| --- | --- |
| `train` | Generates optimizer labels, fits five policies, and writes datasets, JSON models and readable rules. |
| `evaluate` | Loads the same training directory, runs the paired tournament and audits exports before generating the report. |
| `experiments` | Uses an existing training directory for budget, pruning and opponent adaptation diagnostics. |
| `all` | Runs all three stages. Defaults include 96 training deals, 24 test deals and a scenario budget of 16. |

Use `python main.py --help` for seeds, budgets and alternate rule files.
Keep the same `--rules` and `--output` across stages. Training elsewhere leaves
the apps’ [bundled models](outputs/models/) unchanged. See the [distilled rules](outputs/rules/)
and [pilot diagnostics](outputs/results/diagnostics.md).

## Dealer research

**Development.** Full legal-set Monte Carlo is the reference dealer. The
[experimental shortlist](agents/research_candidate.py) can recheck close
decisions against the full legal set. To compare shortlist sizes on shared
samples and inspect realized gains or losses, choose a new report path.

```sh
python -m evaluation.research_experiments --deals 2 --budget 4 --seed 9182 --shortlist-sizes 32 96 --downside --max-seconds 45 --output ../shortlist.json
```

Use `--resampling` in a separate run without shortlist options to measure
sensitivity to independent scenario draws. See the [development findings](docs/research/adaptive-dealer-2026-w50.md).

**Held-out review.** The [referee](evaluation/research.py) compares pinned Git
revisions on matched deals under the champion’s rules. Its paired gain is
**challenger minus champion**. Each registered population has equal weight.
The [promotion reviewer](automation/research_promotion.py) and report recovery
check that the gain agrees with both the population average and the difference
between policy means. Keep the full precision of the original report.

Follow the [registration instructions](docs/research/pruning-reliability.md)
and [review guide](docs/agent-system/dealer-research.md) on Linux or macOS.
Promotion review requires at least 30 independent held-out deals, a private
seed, independent QA and a durable ledger. A completed trial submitted for
review consumes its holdout identity even when rejected. An eligible verdict
leaves deployment to a human reviewer. Smoke runs and the public pilot cannot
qualify a challenger.

## Development and automation

Use Python 3.12 and Node.js 22 for local checks. Read [AGENTS.md](AGENTS.md)
and the [QA gates](docs/qa/quality-gates.md) before contributing.

```sh
python -m pip install -r requirements.txt -r requirements-dev.txt -r automation/security-requirements.txt
python -I -m ruff check --config pyproject.toml .
python -I -m mypy --config-file pyproject.toml
python -m pytest -q
python -m automation.qa_gate --mode weekly
```

[Regression CI](.github/workflows/tests.yml) runs on Python 3.11 and 3.12.
[PR checks](.github/workflows/ai-pr-validation.yml) include Ruff, mypy
(currently scoped to `game/cards.py`), coverage and browser interactions.
[Governance](.github/workflows/governance.yml) checks workflow pins,
documentation links and change limits.

The [daily](.github/workflows/ai-daily-maintenance.yml) and
[weekly](.github/workflows/ai-weekly-development.yml) workflows share a
[budget controller](.github/workflows/ai-budget.yml). Automation and hosted
research default to off. Set `AI_MAX_AGENT_CALLS=0` to prevent OpenAI calls.
Dry runs can still incur charges. Keep hosted research disabled pending
[preflight isolation and recovery work](https://github.com/simparya/ChinesePoker/issues/47).
Review the [setup guide](docs/agent-system/setup.md) and
[cost controls](docs/agent-system/cost-saving.md) before enabling automation.

## Legacy single-deck game

Run `python -m chinese_poker.web` and open [localhost:8000](http://127.0.0.1:8000).
The [legacy duel](docs/PLAYTESTING.md) uses a [placement model](artifacts/model.json)
and awards +1, 0 or −1 per row for a win, tie or loss. Its separate
[four-player simulator](chinese_poker/run.py) uses placement points.
