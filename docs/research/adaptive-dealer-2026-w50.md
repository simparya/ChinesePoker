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

Registered execution is still open in [PR #25](https://github.com/simparya/ChinesePoker/pull/25).
Its recovery-metrics finding is addressed by the current head. The
[macOS power-loss durability finding](https://github.com/simparya/ChinesePoker/pull/25#discussion_r4813440439)
remains for that PR, and its Vercel status is failing. No final result was
verified. The independent evaluator owns existing private registrations and
must reconcile any prior trial before a new final evaluation.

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
