# Milestone evidence and remaining research

## 1. Game engine

Implemented the 104-card physical deck, face-copy IDs, configurable unknown
conventions, exact labelled partitions, ranking cache and non-fouling checks.
Measured initial benchmark: **72,072 raw partitions**, **23,904 legal layouts**
for the seed-3 dealer hand. First enumeration took **0.2879 s**; repeating that
hand with warm cached subset rankings took **0.0054 s** on this cloud instance.
These are individual measurements, not universal timing promises.

Tests independently check partition uniqueness/card conservation, all 286 front
subsets with 252 middle choices each, all ranking categories, physical ties,
fouls and 400 single-deck ranking comparisons with the previous evaluator.

## 2. Baselines

Implemented random, greedy, balanced, front-focused, middle-focused and MC
opponents. The pilot includes homogeneous, mixed and shifted populations.
Held-out aggregate means: random dealer **1.7917**, greedy **4.1944**, balanced
**5.6250** row wins out of nine. See the report for uncertainty and population
breakdowns. Each comparison is paired on the same physical table.

## 3. Optimization

Implemented full legal-set Monte Carlo optimization using common scenarios and
sorted strength distributions, runner-ups, table-level uncertainty and optional
bounded adaptive sampling. Budget experiment uses **4/16/64** sampled tables and
**4 independent dealer hands**, with a second held-out scenario batch.

Observed held-out means: **6.1719 / 6.2422 / 6.2891** for these budgets. Same-sample
pruning regret was **0** on these four benchmark hands. Pruning was slower than
vectorized exhaustive evaluation here, so full evaluation remains the default.
This small benchmark cannot establish zero pruning regret generally.

Profiler experiments use **16 rounds each** in stationary and shifted conditions.
Observed adaptive-minus-fixed gains were **0.0625 / 0.1250** rows. These single
online sequences are descriptive; no iid CI or reliable adaptation claim is made.

## 4. Human interface

Streamlit supports manual placement, swaps, legality feedback, four difficulties,
hidden AI layouts until commit, all nine comparisons, and same-scenario
rules/optimizer comparison. Automated Streamlit tests and a real Chromium smoke
test completed a round. Human logs are local and excluded from research results.

## 5. Rule discovery

Generated **768 candidate-layout rows from 96 training hands**, with optimizer
recommendations, utility gaps and rule assumptions. Trained/exported **6 / 12 / 20**
conditional rules plus decision-list and hand-threshold baselines. Each rule
resolves actual physical cards deterministically from legal layouts.

**Unresolved ultimate requirement:** allocation recipes still enumerate legal
partitions. They are computationally interpretable and legal, but not established
as quick rules a human can execute without a program. Do not describe the final
manual competition deliverable as finished.

## 6. Validation

Pilot: **24 unseen dealer hands**, **6 populations**, **144 physical tables**,
**9 dealer policies**, **1,296 policy-table results**. The independent sample size
for aggregate CIs is **24**, not 1,296 and not the number of row comparisons.

Full optimizer: **5.7500** rows; simple and balanced trees: **5.6181**; advanced:
**5.5625**. Simple/full ratio: approximately **97.7%**. Simple's paired gap is
**0.1319 rows**, 95% CI **[0.0146, 0.2493]**. More rules did not improve this pilot.
No illegal layouts were observed; construction restricts choices to legal layouts.

The CSV audit independently recomputed every exported score, checked all physical
deals, checked 768 training layouts and optimizer recommendations, and verified
no train/test hand overlap. `outputs/results/audit.json` records the checks.

The original pilot measured policy decisions excluding shared layout enumeration;
benchmark enumeration costs are recorded separately. Current tournament code also
records enumeration and inclusive decision times for new runs.

Validation commands executed:

```sh
python -m pytest -q
python main.py train --train-deals 96 --budget 16 --seed 10413
python main.py evaluate --test-deals 24 --budget 16 --seed 10413
python main.py experiments --benchmark-deals 4 --adaptation-rounds 16 --seed 10413
python -m evaluation.audit
python main.py all --train-deals 8 --test-deals 2 --budget 2 --benchmark-deals 2 --adaptation-rounds 4 --seed 999 --output /tmp/poker-e2e
```

**25 tests passed** (16 new-system, 9 legacy). A report-formatting optional-dependency
failure occurred after the pilot tournament CSV was saved; report generation was
fixed to avoid that dependency and regenerated from those same completed results.
Separate end-to-end `all` smoke runs completed without that issue, including the
final CLI/audit integration with seed 1999 and two deals per split.

No large-scale confirmation is claimed. Use the larger README command with fresh
seeds before judging competition readiness, and simplify/manual-test the allocation
recipes before submitting a final human ruleset.
