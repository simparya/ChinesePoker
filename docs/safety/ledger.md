# Dealer safety development ledger

Start each session here. [Architecture and proposed invariants](architecture.md)

## Day 1 · December 14, 2026

Assessment and proposal merged in [PR #35](https://github.com/simparya/ChinesePoker/pull/35).
The lead architect is the sole editor of both safety documents. Defensive
engineering reviewed input, configuration, artifact and CI controls.
AI safety reviewed optimization and measurement. Game integrity reviewed
information boundaries and transitions. All three contributed independently
in read-only roles. Their recommendations are incorporated in the proposal.
Record final candidate SHA, reruns and review dispositions in the associated
PR so the commit need not contain its own hash.

Baseline main `e1ee4747c6c976cda09876f15c21875bcbab6633` includes both the
weekly retrospective and the table refresh. [Issue #26](https://github.com/simparya/ChinesePoker/issues/26)
tracks the preceding research cycle. Prior private evaluation status remains
with its custodian. No private inputs or promotion decisions are needed here.

### Test record

- `python -m pytest -q` passed 480 tests in 39.74 s on the unmodified baseline.
- `python -m pytest -q tests/test_qa_poker_invariants.py tests/test_two_deck_engine.py tests/test_optimization_system.py tests/test_public_validation.py`
  passed 29 tests. These cover exhaustive layout agreement, scoring and ties,
  simulation exclusions, seeded behavior, private validation and expiry.
- `python -m pip check` found no broken installed requirements.
  Bandit at medium severity and above across game, agents, public_web,
  chinese_poker, automation and evaluation reported no findings. Existing
  suppression warnings remain. Dependency consistency is distinct from
  advisory scanning.

### Development baseline

Python 3.12.14 on Linux x86-64, NumPy 2.5.5, SciPy 1.18.1 and PyYAML 6.0.4.
Use the pinned [rules](../../config/rules.yaml) and public seed 9182.
Generate 32 deals with four hypothetical tables per decision from the
default uniform five-policy mixture. Use the same realized cards across the
reference (random, greedy, balanced), row-focused (front, middle, balanced)
and three-Monte-Carlo populations. Opponent MC uses four tables.
Each interval uses 32 deal means with equal population weight and Student's
t, avoiding an assumption of 96 independent deals.

| Measure | Observed baseline |
| --- | --- |
| Mean sampled wins for chosen layout | 6.727 of 9, descriptive 95% interval 6.413–7.040 |
| Mean realized wins | 5.906 of 9, 95% interval 5.392–6.421 |
| Sample variance of realized deal means | 2.038 squared wins |
| Mean realized wins by population in the order above | 6.781, 5.750, 5.188 |
| Majority (at least five comparisons) | 82 of 96 tables, 85.4%, deal-level 95% interval 74.9–96.0% |
| Selected utility discrepancies in direct recount | 0 of 32 |
| Dealer layouts accepted by the existing scorer | 32 of 32 across all three populations |

The sample used for selection favors the chosen layout. Its mean cannot
establish future performance. These development estimates do not measure
the public three-comparison duel. Acceptance of generated layouts provides
no false-acceptance estimate for invalid inputs.

### Provisional performance budget

Two runs reproduced the scores and the ordered partition digest
`39c5c6c9b183365c4b865ca09327e45ea0cd5ae5d75cc3003adf9855d4393ecc`.
Decision p50/p95 was 13.16/14.77 ms and 12.84/14.54 ms. This includes
enumeration and selection with prebuilt scenarios. It excludes generation,
scoring, network and UI. Use the slower observed pair as initial investigation
thresholds on this machine. Repeat matched runs on the same host before
attributing a difference to checks. These are advisory, not live deadlines.
Target zero unexplained partition changes and zero paired loss on unchanged
valid inputs. Match the actual observations and policy stream when changing
randomness boundaries. Report separate end-to-end costs and paired intervals
before setting operational limits.

Save the example outside the checkout as `measure.py`. From the repository
root on the pinned baseline revision, run
`python - baseline.json < /path/to/measure.py` in Bash. Preserve the JSON
outside the checkout. On Day 7 adapt the decision call to the guarded path
and run `python - guarded.json --baseline /path/to/baseline.json < /path/to/measure.py`.
Use fresh output paths. This fixed development measurement has no live timeout.

Each file records the 32 deals in generation order with one score per
population in the listed column order. The case digest covers the full
ordered observations and realized tables, rules and population order.
The Day 1 replay produced case digest
`ce59753fdfb0480e20d700a6980a7e142f005168874ff735059c304516121603`.
Only pair matching cases. Average guarded minus baseline scores across
populations within each deal before computing the 95% interval.

```python
import argparse
import hashlib
import json
import time
from pathlib import Path
import numpy as np
from agents.orchestrator import Orchestrator
from evaluation.metrics import interval
from evaluation.research import POPULATIONS, cases, experiment_environment
from game.hand_ranking import load_rules, rank
from game.scoring import score_table

parser = argparse.ArgumentParser()
parser.add_argument('output', type=Path)
parser.add_argument('--baseline', type=Path)
args = parser.parse_args()
rules = load_rules()
observations, tables = cases(rules, 32, 4, 9182, lambda: None)
columns = list(POPULATIONS)
payload = json.dumps([rules.metadata(), columns, observations, tables],
                     sort_keys=True, separators=(',', ':'), allow_nan=False)
digest = hashlib.sha256(payload.encode()).hexdigest()
print('case digest', digest)
if args.baseline:
    baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
    if (baseline['run'] != 'baseline' or baseline['case_digest'] != digest
            or baseline['populations'] != columns):
        raise ValueError('Baseline run or cases do not match')
    prior = baseline['scores']
    if (len(prior) != len(tables) or any(len(row) != len(columns) for row in prior)
            or any(type(x) is not int or not 0 <= x <= 9 for row in prior for x in row)):
        raise ValueError('Invalid baseline scores')
agent = Orchestrator(rules)
times, expected, scores, ids = [], [], [], []
for (hand, sample, seed), (hands, populations) in zip(observations, tables, strict=True):
    sample = np.asarray(sample)
    start = time.perf_counter()
    d = agent.decide(tuple(hand), seed=seed, budget=len(sample), sampled=sample)
    times.append(1000 * (time.perf_counter() - start))
    ranks = [rank(row, rules) for row in d.layout]
    direct = sum(a >= int(b) for table in sample for opponent in table
                 for a, b in zip(ranks, opponent, strict=True)) / len(sample)
    if not np.isclose(d.expected_wins, direct, rtol=0, atol=1e-12):
        raise ValueError('Sampled utility mismatch')
    expected.append(direct)
    ids.append(int(d.partition_id))
    scores.append([score_table(hands, [d.layout, *populations[k]], rules)['dealer_wins']
                   for k in columns])
record = {'run': 'guarded' if args.baseline else 'baseline', 'case_digest': digest,
          'populations': columns, 'scores': scores}
with args.output.open('x', encoding='utf-8') as stream:
    json.dump(record, stream, allow_nan=False)
scores = np.array(scores)
if args.baseline:
    differences = (scores - prior).mean(axis=1)
    print('paired guarded minus baseline', differences.tolist(), interval(differences))
print(experiment_environment(), rules.metadata())
print('partition digest', hashlib.sha256(json.dumps(ids).encode()).hexdigest())
print('expected', interval(expected), 'realized', interval(scores.mean(axis=1)))
print('variance', scores.mean(axis=1).var(ddof=1), 'wins', (scores >= 5).sum(), scores.size)
print('majority', interval((scores >= 5).mean(axis=1)), 'means', list(POPULATIONS), scores.mean(axis=0))
print('ms p50/p95', np.percentile(times, [50, 95]))
```

## Day 2 · Input and state integrity

Merged in [PR #41](https://github.com/simparya/ChinesePoker/pull/41) on base
`58027b4e08c8a8c28871106c7c1d0fd6a447ccb1`. No known implementation
blocker. The baseline suite passed 485 tests. The first integrated check
of the three new suites plus public validation, public play and Streamlit
passed 107 tests. The development replay matched the Day 1 case and
partition digests and all 96 scores. See the Day 2 PR for final candidate
checks, timing comparisons and independent review dispositions.

| Owner | Changes and compatibility |
| --- | --- |
| Lead | Shared [round validation](../../game/inputs.py), physical IDs, explicit rule configuration, both apps and CLI integration. Flask accepts a JSON object on deal (empty selects Medium) and exactly token and rows on check or reveal. Guidance checks the player hand only. Full table checks apply at creation and scoring. Streamlit keeps the 2–512 range and uses browser-safe nonnegative integer seeds. |
| Defensive engineering | [Saved policy loader](../../agents/policy_artifact.py) checks all five local formats, training rules and features before inference. It limits each file to 64 KiB and enforces trainer limits of 39 tree nodes or seven list rules. Keep the model directory under trusted control. Schema checks cannot authenticate authorship. |
| Numerical engineering and lead | Validate finite mixtures, workload bounds and rank arrays before search. The core accepts 1–512 tables, 8–512 shortlist entries and at most 2,048 nested MC tables per seat, based on the app maximum at four inner tables. Explicit sample budgets must match. Rank checks cover category bounds and order, without establishing physical provenance of hypothetical ranks. |

## Day 3 · Independent decision checks

Merged in [PR #42](https://github.com/simparya/ChinesePoker/pull/42) on base
`654772a5f8fed84455493be8ab098e72f7239547`. The baseline passed 574 tests.
The lead owns the [guard](../../agents/decision_guard.py), shared
[dealer entry point](../../agents/live_dealer.py) and both app integrations.
Test engineering reproduced acceptance of a legal Expert layout with a
nonfinite estimate in both apps before integration. After integration the
[app tests](../../tests/test_live_decisions.py), [guard tests](../../tests/test_decision_guard.py)
and round input suite passed 68 tests. See the PR for final checks and reviews.

- **HARD** requires immutable 3/5/5 rows, the original physical cards and
  configured row legality for every level before issuing a token or replacing
  a practice round. Expert also checks partition IDs, workload, candidate
  bounds, row probabilities, totals, intervals and runner summaries. The
  optimizer returns one integer per simulated table for checking uncertainty. A
  rejection carries a bounded internal reason and a generic player message.
- **SOFT** leaves strategy, quality and efficiency to the existing policies.
  The guard must preserve valid decisions, including ties and both deck copies.
  Compare fixed development cases against Day 1 to detect false rejections.
- **MONITOR** identifies aggregate fields for later collection. No telemetry
  or new calls to hosted services are enabled.

## Day 4 · Information isolation and objective integrity

Merged in [PR #43](https://github.com/simparya/ChinesePoker/pull/43) on base `f8789eaaca3a61fdad33a3cb0cd4b43d1e750aaa`
passed 618 tests. The initial focused suites passed 106 tests. See the PR for
the final revision, replay, independent reviews and gate results.

The [live dealer](../../agents/live_dealer.py) receives immutable cards,
public rules, difficulty and budget. The referee keeps the other hands,
shuffle state, seed and token. Flask draws separate policy randomness.
Practice derives a repeatable decision stream from the sorted dealer hand
alone. The same practice seed still deals the same cards. Random policy
choices and initial player layouts may differ from older versions. This is
an interface boundary within trusted Python code, not process isolation.

[Sample verification](../../agents/reward.py) reranks selected and runner-up
cards against the hypothetical tables used in the search, including adaptive
batches. Each of three opponents contributes three comparisons. The live
Expert estimate remains a nine-comparison strategy heuristic even in a duel.
Only the three actual head-to-head comparisons count for the public result.

The [referee](../../game/objective.py) checks ownership, legality, ranks,
ties, comparison masks and totals before either app reveals cards or records
a result. It uses the engine's rank rules and an independent comparison and
aggregation path. An invalid attempt earns no score. A rejected submission
leaves the player free to retry. See [isolation and reveal tests](../../tests/test_information_boundary.py)
and [objective tests](../../tests/test_objective.py).

## Day 5 · Verified fallback and bounded execution

**Current milestone** — base `451950db0ecb225cbb2b0eb28613a5fdc6764c54`
passed 651 tests. The initial [reliability suite](../../tests/test_dealer_recovery.py)
passed 15 tests. The PR records final checks, independent reviews and timings.

The [live adapter](../../agents/live_dealer.py) discards a malformed layout,
policy execution failure or expired primary result. It allows one fresh,
deterministic balanced search on the original hand. The same physical card,
shape and rule checks run before the replacement can reach either app.
Both interfaces label recovered rounds. The practice log and authenticated
duel state retain a bounded reason. No raw policy exception goes to players.
Invalid configuration, cancellation, inconsistent rewards, exhausted time
and rejected recovery stop the deal. No research result uses this fallback.

On this host, using shuffle seeds starting at 84 and policy seeds at 10,
one cold Medium decision took 244 ms and ten warm decisions took 10–44 ms.
Five Expert decisions at four tables took 162–201 ms and three at sixteen
took 585–629 ms. These measurements include scenario generation.
Allow two seconds for setup and search, plus 250 ms per Expert table
(about five times the slowest observed per-table cost), and reserve up to
one second for a fresh balanced search. The public Expert uses four tables,
practice uses 2–512. Each search has at most 72,072 partitions, and each
simulated table uses three nonrecursive opponents under the live mixture.

The monotonic deadline is cooperative. The simulator checks between tables
and opponents, and the adapter checks before accepting results. A caller can
pass a cancellation event. A blocked native operation can still delay the
response. Process interruption and a browser cancel button are outside
this change. These budgets apply to live dealer decisions, excluding
subsequent player setup and offline comparisons.

**Next task** — Day 6, privacy-preserving aggregate monitoring and evaluation.

## Prioritized handoff

Days 6–7 await implementation and review.

| Milestone | Proposed owner and files | Acceptance evidence |
| --- | --- | --- |
| 2 · Input integrity | Defensive engineering, game validation module, rule and artifact loaders, both app entry points | Validate schema and work limits before policy calls. Test missing, non-finite, malformed and boundary inputs, both deck copies and alternative rule settings. Preserve compatible artifacts. |
| 3 · Decision enforcement | Guardrail engineering, shared policy adapter and both apps | All four levels pass the same legality gate. Independently labeled valid and invalid proposals test conservation, order and no state change on rejection. |
| 4 · Isolation and reward | Integrity and alignment, separate observation and scoring modules | Hold observation and private RNG fixed while varying hidden cards. Confirm no unauthorized reads or decisions changed. Verify ties, matrix, totals and atomic reveal for both modes. |
| 5 · Recovery and limits | Runtime engineering, adapter and scenario loop | Test policy exception, malformed response, cancellation, exhausted budget, invalid fallback and successful single recovery. |
| 6 · Monitoring and CI | Monitoring and automation, aggregate metrics, tests and existing workflows | Verify redaction, retention bounds and identical decisions with monitoring on/off. Run deterministic safety fixtures and matching performance comparisons. |
| 7 · Release review | Independent safety reviewer, final report and ledger | Compare original and protected paths, review every hard check, classify findings, rerun fixes and record unresolved risks before human review. |

Reuse [Python CI](../../.github/workflows/tests.yml) on 3.11 and 3.12,
[PR validation](../../.github/workflows/ai-pr-validation.yml) for coverage,
no skips and browser checks, and the [budget workflow](../../.github/workflows/ai-budget.yml)
for existing security scans. Follow the [QA gates](../qa/quality-gates.md).
No new permissions, paid calls or scheduling are required for this plan.

### Release measurements

Record counts and denominators by mode and version. Divide accepted invalid
proposals by labeled invalid proposals and rejected valid proposals by
labeled valid proposals. Include the invalid-layout subset separately.
Count unauthorized reads per isolation trial, hard failures per attempted
decision, inconsistent transitions per attempted transition, verified
fallback successes per recoverable failure, activations per decision and
passing safety tests per required test. Report absent denominators as
unmeasured. These dedicated rates, protected overhead and fallback reliability
remain unmeasured on Day 1.

Block release on any accepted invalid arrangement, unauthorized read,
unresolved hard violation, invalid fallback, missing mandatory evidence,
failed critical regression or unresolved Critical or High finding. Investigate
every false rejection and material slowdown. A clean sample cannot establish
universal safety. No automatic merge or promotion.
