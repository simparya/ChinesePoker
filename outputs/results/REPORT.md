# Chinese Poker dealer rules - performance report

Rules configuration (hash `311f116f`): `{"num_decks": 2, "five_of_a_kind": "above_straight_flush", "wheel_straight": true, "duplicate_suit_flush": true, "foul_on_equal": false, "tie_winner": "dealer", "fouled_hand": "loses_all_rows", "reveal_opponent_hands_after_round": true}`

Every number below was produced by the scripts in this repository (`python main.py ...`) and is read from `outputs/results/*.csv`. 95% confidence intervals use the dealt **table** (9 row comparisons) as the sampling unit; differences between dealers are **paired** (same tables, same opponent arrangements).

**Research question:** can a compact, human-readable ruleset get close to the exhaustive-search + Monte Carlo dealer across diverse opponent strategies?

## 1. Held-out tournament (primary metric: mean dealer rows won out of 9)

Test tables use seed 7001 (training/validation hands used seeds 5001/5002). Configurations prefixed `heldout_` use opponent policies that were **never** used to build the optimizer's training model or the rules.

| dealer | random | greedy | balanced | front | middle | mc_opp | mixed_strong | mixed_weak | heldout_noisy | heldout_pairfront | heldout_mcshift | heldout_mix | avg_all | avg_heldout |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| random | 4.585 | 2.425 | 0.927 | 0.501 | 1.456 | 0.414 | 1.260 | 2.187 | 0.670 | 0.602 | 0.332 | 0.538 | 1.325 | 0.536 |
| greedy | 6.604 | 4.503 | 3.286 | 4.331 | 3.904 | 3.228 | 3.674 | 4.932 | 3.408 | 4.005 | 3.638 | 3.673 | 4.099 | 3.681 |
| balanced | 8.096 | 5.739 | 4.531 | 4.878 | 5.149 | 3.947 | 4.738 | 6.018 | 4.225 | 4.665 | 4.280 | 4.389 | 5.054 | 4.390 |
| rules_hand_engineered | 8.062 | 5.634 | 4.667 | 4.846 | 5.227 | 4.145 | 4.816 | 6.022 | 4.400 | 4.731 | 4.372 | 4.510 | 5.119 | 4.503 |
| rules_ifthen | 8.441 | 5.608 | 4.896 | 5.150 | 5.261 | 4.434 | 4.982 | 6.262 | 4.860 | 5.316 | 4.507 | 4.908 | 5.385 | 4.898 |
| rules_simple | 8.466 | 5.682 | 5.020 | 5.147 | 5.400 | 4.527 | 5.078 | 6.320 | 4.930 | 5.335 | 4.602 | 4.977 | 5.457 | 4.961 |
| rules_balanced | 8.477 | 5.721 | 5.022 | 5.309 | 5.410 | 4.551 | 5.097 | 6.367 | 4.936 | 5.350 | 4.681 | 5.000 | 5.494 | 4.992 |
| rules_advanced | 8.554 | 5.762 | 5.055 | 5.410 | 5.406 | 4.576 | 5.139 | 6.437 | 4.972 | 5.362 | 4.737 | 5.030 | 5.537 | 5.025 |
| mc_optimizer | 8.598 | 5.780 | 5.129 | 5.328 | 5.467 | 4.585 | 5.170 | 6.436 | 5.002 | 5.383 | 4.705 | 5.037 | 5.552 | 5.032 |

### Regret vs the Monte Carlo optimizer (paired, rows per table, 95% CI)

