# Dealer research, December 7–13, 2026

[Weekly tracking issue #26](https://github.com/simparya/ChinesePoker/issues/26)

## Previous cycle

Main is pinned at `de801ce44093973a700093636f9280865ac8f4e9` for the
December 7 baseline. PRs #16–24 merged the opt-in research cycle, advisory
promotion, shortlist comparisons and downside analysis, faster shortlist
construction, ambiguity fallback, documentation, and preregistration. Full
legal-set Monte Carlo remains the four-player champion. The guarded shortlist
is experimental. [Research operations](../agent-system/dealer-research.md)

The selector-only 96-candidate median fell from 67.9 ms to 22.1 ms across
12 configured-rule development deals, with identical ordered shortlists.
On a separate 24-deal development comparison, the fallback averaged −0.069
realized wins relative to the unguarded shortlist (95% interval −0.171 to
+0.032). One 12-deal smoke comparison with the full champion found zero
paired score difference. These workloads establish neither a strategy gain
nor readiness for promotion. [Shortlist handoff](pruning-reliability.md)

Registered execution merged in [PR #25](https://github.com/simparya/ChinesePoker/pull/25)
after the Monday audit. The durability fix passed mocked macOS sync tests on
Linux. Native macOS verification is pending. The independent evaluator owns
existing private registrations and must reconcile any prior trial before a new
final evaluation.

## Monday baseline

The optimizer already sums nine empirical, tie-inclusive win probabilities.
The hypothesis is that finite scenario samples can favor different legal
allocations, even at the same budget and opponent mixture. Two full searches
use the same dealer hand and legal layouts. They differ only in the
hypothetical sample. Both decisions are fixed before scoring against each
of the same realized opponent populations. A strict reversal means each sample
strictly prefers the layout it selected. The sampled per-row deltas help explain
the allocation change. They are measured on the selection samples.

```sh
python -m evaluation.research_experiments --resampling --deals 12 --budget 8 --seed 9182 --output w50-monday-stability.json
```

Both arms used the champion algorithm at the pinned revision, development seed
9182, and eight scenarios per decision. The configured rules allow duplicate
faces and equal adjacent row strengths and forbid five of a kind. The opponent
populations are reference (random, greedy, balanced), row-focused (front,
middle, balanced), and Monte Carlo (three Monte Carlo opponents with four
scenarios each).

The selected row strengths changed on **6 of 12** deals. **5 of 12** had a
strict reversal. The report averages populations within each deal before
computing the descriptive paired 95% interval. Mean realized wins were
5.389 for A and 5.528 for B out of nine, a paired difference of **+0.139**
(−0.490 to +0.768). A and B are arbitrary samples of the same policy.

| Comparison | Mean B − A, in row wins |
| --- | ---: |
| Reference opponents | 0.000 |
| Row-focused opponents | +0.250 |
| Monte Carlo opponents | +0.167 |
| Front | +0.444 |
| Middle | +0.028 |
| Back | −0.333 |

On deal 5, partitions 54283 and 16084 reversed sampled preference. The second
layout gained one front win and lost two back wins against the reference table.
Against the Monte Carlo table it gained two front and two middle wins and lost
one back win. The worst observed population result was −3 middle wins on deal 4
against Monte Carlo. The only duplicate-heavy deal had no score difference,
leaving that subgroup unresolved. All decisions scored as legal.

The diagnostic took 15.32 s and peaked at 168 MiB RSS on Linux with Python
3.12.14, NumPy 2.5.5, SciPy 1.18.1 and PyYAML 6.0.4. Optimizer-only p50/p95
times were 2.04/2.25 ms for A and 1.91/2.07 ms for B. Scenario generation and
layout enumeration are outside these optimizer-only measurements.

## Tuesday marginal row value

`--probe-budget` gives Monday's two fixed legal layouts a third, independent
sample from the same hypothetical opponent mixture. The probe scores both
layouts on every shared table and sums the three row deltas with equal weight.
Ties in a row still favor the dealer. A tradeoff counts as a gain when the
layout with more expected front and middle wins gains more there than it
gives up in the back. Either layout can make that tradeoff.

```sh
python -m evaluation.research_experiments --resampling --deals 12 --budget 8 --probe-budget 24 --seed 9182 --output w50-tuesday-row-value-9182.json
python -m evaluation.research_experiments --resampling --deals 12 --budget 8 --probe-budget 24 --seed 82001 --output w50-tuesday-row-value-82001.json
```

Both arms used the full legal-set champion at
`f9a464519eb85b1d7a5e7eeb1d26bb3df57d8b32`, with the same configured rules
and realized populations as Monday. Each run used 12 independent deals,
eight scenarios per layout decision and 24 separate probe tables per deal.
The overall probe interval uses one paired mean per deal. Per-deal intervals
describe uncertainty across that deal's hypothetical tables.

| Development seed | Front B − A | Middle B − A | Back B − A | Probe total B − A and 95% interval | Net gains / ties / losses in tradeoff cases |
| --- | ---: | ---: | ---: | --- | ---: |
| 9182 | +0.365 | +0.010 | −0.236 | +0.139 [−0.045, +0.323] | 2 / 0 / 0 |
| 82001 | +0.285 | −0.236 | −0.066 | −0.017 [−0.218, +0.184] | 2 / 0 / 1 |

On seed 9182, deal 5, layout B gained 0.750 front and 0.958 middle wins
while losing 0.958 back wins, for a net probe gain of 0.750. On seed 82001,
deal 11, layout B gained 1.083 front wins and lost 1.250 back wins, for a net
probe loss of 0.167. Its realized row-focused table lost three back wins.
The probe and realized statistics explain different parts of the comparison.

Realized A and B means were 5.389 and 5.528 on seed 9182
(paired 95% interval −0.490 to +0.768) and 5.667 and 5.583 on seed 82001
(−0.579 to +0.412). Tuesday's seed 9182 run reproduced Monday's layout
choices and realized scores. Both probe and realized intervals included zero
on both seeds. These runs establish examples of tradeoffs in both directions.
They leave general policy improvement unresolved.

The two diagnostic runs took 26.84 s and 26.59 s and peaked at approximately
168–169 MiB RSS in the same Python and dependency environment as Monday.
Timing includes probe generation and scoring.

## Wednesday opponent calibration

The current profiler multiplies independent front, middle and back category
likelihoods. The experimental fit counts joint triples and shrinks their
frequencies toward that same marginal product. With 48 calibration hands and
20 prior pseudo-hands per policy, the joint model weights the empirical
distribution at about 71% and the marginal product at 29%.
An unseen triple receives positive probability through the product.
Both methods score the same coarse observations. They start from uniform
label priors over random, greedy, balanced, front and middle policies.

```sh
python -m evaluation.opponent_calibration --calibration-hands 48 --validation-hands 48 --joint-prior-strength 20 --seed 9182 --output w50-wednesday-calibration-9182.json
python -m evaluation.opponent_calibration --calibration-hands 48 --validation-hands 48 --joint-prior-strength 20 --seed 82001 --output w50-wednesday-calibration-82001.json
```

The study uses the configured rules and policy implementations at the
`da8f8155ee74b52cf1b7ca0a22ad8bb3993c1e84` baseline. Each seed generated 48
calibration hands and 48 separate validation hands. Each of the five labels
played the same hand. Paired 95% intervals use one mean difference per
validation hand. Lower log loss and multiclass Brier scores are better.

| Development seed | Log loss, marginal → joint | Joint − marginal and 95% interval | Brier, marginal → joint | Joint − marginal and 95% interval |
| --- | ---: | --- | ---: | --- |
| 9182 | 0.918 → 0.942 | +0.024 [−0.051, +0.099] | 0.494 → 0.473 | −0.021 [−0.047, +0.005] |
| 82001 | 0.781 → 0.803 | +0.022 [−0.038, +0.083] | 0.437 → 0.438 | +0.001 [−0.028, +0.030] |

The joint fit improved middle-focused log loss on both seeds and raised
front-focused log loss on both. Overall log loss rose in each run. Every
interval included zero. The experiment supports keeping the marginal profiler
as the default and gives little basis to integrate this joint fit into dealer
decisions at the tested setting.

Each run took about 4.7–4.8 s, including 2.4 s for the combined fit, and peaked
at about 112 MiB RSS in Monday's Python and dependency environment.

## Thursday stratified opponent sampling

Monday's selection changed when the opponent simulations changed. Wednesday's
joint profiler raised average log loss on both development seeds. Thursday's
research challenger addresses one source of sampling variation by stratifying
the policy assignments used by full legal-set search.

```sh
python -m evaluation.stratified_sampling --deals 12 --budget 8 --seed 9182 --output w50-thursday-stratified-9182.json
python -m evaluation.stratified_sampling --deals 12 --budget 8 --seed 82001 --output w50-thursday-stratified-82001.json
```

The independent-draw baseline samples one policy per opponent seat. The
challenger uses one random offset to allocate counts near the intended
mixture, then shuffles those assignments across the simulated seats.
At eight tables with three seats each, the five equally weighted policies
have a target of 4.8 seats apiece. Stratification gives each policy four or
five seats and preserves the expected mix over draws.

Both arms use the champion optimizer and configured rules from
`20e03d1d60cabd8af7c4f502a1ade2552b45f0a8`. Each seed ran 12 deals with eight
hypothetical tables per arm. Both arms use identical hypothetical physical
cards and per-seat RNG seeds. The layouts are fixed before both are scored
against the same realized reference, row-focused and Monte Carlo opponents.
The realized interval averages the populations within each independent deal.

| Development seed | Mean absolute policy-count error, baseline → stratified | Realized row wins, baseline → stratified | Paired 95% interval for the row-win difference |
| --- | ---: | ---: | --- |
| 9182 | 1.627 → 0.320 | 5.833 → 5.861 | +0.028 [−0.033, +0.089] |
| 82001 | 1.687 → 0.320 | 5.583 → 5.611 | +0.028 [−0.371, +0.426] |

The candidate changed five and six layouts on the two seeds. Both intervals
included zero. On seed 82001, deal 11, the stratified layout lost two middle
comparisons against the row-focused population. Its dealer hand contained
two extra copies of identical faces. This is a concrete downside case for
Friday's stress test.

The two runs took about 13.6–13.8 s and peaked at approximately 159 MiB RSS
in Monday's Python and dependency environment. These are measurements of
the paired diagnostic.

## Friday stress test

`--stress` scores the same selected layouts against two additional opponent
populations, one with three front-focused opponents and one with three
middle-focused opponents. Both layouts are fixed before arranging the
realized opponents. The original populations and hypothetical mixture carry
over from Thursday. `--duplicate-heavy` draws whole tables until the
dealer's hand has at least two extra copies of identical faces. The report
records the number of draws and keeps the targeted cohort separate.

```sh
python -m evaluation.stratified_sampling --stress --deals 12 --budget 8 --seed 82001 --output w50-friday-natural-82001.json
python -m evaluation.stratified_sampling --stress --duplicate-heavy --deals 24 --budget 8 --seed 9182 --output w50-friday-duplicate-heavy-9182.json
```

Both arms use the full-search optimizer at
`bca77fc9bce77aed2daf96d7010f41e525dfe37a` with Thursday's rules and eight
hypothetical tables per deal. The natural replay uses Thursday's seed 82001.
The targeted seed 9182 retains 24 of 174 draws. Each paired interval uses
one mean per accepted deal across the five populations.

| Cohort | Realized row wins, IID → stratified | Paired difference and 95% interval | All-front difference | All-middle difference |
| --- | ---: | --- | ---: | ---: |
| Natural, 12 deals | 5.617 → 5.683 | +0.067 [−0.269, +0.402] | +0.333 | −0.083 |
| Duplicate-heavy, 24 deals | 6.483 → 6.392 | −0.092 [−0.200, +0.017] | −0.083 | −0.083 |

The natural replay reproduced the two-middle-comparison loss against the
row-focused population on deal 11. In the targeted cohort, three deals lost
rows after averaging across populations and zero gained. On deal 21 the
stratified layout lost all three front comparisons against the all-middle
population. The targeted cohort describes hands with repeated faces. The
results support keeping the IID baseline for play and retaining
stratification as a research candidate.

Optimizer p95 latency was 2.45 ms for IID and 2.35 ms for stratified on
the natural run, and 2.69 ms and 2.48 ms on the targeted run. These timings
cover layout optimization on prebuilt samples. Elapsed time and peak RSS
for the paired process were 13.88 s and 159 MiB for the natural run, and
26.99 s and 170 MiB for the targeted run, in Monday's environment.

## Saturday reproducibility and handoff decision

The frozen development reference is Friday's
`d8c375921e3be441ea6d9ba6367e33c6a7fd5d2a`. Run this check from the
repository root in Monday's environment to compare the current implementation
with both public stress reports.

```sh
python -m evaluation.replay_w50
```

Each JSON line gives the observed and reference SHA-256 digests plus the
fresh paired estimate. The digest covers the design, draw count, ordered
deals, policy counts, legal candidate counts, chosen partitions and realized
scores by population and row. It excludes timing, sampled expectations and
derived summaries. Compare the estimates separately with Friday's table.
A digest mismatch on either cohort returns exit code 1. Check dependency
versions, rules and the Friday replay commands before interpreting any drift.

**Keep the full-search IID champion.** Neither stress interval excludes
zero, duplicate-heavy results trend downward and Wednesday's joint model
raised log loss on both seeds. The natural replay reuses Thursday's deals.
Matching either digest supplies no independent evidence of a gain.

No W50 challenger qualifies for a private handoff. The stratified sampler
is a development diagnostic outside the registered benchmark's methods.
Before any future trial, the independent custodian must reconcile the
previous shortlist trial and preserve its registration, markers and report.
Its status remains unconfirmed here. A future eligible method needs its own
reviewed revision, fixed design and fresh preregistration under the existing
[research protocol](../agent-system/dealer-research.md).

## Sunday retrospective

**Retain the full-search IID champion.** More accurate opponent counts
did not establish higher realized wins. Archive the joint estimator and
stratified sampler as opt-in experiments. Neither qualifies for human
promotion review this week.

### Development results

Run the fixed stress replay with additional diagnostics.

```sh
python -m evaluation.replay_w50 --breakdown
```

The two JSON lines retain Saturday's digest checks. Each adds both arm
means, paired differences by row and population, and the mean after
omitting each deal in turn. Positive differences favor stratification.
Each row contributes up to three wins. Each opponent population contributes
a score out of nine. The columns show separate Friday cohorts and paired
95% intervals. The row estimates sum to the overall difference before rounding.

| Comparison | Natural, 12 deals | Duplicate-heavy, 24 deals |
| --- | ---: | ---: |
| Front | +0.233 [−0.161, +0.627] | −0.192 [−0.434, +0.050] |
| Middle | −0.167 [−0.619, +0.286] | +0.017 [−0.018, +0.051] |
| Back | 0 [0, 0] | +0.083 [−0.038, +0.205] |
| Reference | 0 [−0.271, +0.271] | −0.083 [−0.296, +0.129] |
| Row-focused | +0.083 [−0.489, +0.655] | −0.042 [−0.305, +0.222] |
| Monte Carlo | 0 [−0.469, +0.469] | −0.167 [−0.436, +0.102] |
| All-front | +0.333 [−0.231, +0.897] | −0.083 [−0.203, +0.036] |
| All-middle | −0.083 [−0.411, +0.244] | −0.083 [−0.359, +0.193] |

Removing natural deal 8 changes the mean from +0.067 to −0.018.
Removing deal 11 raises it to +0.182. The duplicate-heavy mean remains
negative for every single omission (−0.096 to −0.052). These ranges
describe sensitivity to individual deals. They provide no additional
independent observations. Friday's shared-process peak RSS also cannot
establish a per-strategy memory difference.

### Independent evidence and backlog

Independent QA reproduced the public results. No independent held-out
result is available for W50. The earlier shortlist trial still requires
custodian reconciliation. Leave its evidence intact.

Next week, test whether spending part of the same scenario budget on
an independent comparison of two finalist layouts reduces front-row
losses on duplicate-heavy hands. Compare against full-budget IID on
fresh public deals, record all nine comparisons and total latency, and
keep the natural cohort separate. Defer further joint-model tuning
until calibration improves on separate validation draws.

### Engineering record

[Issue #26](https://github.com/simparya/ChinesePoker/issues/26) tracks
all seven days, including Sunday's integration PR and final QA evidence.
Each of the six merged revisions passed its full suite, weekly QA, local
governance checks and independent review. The GitHub inline review
comments checked on Sunday showed no CodeRabbit findings for PRs #27–32.
External approval remains separate.

| Date | Change | PR | Commit | Tests passed |
| --- | --- | --- | --- | ---: |
| Dec 7 | Allocation instability | [#27](https://github.com/simparya/ChinesePoker/pull/27) | [ddae5f8](https://github.com/simparya/ChinesePoker/commit/ddae5f84f4a6c807b30744b44a5ea8367148248b) | 421 |
| Dec 8 | Independent probe | [#28](https://github.com/simparya/ChinesePoker/pull/28) | [723354c](https://github.com/simparya/ChinesePoker/commit/723354c71975515cdf83734d9b369a68f61f72cb) | 425 |
| Dec 9 | Joint calibration | [#29](https://github.com/simparya/ChinesePoker/pull/29) | [5c560f9](https://github.com/simparya/ChinesePoker/commit/5c560f9f709a9fe53fc71a02e6c758717ec29a38) | 464 |
| Dec 10 | Stratified sampling | [#30](https://github.com/simparya/ChinesePoker/pull/30) | [3a790ef](https://github.com/simparya/ChinesePoker/commit/3a790ef58c1ef8897d1a1597dad7a538e3e0de36) | 471 |
| Dec 11 | Stress cohorts | [#31](https://github.com/simparya/ChinesePoker/pull/31) | [d8c3759](https://github.com/simparya/ChinesePoker/commit/d8c375921e3be441ea6d9ba6367e33c6a7fd5d2a) | 474 |
| Dec 12 | Frozen replay | [#32](https://github.com/simparya/ChinesePoker/pull/32) | [07141f0](https://github.com/simparya/ChinesePoker/commit/07141f070e9fffcdd4998ff3e8a51131e884e8a7) | 479 |

## Weekly checkpoints

| Day | Deliverable |
| --- | --- |
| Mon 7 | Establish the development baseline and retain reproducible allocation tradeoffs. |
| Tue 8 | Estimate marginal differences between already-selected legal layouts on an independent sample. Check whether the observed row tradeoffs recur. |
| Wed 9 | Test joint row-category likelihood with shrinkage toward the profiler's current product of marginals. Choose a development baseline and assess calibration on separate simulated hands. |
| Thu 10 | Integrate one experimental challenger if the estimator or sampling change justifies it. Keep the unweighted objective and full-search champion. |
| Fri 11 | Check population downside, revealed-only strategy shifts, duplicate-heavy cases, latency and memory. |
| Sat 12 | Freeze a justified candidate and obtain independent QA. Reconcile the prior final evaluation with its custodian and prepare a private handoff if eligible. |
| Sun 13 | Record reproducible development and independent results, negative findings and human promotion eligibility. |

The scheduled weekly and daily workflows executed on December 6 Indianapolis
time. Their research planning and implementation jobs were skipped, so the
interactive tracking issue is the active record for this plan.
