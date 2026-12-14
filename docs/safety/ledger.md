# Dealer safety development ledger

Start each session here. [Architecture and proposed invariants](architecture.md)

## Day 1 · December 14, 2026

**Current milestone:** assessment and proposal prepared for independent review.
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

## Prioritized handoff

**Next task:** Day 2. No implementation blocker identified. Confirm the
merged base and assign one writer per file before edits. Each row below
is pending implementation, testing and independent review.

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
