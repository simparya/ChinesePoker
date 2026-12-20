# Chinese Poker

Chinese Poker includes two practice apps, a research engine for arranging 13 cards
from two physical decks, and a separate legacy single-deck simulator. The current
research benchmark measures how many matching rows the dealer wins out of nine
against three opponents. Tied rows count for the dealer.

| I want to… | Start here |
| --- | --- |
| Play the four-player practice game | [Streamlit app](#four-player-practice-with-streamlit) |
| Play one-on-one in a browser | [Triple-Down Poker](#head-to-head-with-flask) |
| Train policies and reproduce the tournament | [Training and evaluation](#training-and-evaluation) |
| Compare experimental dealer decisions | [Dealer research](#dealer-research) |
| Run tests or configure repository automation | [Development and automation](#development-and-automation) |

## Install

Use Python 3.12 for the examples below. Run commands from the repository root.

```sh
git clone https://github.com/simparya/ChinesePoker.git
cd ChinesePoker
python -m venv .venv
```

On macOS or Linux, activate the environment with `source .venv/bin/activate`.
On Windows, PowerShell users can substitute `.\.venv\Scripts\python.exe` for
`python` in the commands below and run the environment's interpreter directly.

## Play

### Four-player practice with Streamlit

```sh
python -m pip install -r requirements-play.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit. Choose a difficulty, set a seed, and
start a round. You play alongside two simulated opponents against the dealer.
Edit or swap cards in your initial legal arrangement, then submit to reveal all
four hands and the nine dealer-versus-opponent comparisons. Change the seed to
deal different cards.

After reveal, download the completed round as JSON or compare the three supplied
rule trees with full Monte Carlo search on shared hypothetical scenarios.
Completed practice rounds are also appended to
`outputs/human_games/games.jsonl`. Tournament results come from the separate
evaluation pipeline.

### Head-to-head with Flask

The [Triple-Down Poker browser game](public_web/index.html) deals two 13-card
hands from the same 104-card deck. It scores three matching rows and awards ties
to the dealer. The browser shows live row categories, arrangement validation,
undo and reset, and explanations and a JSON download after reveal.
The session scorecard tracks rounds won, average rows won out of three, and
wins by row across all dealer levels. Expand **Compare dealers** to see your
round record and average rows won against each dealer. Balanced fallback rounds
appear separately from the requested level. Only revealed hands count. Clear stats
keeps your current hand. Refreshing the page clears both the hand and totals.

```sh
python -m pip install -r public_web/requirements.txt
export POKER_ROUND_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
python -m flask --app public_web.server run
```

In PowerShell, set the key with
`$env:POKER_ROUND_KEY = .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
and start Flask with that interpreter from the same shell. Open
`http://127.0.0.1:5000`.

[The Flask server](public_web/server.py) exposes `GET /health`, `POST /api/new`,
`POST /api/validate` and `POST /api/submit`. Clients pass the round token and
the player's physical card IDs when validating or submitting. The server uses
a Fernet-encrypted token that expires after two hours, so instances share the
same `POKER_ROUND_KEY` to accept each other's rounds. Set that key as a secret
environment variable when deploying. The [Vercel configuration](pyproject.toml)
targets `public_web.server:app`.

Both apps offer Easy (random legal layout), Medium (balanced heuristic), Hard
(the saved balanced JSON tree), and Expert (full legal-set Monte Carlo). Expert
uses a configurable budget in Streamlit and four hypothetical tables in Flask.

### Legacy single-deck playtest

```sh
python -m chinese_poker.web
```

Open `http://127.0.0.1:8000` for the legacy duel with the saved
[placement model](artifacts/model.json). It uses one deck and scores each row
with +1, 0, or −1. The [legacy simulation runner](chinese_poker/run.py) also
uses placement-point scoring for four-player simulations. Its datasets live
in [data/](data/). See the [legacy playtesting guide](docs/PLAYTESTING.md).

## Two-deck rules

Each face has two physical copies, A and B. A four-player table deals 52 distinct
physical cards, 13 per player. The remaining cards stay undealt. A legal
arrangement uses every card once in front (3), middle (5), and back (5).
The front supports high card, one pair, and three of a kind. Suits carry equal
rank. An invalid arrangement is rejected before scoring.

The apps, training CLI, and development diagnostic read
[`config/rules.yaml`](config/rules.yaml) by default. These are the committed
provisional settings.

| Setting | Default | Effect |
| --- | --- | --- |
| `five_of_a_kind` | `forbidden` | Rejects a five-of-a-kind row. Set `highest` to rank it above all straight flushes, including a royal flush. |
| `duplicate_faces` | `allow` | Permits both physical copies of a face in a row. Set `forbid_within_row` to require distinct faces within each row. |
| `equal_rows_legal` | `true` | Allows back ≥ middle ≥ front. Set `false` to require strict ordering. |

Retrain the distilled models under the matching rules before using them with
a changed configuration. For human practice, see the [playbook](rules.md)
and [worked hand examples](QUICK_RULES.md).

## Training and evaluation

```sh
python -m pip install -r requirements.txt
python main.py all --output outputs/reproduction
```

[`main.py`](main.py) supports `train`, `evaluate`, `experiments`, and `all`.
The `all` command generates optimizer-labeled data, distills JSON policies,
runs a paired held-out tournament, and benchmarks simulation budgets, pruning,
and opponent profiling. Run `evaluate` or `experiments` with the output
directory of an existing matching training run. The default output directory
is `outputs`. Use `--output` for separate runs and `--rules` for alternate
conventions. Use `python main.py --help` for seed, deal count, and budget options.
[`requirements-tested.txt`](requirements-tested.txt) lists tested top-level
dependency versions.

The full optimizer scores every legal 3–5–5 arrangement against sampled tables.
Scenarios exclude the dealer's known cards and use hypothetical opponents.
Evaluation pairs each policy on the same actual table, with dealer hands
disjoint from training. The primary metric is mean dealer rows won out of nine.
The chance of at least five wins is a separate metric. Overall intervals use
the deal as the independent unit across opponent populations.

- [Pilot results](outputs/results/report.md) record seeds, rules, scores, and
  experimental limits. The pilot used 24 independent test deals across six
  populations. Its estimates describe that sample.
- [Saved datasets](outputs/datasets/), [JSON policies](outputs/models/), and
  [distilled rules](outputs/rules/) contain the tables and policies used in the pilot.
- [Winning layouts](outputs/results/dealer_winning_analysis.md) and
  [starting hands](outputs/results/dealer_starting_hand_analysis.md) summarize
  patterns in the results. Regenerate them with
  `python -m evaluation.winning_patterns` and
  `python -m evaluation.starting_hand_analysis`.
- [Milestones and open questions](docs/MILESTONES.md) cover the evidence for
  the learned policies and the proposed human shortcut. The
  [project brief](docs/COMPANY_BRIEF.md) summarizes the research for a general audience.

## Dealer research

Use the [development diagnostic](evaluation/research_experiments.py) to compare
full search and shortlist variants under the same seeded deals and scenarios.

```sh
python -m evaluation.research_experiments --deals 8 --budget 8 --seed 9182 --shortlist-sizes 16 32 64 96 --downside --output shortlist-downside.json
```

Choose a fresh output path. `--fallback` enables an experimental recheck of the
full legal set when the shortlist leaders are close. `--downside` compares both
shortlist policies and reports realized row-win deltas by opponent population,
row, and duplicate-face group. Sampled regret measures decisions on hypothetical
tables. Realized deltas measure results against the paired actual tables.

[`evaluation.research`](evaluation/research.py) compares pinned champion and
challenger commits with matched scenarios under the champion commit’s rules.
Run the referee on Linux or macOS. Use smoke runs to validate wiring and a
separate preregistered held-out design for promotion. The
[promotion reviewer](automation/research_promotion.py) prints an advisory
verdict and saves the held-out evaluation identity. See the
[dealer research guide](docs/agent-system/dealer-research.md) for exact commands,
the experimental entry point, and the review criteria.

## Development and automation

| Path | What lives there |
| --- | --- |
| [game/](game/) | Card IDs, dealing, ranking, legal partition enumeration, and scoring |
| [agents/](agents/) | Numerical strategies, scenario sampling, opponent profiling, and policy distillation |
| [training/](training/) and [evaluation/](evaluation/) | Dataset generation, training, paired tournaments, analysis, and experimental benchmarks |
| [app.py](app.py) and [public_web/](public_web/) | Four-player Streamlit practice and two-deck Flask duels |
| [chinese_poker/](chinese_poker/) | Legacy single-deck engine, experiments, and playtest server |
| [automation/](automation/) and [.github/workflows/](.github/workflows/) | QA gates, governance, GitHub integration, scheduled maintenance, and opt-in research |
| [tests/](tests/) and [docs/](docs/) | Regression tests, Node.js browser interaction tests, and operational guides |

From the repository root, run Ruff across the repository and mypy on
`game/cards.py`, then run the full Python suite and supplemental QA checks.
Install Node.js 22 for the browser checks.

```sh
python -m pip install -r requirements.txt -r requirements-dev.txt -r automation/security-requirements.txt
python -I -m ruff check --config pyproject.toml .
python -I -m mypy --config-file pyproject.toml
python -m pytest -q
python -m automation.qa_gate --mode weekly
```

GitHub Actions runs the [Python regression matrix](.github/workflows/tests.yml)
on Python 3.11 and 3.12. [PR quality checks](.github/workflows/ai-pr-validation.yml)
and [governance](.github/workflows/governance.yml) cover browser behavior,
formatting, workflow pins, documentation links, and change limits.
See [AGENTS.md](AGENTS.md) and the [QA gates](docs/qa/quality-gates.md) before
contributing.

When enabled, [daily maintenance](.github/workflows/ai-daily-maintenance.yml) is
scheduled for 8 a.m. Indianapolis time, and
[weekly development](.github/workflows/ai-weekly-development.yml) for 10 a.m.
Sunday Indianapolis time. The workflows share a budgeted pipeline and run
deterministic checks before eligible model calls. Scheduled automation and dealer
research are opt-in. Set `AI_MAX_AGENT_CALLS=0` for checks with zero OpenAI
calls. Dry run controls GitHub writes. Eligible model calls can still incur
charges in dry run.

See the [cost controls](docs/agent-system/cost-saving.md),
[staged setup](docs/agent-system/setup.md), and
[research activation guide](docs/agent-system/dealer-research.md) for the
GitHub settings and review process. Reviewers approve and merge changes through
GitHub. Generated automation reports and checkpoints are stored as
[Actions artifacts](reports/README.md).
