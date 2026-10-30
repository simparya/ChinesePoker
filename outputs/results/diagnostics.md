# Budget, pruning and adaptation diagnostics



## Optimization



 budget method  mean_rows_won   ci_low  ci_high  independent_hands  mean_same_sample_pruning_regret  mean_decision_seconds_excluding_simulation  mean_search_seconds
      4   full       6.171875 3.739547 8.604203                  4                              0.0                                    0.002622             0.098505
      4 pruned       6.171875 3.739547 8.604203                  4                              0.0                                    0.071122             0.098505
     16   full       6.242188 3.675205 8.809170                  4                              0.0                                    0.003146             0.098505
     16 pruned       6.242188 3.675205 8.809170                  4                              0.0                                    0.069131             0.098505
     64   full       6.289062 3.850516 8.727609                  4                              0.0                                    0.003106             0.098505
     64 pruned       6.289062 3.850516 8.727609                  4                              0.0                                    0.067485             0.098505



Confidence intervals cluster by dealer hand. Each budget uses a prefix of identical scenario draws; held-out scenarios are shared across budgets and methods. Timings exclude scenario generation because it is shared in this comparison. Pruning overhead may exceed the vectorized full-search cost at this scale. Four benchmark hands provide weak evidence about monotonic budget gains.

## Profiling



    regime  rounds  fixed_mean  adaptive_mean  mean_paired_gain
     shift      16       5.875         6.0000            0.1250
stationary      16       6.000         6.0625            0.0625



This is a descriptive single-sequence diagnostic. Consecutive adaptive decisions share history, so rounds are not iid and no iid confidence interval is reported. Multiple independent sequence replications or block-bootstrap inference are needed for a reliable adaptation claim. No improvement is assumed.
