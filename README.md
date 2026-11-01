# Chinese Poker: two-deck optimization and rule discovery

A Python 3.11+ research MVP for **one dealer versus three opponents**, using two
standard decks (104 physical cards). The dealer's objective is **row comparisons
won out of nine**, counting ties as wins. This supersedes the earlier single-deck,
placement-point baseline. The old `chinese_poker/`, `data/` and `artifacts/` folders
remain as clearly separate legacy experiments; do not use their scoring for this
competition.

## Human rules and company presentation

Start with [rules.md](rules.md) for six practical tips, a proposed 60-second
practice routine, a concrete safety fallback and an actual bot example.
[The company brief](docs/COMPANY_BRIEF.md) explains the algorithm, pilot results,
and the difference between a score ratio and a probability of winning. The
manual shortcut is not validated as equivalent to the saved computational policy.

## Install and play

```sh
git clone https://github.com/simparya/ChinesePoker.git
cd ChinesePoker
python -m venv .venv
```

Activate `.venv` (`.venv\Scripts\activate` on Windows, `source .venv/bin/activate`
on macOS/Linux), then:

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

To install only what is needed for gameplay with the supplied models, use
`python -m pip install -r requirements-play.txt` instead. Scikit-learn is needed
only for training new rules, not for loading or using the saved JSON policies.

If Windows reports `DLL load failed` / `Application Control` for a scikit-learn
module, update this repository and restart Streamlit: gameplay no longer imports
that package. For rule training, use an administrator-approved installation;
Python 3.12 is the tested runtime. Do not disable application-control policies.
The app now shows its heading and a loading indicator before importing numerical
libraries, and displays actionable startup errors if another package cannot load.

Streamlit prints the local address. Choose Easy, Medium, Hard, or Expert and start
a round. You receive 13 physical cards labelled with **copy A/B**. Manually assign
each card to front/middle/back or swap two cards' rows. Your initial layout is
random and legal. Submit to reveal the AI dealer and the two other simulated
players. The nine comparisons show dealer wins, opponent wins, and dealer-favored
ties. Start another round with a different seed for new cards.

Hard loads the supplied distilled JSON model; Expert enumerates every legal
layout and uses a configurable Monte Carlo budget. The paired comparison button
uses one dealer hand and shared scenarios for all three distilled policies and
the full optimizer. No hidden cards or AI arrangements appear before you commit.
Completed human rounds are logged locally to ignored `outputs/human_games/` and
are **not included in formal tournament statistics**.

## Rules that still need confirmation

Edit [config/rules.yaml](config/rules.yaml). Defaults are explicitly provisional:

- `five_of_a_kind: forbidden`: such rows are rejected. Set `highest` to rank it
  above a straight flush. This is a ranking convention, not a silent assumption.
- `duplicate_faces: allow`: identical rank/suit copies may occur in a row.
  `forbid_within_row` disallows that without confusing distinct physical cards.
- `equal_rows_legal: true`: back >= middle >= front. Set false for strict strength
  ordering. Cross-size comparisons use zero-padded kicker tuples.

The three-card front recognizes high card, pair and trips only. Suits never break
ties. Every deal uses 52 distinct IDs from the 104-card composition; each face has
exactly two copies. The remaining 52 physical cards are undealt. No royalties,
scoops, rank-position money payouts or invented foul scores are used. Fouled
layouts are rejected and their frequency is reported, rather than assigned an
unconfirmed reward. Changing rules requires retraining the distilled models.

## Reproduce the pilot

```sh
python -m pytest -q
python main.py train --train-deals 96 --budget 16 --seed 10413
python main.py evaluate --test-deals 24 --budget 16 --seed 10413
python main.py experiments --benchmark-deals 4 --adaptation-rounds 16 --seed 10413
```

Or run all stages with `python main.py all`. Output files are overwritten;
use `--output outputs/another_run` for separate experiments. `requirements-tested.txt`
records the top-level versions used here. Seeds and actual rules are stored with
every experiment. Runtime values naturally vary; utility/count results reproduce
with the same dependency versions, configuration and seeds.