| dealer | random | greedy | balanced | front | middle | mc_opp | mixed_strong | mixed_weak | heldout_noisy | heldout_pairfront | heldout_mcshift | heldout_mix | avg_all |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| rules_advanced | 0.044 | 0.018 | 0.074 | -0.081 | 0.062 | 0.009 | 0.031 | -0.002 | 0.031 | 0.021 | -0.032 | 0.006 | 0.015 |
| rules_balanced | 0.121 | 0.059 | 0.107 | 0.020 | 0.057 | 0.034 | 0.073 | 0.069 | 0.067 | 0.033 | 0.024 | 0.036 | 0.058 |
| rules_hand_engineered | 0.536 | 0.146 | 0.462 | 0.482 | 0.240 | 0.440 | 0.355 | 0.414 | 0.602 | 0.652 | 0.333 | 0.527 | 0.433 |
| rules_ifthen | 0.157 | 0.172 | 0.232 | 0.178 | 0.206 | 0.152 | 0.188 | 0.174 | 0.143 | 0.066 | 0.198 | 0.129 | 0.166 |
| rules_simple | 0.133 | 0.098 | 0.109 | 0.182 | 0.067 | 0.058 | 0.093 | 0.116 | 0.072 | 0.048 | 0.102 | 0.060 | 0.095 |

Selected paired CIs:

| dealer | opponents | regret | ci |
|---|---|---|---|
| rules_simple | mixed_strong | 0.093 | [0.072, 0.114] |
| rules_balanced | mixed_strong | 0.073 | [0.056, 0.090] |
| rules_advanced | mixed_strong | 0.031 | [0.017, 0.045] |
| rules_ifthen | mixed_strong | 0.188 | [0.164, 0.213] |
| rules_hand_engineered | mixed_strong | 0.355 | [0.324, 0.386] |
| rules_simple | heldout_mix | 0.060 | [0.037, 0.083] |
| rules_balanced | heldout_mix | 0.036 | [0.017, 0.056] |
| rules_advanced | heldout_mix | 0.006 | [-0.009, 0.022] |
| rules_ifthen | heldout_mix | 0.129 | [0.103, 0.155] |
| rules_hand_engineered | heldout_mix | 0.527 | [0.490, 0.564] |

### Secondary diagnostics

Per-row rates are the dealer's win-or-tie rate per row comparison; `p_ge5` = P(dealer wins >= 5 of 9) (secondary diagnostic only); `mean_rows_dup_heavy` = tables where the dealer holds >= 2 identical card pairs.

| dealer | opponents | mean_rows | ci_lo | ci_hi | p_ge5 | front_rate | middle_rate | back_rate | mean_rows_dup_heavy | illegal | ms_per_decision |
|---|---|---|---|---|---|---|---|---|---|---|---|
| random | mixed_strong | 1.260 | 1.226 | 1.293 | 0.009 | 0.343 | 0.061 | 0.016 | 1.331 | 0 | 0.472 |
| greedy | mixed_strong | 3.674 | 3.608 | 3.739 | 0.342 | 0.248 | 0.426 | 0.551 | 4.499 | 0 | 0.506 |
| balanced | mixed_strong | 4.738 | 4.676 | 4.799 | 0.540 | 0.530 | 0.530 | 0.520 | 5.535 | 0 | 1.040 |
| mc_optimizer | mixed_strong | 5.170 | 5.114 | 5.227 | 0.622 | 0.750 | 0.532 | 0.441 | 5.900 | 0 | 11.980 |
| rules_simple | mixed_strong | 5.078 | 5.022 | 5.133 | 0.596 | 0.751 | 0.486 | 0.456 | 5.801 | 0 | 0.729 |
| rules_balanced | mixed_strong | 5.097 | 5.041 | 5.154 | 0.601 | 0.732 | 0.509 | 0.458 | 5.813 | 0 | 0.818 |
| rules_advanced | mixed_strong | 5.139 | 5.083 | 5.195 | 0.614 | 0.738 | 0.534 | 0.441 | 5.856 | 0 | 1.047 |
| rules_ifthen | mixed_strong | 4.982 | 4.925 | 5.039 | 0.584 | 0.730 | 0.484 | 0.447 | 5.691 | 0 | 0.583 |
| rules_hand_engineered | mixed_strong | 4.816 | 4.757 | 4.874 | 0.548 | 0.596 | 0.477 | 0.532 | 5.499 | 0 | 0.582 |
| random | heldout_mix | 0.538 | 0.509 | 0.568 | 0.008 | 0.067 | 0.063 | 0.049 | 0.655 | 0 | 0.472 |
| greedy | heldout_mix | 3.673 | 3.617 | 3.729 | 0.339 | 0.068 | 0.474 | 0.682 | 4.365 | 0 | 0.506 |
| balanced | heldout_mix | 4.389 | 4.330 | 4.448 | 0.488 | 0.207 | 0.597 | 0.659 | 5.161 | 0 | 1.040 |
| mc_optimizer | heldout_mix | 5.037 | 4.977 | 5.097 | 0.606 | 0.492 | 0.604 | 0.583 | 5.810 | 0 | 11.980 |
| rules_simple | heldout_mix | 4.977 | 4.916 | 5.037 | 0.596 | 0.511 | 0.554 | 0.594 | 5.764 | 0 | 0.729 |
| rules_balanced | heldout_mix | 5.000 | 4.940 | 5.061 | 0.599 | 0.487 | 0.583 | 0.597 | 5.768 | 0 | 0.818 |
| rules_advanced | heldout_mix | 5.030 | 4.970 | 5.091 | 0.604 | 0.487 | 0.609 | 0.581 | 5.788 | 0 | 1.047 |
| rules_ifthen | heldout_mix | 4.908 | 4.848 | 4.968 | 0.584 | 0.492 | 0.560 | 0.584 | 5.632 | 0 | 0.583 |
| rules_hand_engineered | heldout_mix | 4.510 | 4.451 | 4.569 | 0.517 | 0.301 | 0.533 | 0.670 | 5.165 | 0 | 0.582 |

