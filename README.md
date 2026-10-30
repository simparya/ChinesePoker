# Chinese Poker dealer optimizer & rule discovery

A Python system for the two-deck (104 card), four-player Chinese Poker competition. It does five things:

- simulates the game;
- searches every dealer arrangement exhaustively;
- optimizes the dealer with Monte Carlo simulation against a range of opponent policies;
- **distils the optimizer into short human-readable rulesets**, then validates them on held-out tables and against unseen opponents;
- lets you play against the dealer in Streamlit.

**Research question:** can a compact ruleset come close to an exhaustive-search, Monte Carlo-optimized dealer?
**Answer on held-out tables:** yes.

| Dealer | Instruction lines | Mean rows won / 9 (avg of 12 opponent configs) | Avg regret vs optimizer |
|---|---|---|---|
| Monte Carlo optimizer | – (≈7–25 ms/decision) | 5.552 | 0 |
| **Advanced rules** | 25 | 5.537 | 0.015 |
| **Balanced rules** | 15 | 5.494 | 0.058 |
| **Simple rules** | 9 | 5.457 | 0.095 |
| Pure IF-THEN list | 9 | 5.385 | 0.166 |
| Balanced heuristic | – | 5.054 | 0.497 |
| Greedy back-first | – | 4.099 | 1.453 |

The table is 4,000 test tables, seed 7001, with paired 95% CIs per config; see `outputs/results/REPORT.md`. Among the four held-out opponent configs, the Simple rules' regret is 0.048–0.102 rows/table.

The rules are in `outputs/rules/{simple,balanced,advanced}_rules.md`. Each is executed exactly as printed, from the matching `.json`.

## Setup

```bash
brew install python@3.12            # any Python >= 3.11
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q                 # 61 tests
```

## Reproduce everything (≈10 minutes on 10 cores)

```bash
python main.py pools                               # cache opponent pools (60k arranged hands per policy)
python main.py benchmark
python main.py tournament --tables 2000 --seed 1   # baselines vs MC optimizer
python main.py exp-b --tables 3000                 # Experiment B: simulation budget
python main.py pruning --hands 300                 # Agent 2 shortlist pruning regret
python main.py exp-c --tables 3000                 # Experiment C: robustness / overfitting
python main.py exp-d                               # Experiment D: opponent adaptation
python main.py gen-data --split train --hands 12000
python main.py gen-data --split val --hands 4000
python main.py train-rules                         # Experiment E: complexity sweep, writes rulesets
python main.py evaluate --tables 4000              # legality sweep + held-out tournament + REPORT.md
streamlit run app.py                               # play
```

Results go to `outputs/results/` (CSV, a `.meta.json` with the rule config per experiment, plots and `REPORT.md`).

## Rule assumptions (`config/rules.yaml`)

Confirmed rules:
- two decks;
- 4 players × 13 cards;
- rows of 3/5/5;
- the dealer wins ties;
- the objective is rows won out of 9;
- no royalties.

Unconfirmed conventions are configurable, and every output records them plus a short hash:
- five-of-a-kind ranking (default: above straight flush);
- the wheel straight;
- whether a single-suit row with two identical cards counts as a flush (default: yes);
- whether equal-strength rows foul (default: no).

Pools, datasets and rulesets are keyed by the rules hash. A ruleset refuses to load under a different config.

## Architecture

| Module | Role |
|---|---|
| `game/` | Cards (id = copy·52 + rank·4 + suit, so the two copies are distinct physical cards), deck dealing with a physical-validity check, a table-driven vectorised evaluator (3- and 5-card strengths on one integer scale), layouts, scoring, environment |
| `agents/exhaustive_searcher.py` (Agent 1) | Static table of all 72,072 partitions. Per hand: 286 + 1,287 subset evaluations, then gathers and a foul mask. **0.27 ms/hand** |
| `agents/tradeoff_evaluator.py` (Agent 2) | Five allocation profiles plus a diversity-aware shortlist. Pruning regret ≈ 1e-5 rows with ~14 candidates |
| `agents/opponent_simulator.py` (Agent 3) | Policies: random, greedy, balanced (maximin), front, middle, MC opponent. Held out: noisy-balanced, pair-front, shifted-MC. Plus cached pools of policy-arranged hands. Each policy sees only its own hand |
| `agents/opponent_profiler.py` (Agent 4) | Per-seat Bayesian policy mixture with eps-smoothing, Dirichlet shrinkage, forgetting and a floor. Supports full-hand and feature-only modes |
| `agents/monte_carlo_optimizer.py` (Agent 5) | See below |
| `agents/rule_distiller.py` (Agent 6) | Recipes, decision lists, scored rulesets, JSON/Markdown export |
| `training/` | Optimizer-labelled dataset; learners (greedy decision list, cost-sensitive tree, hand-engineered rules, scored recipes); complexity-tier selection on validation data |
| `evaluation/` | Paired tournaments, table-level CIs, experiments B–D, final validation, report |
| `app.py` | Streamlit game: Easy / Medium / Hard (ruleset) / Expert (MC) dealer, plus comparison mode |

### How the optimizer is fast and exact

By linearity of expectation, `Q(a) = Σ_seats Σ_rows P(opp_row ≤ dealer_row(a))`. This means only each opponent seat's *marginal* row-strength distribution is needed.

- Those distributions come from cached pools of random hands, each arranged by the opponent policy.
- They are conditioned on the dealer's cards with **exact importance weights** for two-deck card removal: `w = Π C(2−d, o) / C(2, o)`.
- Every legal layout is then scored against the same weighted scenarios (common random numbers) with three `searchsorted` calls.
- Pool mode agrees with literal re-dealing (checked in `tests/test_agents.py`).
- Uncertainty is reported as the SE of Q and the paired SE between the best layout and the runner-up. Adaptive allocation doubles the scenarios when the top two are within 2 SE.

### What the rules look like

A *recipe* is a lexicographic preference, e.g. `BcFcMc|FMB`:
1. the strongest back hand type;
2. then the front hand type;
3. then the middle hand type;
4. then the front's ranks and kickers, then the middle's, then the back's.

Recipes only ever choose among legal arrangements, so every ruleset is legal by construction. A sweep of 120,000 hands (including duplicate-heavy ones) produced 0 illegal layouts.

The selected rulesets work like this:
1. Build the 2–6 recipe candidates.
2. Score each one with a short point table: one `a + b × rank` line per row and hand type.
3. Play the highest-scoring candidate.

Pure IF-THEN decision lists were also learned, and are kept as `ifthen_rules.md`. Hand features can't reliably predict the best recipe, though: if the best of the same recipes were picked per hand (an oracle), regret would be 0.0135, but the learned IF-THEN list reaches only 0.19. Comparing candidates with points closes most of that gap.

## Deviations and limitations

- **Simple ruleset size.** The Simple ruleset has 9 instruction lines (3 recipes + 6 table lines), slightly above the "roughly 5–8" target. Its 8-line variant had about 50% more validation regret (0.162 vs 0.107).
- **Order of work.** Milestone 5 (rule discovery) was implemented before Milestone 4 (UI), because the UI's Hard mode needs the rules.
- **What "optimal" means here.** The optimizer is optimal only relative to its opponent model (a uniform mixture of the 6 training policies) and its Monte Carlo estimates. On one held-out config the Advanced rules beat it by 0.032 rows (CI excludes 0).
- **Synthetic opponents.** Opponents are synthetic policies. Real competitors may differ, so use Experiment D's adaptive profiling, or retrain with logged real layouts.
- **Human games.** Games played in the app are logged to `outputs/results/human_games.jsonl` and are not part of any statistic.
