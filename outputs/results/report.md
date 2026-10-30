# Two-deck Chinese Poker MVP validation

## Scope and assumptions

```json
{
  "training": {
    "seed": 10413,
    "training_deals": 96,
    "budget": 16,
    "rules": {
      "five_of_a_kind": "forbidden",
      "duplicate_faces": "allow",
      "equal_rows_legal": true
    },
    "mixture": {
      "random": 0.2,
      "greedy": 0.2,
      "balanced": 0.2,
      "front": 0.2,
      "middle": 0.2
    },
    "seconds": 58.71169422800085
  },
  "evaluation_seed": 110413,
  "test_deals": 24,
  "budget": 16,
  "opponent_mc_budget": 4,
  "rules": {
    "five_of_a_kind": "forbidden",
    "duplicate_faces": "allow",
    "equal_rows_legal": true
  },
  "versions": {
    "numpy": "2.3.5",
    "pandas": "2.2.3",
    "scipy": "1.17.0",
    "scikit-learn": "1.8.0"
  },
  "timing_note": "Pilot decision times exclude shared enumeration; see optimization_benchmark.csv for measured enumeration costs."
}
```

This report contains measured results, not a claim of optimality. The Monte Carlo dealer searches every legal physical partition on a finite scenario sample. It is not a proven optimal policy against unknown opponents.
All policy comparisons use identical held-out dealer and opponent hands/layouts within each population. Training hands are excluded explicitly. Optimization scenarios are freshly sampled and do not include evaluation outcomes.
Intervals use dealt rounds as the independent sampling unit. Results across populations in the same round are averaged before computing the overall interval. Student-t intervals can be unreliable with small samples; this run is an MVP pilot, not competition certification.

## Held-out policy comparison

```text
        policy  mean_rows_won  ci95_low  ci95_high  relative_to_mc  paired_gap_vs_mc  mean_decision_seconds  illegal_rate
        random         1.7917    1.4418     2.1416          0.3116            3.9583                 0.0000           0.0
        greedy         4.1944    3.5066     4.8823          0.7295            1.5556                 0.0015           0.0
      balanced         5.6250    4.9521     6.2979          0.9783            0.1250                 0.0003           0.0
            mc         5.7500    5.1063     6.3937          1.0000            0.0000                 2.4290           0.0
        simple         5.6181    4.9413     6.2948          0.9771            0.1319                 0.0003           0.0
balanced_rules         5.6181    4.9413     6.2948          0.9771            0.1319                 0.0003           0.0
      advanced         5.5625    4.8600     6.2650          0.9674            0.1875                 0.0004           0.0
 decision_list         5.6181    4.9413     6.2948          0.9771            0.1319                 0.0003           0.0
     threshold         4.8958    4.1583     5.6333          0.8514            0.8542                 0.0013           0.0
```

The fixed balanced heuristic is a strong baseline in this pilot; the learned trees have not demonstrated an improvement over it. The reference MC dealer is supplied the generating policy mixture for each test population, while distilled models remain frozen.
Relative performance is the ratio of measured mean scores, not an independent guarantee. Paired gaps are realized MC-minus-policy differences on held-out tables and can be negative. MC SE measures within-decision scenario variability, not uncertainty after selecting the best of many candidates.
Decision times above exclude shared exhaustive enumeration. Recipe policies still enumerate legal layouts to select exact cards, so they are faster than MC but are not yet a validated quick manual procedure.

## Rules and complexity

{'simple': 6, 'balanced': 12, 'advanced': 20}

The simple/balanced/advanced decision trees are complexity caps of 6/12/20 leaves. Actual leaves depend on training data; more rules do not inherently improve held-out performance. Each leaf specifies a deterministic physical-card selection recipe. Rules return legal layouts by selecting only from the exhaustive legal set. Configurations with no legal layout raise an explicit error.
The threshold baseline and greedy decision list are evaluated alongside the three trees. These lightweight allocation recipes may leave a material gap to MC. Do not describe them as optimal or nearly optimal unless the confidence intervals and practical effect sizes support that conclusion.

## Additional experiments

`optimization_benchmark.csv` compares full/pruned search on identical scenarios and then independent scenario samples. Same-scenario pruning regret is measured exactly relative to that sample, not the true unknown expectation.
`adaptation.csv` compares smoothed partial-observation profiling with a fixed policy mixture in stationary and shifted environments. Calibration uses independent simulated hands; real full hands are never assumed observable. The histogram model uses conditional independence across row categories and is intentionally approximate.
`hand_categories.csv` reports duplicate-heavy (>=2 repeated face copies), duplicate, and no-duplicate subgroups. Rank-multiplicity subgroups are included as well. Sparse subgroups require more data.

## Limitations and follow-up

- Five-of-a-kind, duplicate-face and equal-row conventions remain unconfirmed. Results apply only to the recorded settings.
- Opponent MC uses a smaller configurable budget and a pruned candidate set. Population transfer does not prove robustness to arbitrary human strategies.
- Human games are local qualitative logs and are excluded from formal evaluation.
- Statistical SE and intervals do not account for population misspecification or rule tuning after inspecting the test set.
- Manual rule execution still involves searching legal combinations; the ultimate rapid human ruleset objective is not yet established.
- Run the larger commands in README before judging competition readiness.