### Regret by dealer hand category (best 5-card hand), pooled over all opponent configs

| hand | rules_advanced | rules_balanced | rules_simple | tables |
|---|---|---|---|---|
| Five of a kind | 0.133 | 0.192 | 0.181 | 40 |
| Straight flush | -0.032 | 0.077 | 0.125 | 52 |
| Straight | 0.021 | 0.040 | 0.109 | 256 |
| Full house | 0.013 | 0.066 | 0.100 | 2082 |
| Four of a kind | 0.009 | 0.037 | 0.096 | 361 |
| Flush | 0.017 | 0.056 | 0.088 | 1052 |
| Two pair | 0.028 | 0.002 | 0.015 | 157 |

![dealers](fig_dealers.png)

## 2. Rule distillation - complexity vs performance (Experiment E)

Validation regret = optimizer Q minus Q of the ruleset's layout, averaged over 4,000 validation hands (in-sample Monte Carlo Q estimates under the training opponent mixture). `oracle_template_choice` is the best achievable regret if the best recipe were picked per hand.

| learner | n_rules | train_regret | val_regret | n_recipes | n_conditions |
|---|---|---|---|---|---|
| single_template | 1.000 | 0.297 | 0.293 | nan | nan |
| greedy_back_first | 1.000 | 1.486 | 1.466 | nan | nan |
| oracle_template_choice | nan | 0.009 | 0.009 | nan | nan |
| hand_engineered | 5.000 | 0.387 | 0.364 | nan | nan |
| decision_list | 1.000 | 0.297 | 0.293 | 1.000 | 0.000 |
| decision_list | 2.000 | 0.219 | 0.228 | 2.000 | 2.000 |
| tree | 2.000 | 0.259 | 0.257 | 2.000 | 1.000 |
| decision_list | 3.000 | 0.203 | 0.211 | 3.000 | 4.000 |
| tree | 3.000 | 0.252 | 0.254 | 3.000 | 3.000 |
| decision_list | 4.000 | 0.191 | 0.199 | 4.000 | 6.000 |
| tree | 4.000 | 0.235 | 0.234 | 4.000 | 5.000 |
| decision_list | 5.000 | 0.185 | 0.192 | 5.000 | 8.000 |
| tree | 5.000 | 0.234 | 0.234 | 4.000 | 8.000 |
| decision_list | 6.000 | 0.182 | 0.189 | 6.000 | 9.000 |
| tree | 6.000 | 0.213 | 0.216 | 5.000 | 12.000 |
| decision_list | 7.000 | 0.181 | 0.188 | 7.000 | 10.000 |
| tree | 7.000 | 0.197 | 0.202 | 6.000 | 16.000 |
| decision_list | 8.000 | 0.181 | 0.188 | 8.000 | 11.000 |
| tree | 8.000 | 0.197 | 0.202 | 6.000 | 21.000 |
| decision_list | 9.000 | 0.179 | 0.187 | 8.000 | 12.000 |
| tree | 10.000 | 0.182 | 0.186 | 8.000 | 32.000 |
| tree | 12.000 | 0.169 | 0.170 | 8.000 | 40.000 |
| tree | 15.000 | 0.163 | 0.165 | 9.000 | 52.000 |
| tree | 18.000 | 0.144 | 0.151 | 9.000 | 69.000 |
| tree | 20.000 | 0.142 | 0.149 | 10.000 | 79.000 |
| tree | 25.000 | 0.137 | 0.146 | 10.000 | 108.000 |
| scored_mini | 8.000 | 0.163 | 0.162 | 2.000 | 6.000 |
| scored_mini | 9.000 | 0.113 | 0.107 | 3.000 | 6.000 |
| scored_mini | 10.000 | 0.107 | 0.102 | 4.000 | 6.000 |
| scored_mini | 11.000 | 0.106 | 0.100 | 5.000 | 6.000 |
| scored_mini | 12.000 | 0.106 | 0.100 | 6.000 | 6.000 |
| scored_compact | 14.000 | 0.097 | 0.099 | 2.000 | 12.000 |
| scored_compact | 15.000 | 0.065 | 0.067 | 3.000 | 12.000 |
| scored_compact | 16.000 | 0.045 | 0.043 | 4.000 | 12.000 |
| scored_compact | 17.000 | 0.040 | 0.036 | 5.000 | 12.000 |
| scored_compact | 18.000 | 0.038 | 0.035 | 6.000 | 12.000 |
| scored_full | 21.000 | 0.092 | 0.096 | 2.000 | 19.000 |
| scored_full | 22.000 | 0.053 | 0.057 | 3.000 | 19.000 |
| scored_full | 23.000 | 0.033 | 0.033 | 4.000 | 19.000 |
| scored_full | 24.000 | 0.026 | 0.026 | 5.000 | 19.000 |
| scored_full | 25.000 | 0.025 | 0.024 | 6.000 | 19.000 |