Larger evaluation (potentially hours of CPU time):

```sh
python main.py all --train-deals 2000 --test-deals 1000 --budget 128 --opponent-budget 8 --benchmark-deals 50 --adaptation-rounds 200 --seed 20413 --output outputs/large
```

Do not tune on the included test seed and call it independent evidence. Use a new
seed after modifying a policy, and use independent adaptation-sequence replications
for statistical inference. To test alternative conventions, use `--rules path.yaml`
and a separate `--output` directory. The application uses `config/rules.yaml` and
`outputs/models/`; keep their settings consistent.

## Modules and six-agent architecture

| Module | Responsibility |
| --- | --- |
| `game/` | Physical cards, conditional hand ranking, legality, dealing, dealer-favored ties |
| `agents/exhaustive_searcher.py` | All 72,072 **labelled** front/middle/back partitions; repeated subset cache |
| `agents/tradeoff_evaluator.py` | Balanced/concentrated/row-focused scoring and diversity pruning |
| `agents/opponent_simulator.py` | Random, greedy, balanced, front, middle and budgeted MC opponents |
| `agents/opponent_profiler.py` | Smoothed policy mixture from permitted coarse observations |
| `agents/monte_carlo_optimizer.py` | Common-scenario expected row-win maximization and uncertainty |
| `agents/rule_distiller.py` | Three shallow trees, a greedy decision list and threshold baseline |
| `agents/orchestrator.py` | Central coordination without distributed or conversational agents |
| `training/` | Optimizer-labelled physical layouts, utilities, gaps and rule training |
| `evaluation/` | Paired tournaments, budget/pruning/adaptation experiments, intervals and reports |
| `app.py` | Four-player Streamlit human game and paired policy comparison |

Opponents see **only their own hand, public rules and their own random stream**.
MC opponents sample hypothetical unknown hands from the full deck excluding their
own hand, never the actual hidden dealer hand. Dealer scenarios exclude its known
13 cards and draw three hands without replacement from the remaining 91 cards.
The MC opponent's smaller budget is configurable with `--opponent-budget`.

The full optimizer evaluates all legal layouts using sorted row-strength empirical
CDFs, rather than a Python loop per layout/scenario. Candidate utilities use the
same sampled tables (common random numbers). Optional adaptive allocation adds
tables when the leading pair is close, up to an explicit maximum budget. Reported
within-decision confidence intervals are **selection-biased diagnostics**, not
out-of-sample guarantees for the selected maximum.

## Deliverables and interpretation

- `outputs/datasets/training.csv`: physical dealer hands, candidate layouts,
  optimizer choices, estimated utilities, utility gaps, features and assumptions.
- `outputs/datasets/testing.csv`: 144 held-out physical tables and opponent arrangements.
- `outputs/models/`: JSON decision trees/lists, without executable pickle files.
- `outputs/rules/simple_rules.md`: 6 conditional rules in this pilot.
- `outputs/rules/balanced_rules.md`: 12 rules.
- `outputs/rules/advanced_rules.md`: 20 rules.
- `outputs/results/tournament.csv`: held-out tables and all policies' actual outcomes.
- `outputs/results/summary.csv`: scores/rates, 95% CIs, paired MC gaps and timings.
- `outputs/results/policy_comparison.csv`: overall comparisons and ratios to MC.
- `outputs/results/hand_categories.csv`: duplicate-heavy and other subgroup results.
- `outputs/results/report.md`, `diagnostics.md`, `performance.png`: measured findings.
- `outputs/results/audit.json`: independently checked exports and held-out split.
- `docs/MILESTONES.md`: milestone evidence and unresolved manual-rule objective.
- `outputs/results/optimization_benchmark.csv`: budgets 4/16/64 and pruning regret.
- `outputs/results/adaptation.csv`: stationary/shifted policy-mixture diagnostics.