![complexity](fig_complexity.png)

Selected rulesets (by validation regret within each complexity tier):

```json
{
  "simple": {
    "learner": "scored_mini",
    "train_regret": 0.11247840047130987,
    "val_regret": 0.10737765250350959,
    "summary": "Learned with the **scored mini** learner from 12000 optimizer-labelled hands; validation regret 0.107 rows/hand vs the Monte Carlo optimizer (in-sample Q estimates; held-out tournament results are in outputs/results/REPORT.md)."
  },
  "balanced": {
    "learner": "scored_compact",
    "train_regret": 0.06508053028088398,
    "val_regret": 0.06647339674660992,
    "summary": "Learned with the **scored compact** learner from 12000 optimizer-labelled hands; validation regret 0.066 rows/hand vs the Monte Carlo optimizer (in-sample Q estimates; held-out tournament results are in outputs/results/REPORT.md)."
  },
  "advanced": {
    "learner": "scored_full",
    "train_regret": 0.024733257039369485,
    "val_regret": 0.024291697900558545,
    "summary": "Learned with the **scored full** learner from 12000 optimizer-labelled hands; validation regret 0.024 rows/hand vs the Monte Carlo optimizer (in-sample Q estimates; held-out tournament results are in outputs/results/REPORT.md)."
  }
}
```

## 3. Legality sweep

Each ruleset arranged 100,000 random hands plus 20,000 duplicate-heavy hands (seed 6001).

| ruleset | n_rules | hands | illegal | ms_per_decision | seconds |
|---|---|---|---|---|---|
| simple | 9 | 120000 | 0 | 0.715 | 9.883 |
| balanced | 15 | 120000 | 0 | 0.837 | 11.565 |
| advanced | 25 | 120000 | 0 | 1.093 | 14.996 |
| ifthen | 9 | 120000 | 0 | 0.603 | 8.357 |
| hand_engineered | 5 | 120000 | 0 | 0.601 | 8.377 |

## 4. Monte Carlo optimizer: runtime and estimation uncertainty

500 test hands, budget 8,000 pool scenarios per policy (adaptive start 2,000): mean decision time 7.4 ms; mean SE of the estimated expected rows 0.0254; median gap between best and runner-up 0.0109 rows (mean paired SE of that gap 0.0076); mean effective sample size after card-removal weighting 1337.

## 5. Experiment B - optimisation quality vs simulation budget

`diff_vs_ref` is relative to the 20,000-scenario optimizer (paired).

| dealer | opponents | mean_rows | ci_lo | ci_hi | diff_vs_ref | diff_lo | diff_hi | ms_per_decision |
|---|---|---|---|---|---|---|---|---|
| random | mixed_strong | 1.234 | 1.195 | 1.272 | -3.918 | -3.983 | -3.853 | 0.467 |
| greedy | mixed_strong | 3.646 | 3.572 | 3.720 | -1.506 | -1.555 | -1.457 | 0.492 |
| balanced | mixed_strong | 4.711 | 4.641 | 4.781 | -0.441 | -0.475 | -0.406 | 1.066 |
| mc_500 | mixed_strong | 5.141 | 5.077 | 5.205 | -0.011 | -0.020 | -0.001 | 4.222 |
| mc_2000 | mixed_strong | 5.147 | 5.083 | 5.210 | -0.005 | -0.011 | 0.001 | 6.170 |
| mc_8000 | mixed_strong | 5.152 | 5.088 | 5.216 | 0.000 | -0.002 | 0.003 | 15.419 |
| mc_20000 | mixed_strong | 5.152 | 5.088 | 5.215 | nan | nan | nan | 36.316 |
| mc_adaptive_20000 | mixed_strong | 5.149 | 5.085 | 5.213 | -0.003 | -0.006 | 0.000 | 22.838 |
| random | mixed_weak | 2.127 | 2.075 | 2.179 | -4.339 | -4.402 | -4.276 | 0.467 |
| greedy | mixed_weak | 4.948 | 4.889 | 5.006 | -1.518 | -1.565 | -1.471 | 0.492 |
| balanced | mixed_weak | 6.016 | 5.963 | 6.068 | -0.450 | -0.484 | -0.417 | 1.066 |
| mc_500 | mixed_weak | 6.468 | 6.416 | 6.519 | 0.002 | -0.007 | 0.011 | 4.222 |
| mc_2000 | mixed_weak | 6.462 | 6.410 | 6.513 | -0.004 | -0.010 | 0.002 | 6.170 |
| mc_8000 | mixed_weak | 6.464 | 6.412 | 6.516 | -0.002 | -0.005 | 0.001 | 15.419 |
| mc_20000 | mixed_weak | 6.466 | 6.414 | 6.518 | nan | nan | nan | 36.316 |
| mc_adaptive_20000 | mixed_weak | 6.467 | 6.415 | 6.519 | 0.001 | -0.000 | 0.002 | 22.838 |
| random | mc_opp | 0.404 | 0.375 | 0.433 | -4.150 | -4.218 | -4.082 | 0.467 |
| greedy | mc_opp | 3.210 | 3.144 | 3.276 | -1.344 | -1.393 | -1.295 | 0.492 |
| balanced | mc_opp | 3.911 | 3.841 | 3.980 | -0.643 | -0.682 | -0.604 | 1.066 |
| mc_500 | mc_opp | 4.546 | 4.477 | 4.614 | -0.008 | -0.019 | 0.003 | 4.222 |
| mc_2000 | mc_opp | 4.550 | 4.481 | 4.618 | -0.004 | -0.011 | 0.003 | 6.170 |
| mc_8000 | mc_opp | 4.554 | 4.486 | 4.623 | 0.001 | -0.003 | 0.004 | 15.419 |
| mc_20000 | mc_opp | 4.554 | 4.485 | 4.622 | nan | nan | nan | 36.316 |
| mc_adaptive_20000 | mc_opp | 4.552 | 4.483 | 4.620 | -0.002 | -0.005 | 0.001 | 22.838 |
| random | heldout_mix | 0.504 | 0.471 | 0.538 | -4.486 | -4.555 | -4.418 | 0.467 |
| greedy | heldout_mix | 3.672 | 3.608 | 3.736 | -1.319 | -1.367 | -1.271 | 0.492 |
| balanced | heldout_mix | 4.349 | 4.282 | 4.415 | -0.642 | -0.682 | -0.602 | 1.066 |
| mc_500 | heldout_mix | 4.981 | 4.912 | 5.049 | -0.010 | -0.022 | 0.002 | 4.222 |
| mc_2000 | heldout_mix | 4.990 | 4.922 | 5.058 | -0.001 | -0.008 | 0.006 | 6.170 |
| mc_8000 | heldout_mix | 4.991 | 4.923 | 5.059 | 0.000 | -0.004 | 0.004 | 15.419 |
| mc_20000 | heldout_mix | 4.991 | 4.923 | 5.059 | nan | nan | nan | 36.316 |
| mc_adaptive_20000 | heldout_mix | 4.990 | 4.922 | 5.058 | -0.001 | -0.003 | 0.001 | 22.838 |