Training and test dealer hands are explicitly disjoint. Every policy sees the
same held-out table for each round/population, and the optimizer never sees those
actual evaluation layouts when deciding. The six populations include random,
greedy, balanced, MC, mixed and an unseen MC/middle-heavy shift. MC opponents are
held out from the rule-generation population. Overall intervals cluster all
population configurations by dealt round; individual rows are not independent
samples. Per-population intervals use dealt tables. The probability of >=5 wins
is secondary; average wins out of nine is primary.

The printed rules specify deterministic **actual-card selection**, including tie
resolution, and always select a legal layout when one exists under the rules.
However, their allocation recipes still search the legal partition set. They are
compact computational policies, **not yet validated fast unaided human rules**.
The final competition objective of a simple manual policy performing nearly as
well as the optimizer is therefore still a research question, not a completed
claim. The included pilot is small and cannot establish broad superiority,
optimality, or reliable adaptation. See the actual held-out report before judging
how close the distilled policies perform.

## Which combinations appeared in dealer wins?

Run `python -m evaluation.winning_patterns` to extract rounds with at least 5/9
row wins. See [the winning-pattern analysis](outputs/results/dealer_winning_analysis.md),
`dealer_winning_rounds.csv`, `dealer_combination_summary.csv` and
`dealer_win_summary.csv` in `outputs/results/`. Results separate policies and
include both winning frequency and all uses, including losses. Repeated layouts
across populations are not independent dealer hands; the most frequent winning
pattern is not a proven winning rule.

## Starting-hand patterns and decision analysis

Run `python -m evaluation.starting_hand_analysis` to connect the original 13-card
rank groups (pairs, trips, singletons, high cards, suit counts and straight windows)
to the final arrangements and outcomes. The
[starting-hand analysis](outputs/results/dealer_starting_hand_analysis.md)
ranks all observed structures and every final category combination with a win,
with support counts and five real paired-table examples. CSVs separate test
results from training-only five-pair examples. The report distinguishes original
optimizer estimates, learned-tree traces and retrospective outcome comparisons;
it does not invent rejected-candidate scores that were never logged.

## Tests and legacy interface

Tests cover exact enumeration with no duplicates/omissions, physical composition,
all poker categories, five-of-a-kind settings, duplicate and equal-row settings,
dealer ties, foul rejection, scenario reproducibility/leakage, pruning regret,
profiling smoothing, rule legality, and complete Streamlit rounds.

The previous `python -m chinese_poker.web` interface remains a **legacy single-deck
one-on-one diagnostic**. Start `streamlit run app.py` for the current two-deck,
four-player competition environment. GitHub Pages cannot host this Python backend;
a Python-capable host is needed for sharing. Use a private HTTPS deployment for
human testing; no public deployment or real-money system is provided.

## Public Vercel game

The current two-deck engine also has a stateless Flask interface in `public_web/`.
`pyproject.toml` explicitly selects `public_web.server:app`; do not use the legacy
`chinese_poker.web:Handler` entry point. This interface supports one human against
the dealer head-to-head, all four difficulty levels, card swaps, foul validation,
and both hands revealed. The public game deals 26 cards and scores only three
matching rows, with ties awarded to the dealer. Expert uses a fixed four-table scenario budget.

Set `POKER_ROUND_KEY` to a Fernet key in the hosting environment (keep it secret),
then deploy this repository to the existing Vercel Python project. For local play,
install `public_web/requirements.txt` and run `flask --app public_web.server run`.
The key can be generated with `cryptography.fernet.Fernet.generate_key()`.
Encrypted round tokens expire after two hours and work across instances. There
is no public leaderboard or permanent game storage; repeated submissions do not
create records. The Streamlit app remains available with its original command.

For a public link, disable Vercel Authentication protection on production. Keep
preview protection enabled if desired. Game tests: `pytest tests/test_public_web.py`.