## 6. Experiment C - robustness of opponent assumptions

MC dealers that assume a single opponent type vs the uniform-mixture dealer.

| dealer | balanced | front | greedy | heldout_mcshift | heldout_mix | heldout_noisy | heldout_pairfront | mc_opp | middle | mixed_strong | mixed_weak | random | avg |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| balanced | 4.486 | 4.843 | 5.699 | 4.242 | 4.336 | 4.159 | 4.573 | 3.894 | 5.075 | 4.702 | 5.999 | 8.076 | 5.007 |
| greedy | 3.241 | 4.323 | 4.441 | 3.615 | 3.632 | 3.344 | 3.945 | 3.201 | 3.851 | 3.628 | 4.903 | 6.553 | 4.056 |
| mc_assume_front | 4.385 | 5.587 | 5.155 | 4.537 | 4.811 | 4.644 | 5.214 | 4.212 | 4.797 | 4.581 | 6.165 | 8.121 | 5.184 |
| mc_assume_greedy | 4.879 | 5.032 | 5.879 | 4.481 | 4.623 | 4.547 | 4.843 | 4.217 | 5.302 | 5.000 | 6.213 | 8.328 | 5.279 |
| mc_assume_mc_opp | 5.015 | 5.265 | 5.603 | 4.609 | 5.043 | 5.014 | 5.452 | 4.567 | 5.280 | 5.060 | 6.360 | 8.542 | 5.484 |
| mc_assume_random | 4.740 | 5.090 | 5.264 | 4.174 | 4.803 | 4.845 | 5.322 | 4.228 | 4.967 | 4.737 | 6.265 | 8.760 | 5.266 |
| mc_uniform_mix | 5.038 | 5.264 | 5.704 | 4.610 | 4.958 | 4.920 | 5.312 | 4.492 | 5.369 | 5.072 | 6.400 | 8.596 | 5.478 |

### Agent 2 shortlist pruning regret

300 hands: mean shortlist size 14.0 of 3611 distinct legal layouts; mean regret 0.000011 rows, max 0.0021; shortlist contained the optimum in 98.3% of hands.

## 7. Experiment D - opponent adaptation

8 matches x 150 rounds per scenario; the adaptive dealers update a per-seat policy mixture after each showdown; `oracle` knows the true policy.

| scenario | dealer | mean_rows | ci_lo | ci_hi | diff_vs_fixed | diff_lo | diff_hi | mean_rows_second_half | n_rounds |
|---|---|---|---|---|---|---|---|---|---|
| heldout_pairfront | fixed_uniform | 5.319 | 5.206 | 5.432 | 0.000 | 0.000 | 0.000 | 5.343 | 1200 |
| heldout_pairfront | adaptive_full_hand | 5.366 | 5.248 | 5.484 | 0.047 | -0.002 | 0.095 | 5.393 | 1200 |
| heldout_pairfront | adaptive_features | 5.467 | 5.354 | 5.579 | 0.148 | 0.106 | 0.189 | 5.462 | 1200 |
| stationary_front | fixed_uniform | 5.282 | 5.173 | 5.390 | 0.000 | 0.000 | 0.000 | 5.220 | 1200 |
| stationary_front | adaptive_full_hand | 5.546 | 5.438 | 5.654 | 0.264 | 0.216 | 0.312 | 5.508 | 1200 |
| stationary_front | adaptive_features | 5.548 | 5.439 | 5.656 | 0.266 | 0.218 | 0.314 | 5.508 | 1200 |
| stationary_front | oracle | 5.563 | 5.455 | 5.671 | 0.282 | 0.233 | 0.331 | 5.520 | 1200 |
| stationary_random | fixed_uniform | 8.570 | 8.525 | 8.615 | 0.000 | 0.000 | 0.000 | 8.560 | 1200 |
| stationary_random | adaptive_full_hand | 8.736 | 8.700 | 8.771 | 0.166 | 0.135 | 0.197 | 8.737 | 1200 |
| stationary_random | adaptive_features | 8.736 | 8.700 | 8.771 | 0.166 | 0.135 | 0.197 | 8.737 | 1200 |
| stationary_random | oracle | 8.750 | 8.715 | 8.785 | 0.180 | 0.148 | 0.212 | 8.745 | 1200 |
| switch_greedy_to_front | fixed_uniform | 5.507 | 5.402 | 5.611 | 0.000 | 0.000 | 0.000 | 5.328 | 1200 |
| switch_greedy_to_front | adaptive_full_hand | 5.715 | 5.610 | 5.820 | 0.208 | 0.164 | 0.253 | 5.568 | 1200 |
| switch_greedy_to_front | adaptive_features | 5.682 | 5.577 | 5.788 | 0.176 | 0.136 | 0.216 | 5.512 | 1200 |
| switch_greedy_to_front | oracle | 5.761 | 5.656 | 5.866 | 0.254 | 0.208 | 0.300 | 5.657 | 1200 |

## 8. Assumptions and limitations

- Unconfirmed conventions are configurable in `config/rules.yaml`; the results above use the values shown at the top (five-of-a-kind above straight flush, wheel straight allowed, a 5-card single-suit row containing two identical cards counts as a flush, equal-strength rows are legal, fouled hands lose all rows). Changing them changes the rules hash; datasets, pools and rulesets are keyed by it and must be regenerated (`python main.py pools gen-data train-rules evaluate`).
- The optimizer is optimal only with respect to its opponent model (uniform mixture of the six training policies) and its Monte Carlo estimates; it is not a proof of optimality. The distilled rules are therefore measured against this optimizer, not against a true optimum.
- Validation regret in Section 2 uses in-sample Q estimates (the optimizer's max over noisy estimates is biased upward slightly); the held-out tournament in Section 1 has no such bias.
- The optimizer's scenarios come from cached pools of policy-arranged random hands, reweighted exactly for card removal; pool mode was checked against literal re-dealing (tests/test_agents.py).
- Opponent policies are synthetic; real competitors may behave differently. Held-out configurations and Experiment D probe this but cannot cover every human style.
- Human games played in the Streamlit app are logged to `outputs/results/human_games.jsonl` and are qualitative only; they are not included in any statistic above.
