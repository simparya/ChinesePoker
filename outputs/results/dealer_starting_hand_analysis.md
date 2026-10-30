# From the original 13 cards to the dealer’s winning arrangement

This is a retrospective analysis of the saved simulations, not a new strategy trial. Dealer wins below mean at least 5 of 9 comparisons. Mean rows won remains the primary objective.

## How the starting hand is described

A pair means a rank appearing exactly twice in the original 13 cards. Trips and groups of four/six are counted separately, not silently counted as extra pairs. Singletons are ranks appearing once. High cards mean J/Q/K/A; high singletons count only unpaired J/Q/K/A cards. The separate pair_capacity field counts pairs extractable from larger rank groups and is not used to name the structure. Suit counts and possible straight windows are separate features.

The held-out set has **24 different dealer hands**, each tested against six populations. It has **no five-pair + three-singleton hands**. There are **4** such hands in training; their optimizer estimates are exported separately and are not held-out win evidence.

## 1. Rank the original hand structures

Expert MC policy only. Rank is by mean rows won across ALL uses, including losses. CIs cluster by dealer hand using a ratio-standard-error calculation for the reported table-use mean; for these structures, each hand supplies six population outcomes. A dash means only one independent hand: no reliable group CI can be estimated.

| Score rank | Original 13-card structure | Distinct hands | Majority wins / uses | Mean wins / 9 | 95% CI |
| ---: | --- | ---: | ---: | ---: | --- |
| 1 | 1 group of 4 equal-rank cards + 3 pairs + 3 singletons | 1 | 6/6 | 7.833 | — |
| 1 | 2 trips + 2 pairs + 3 singletons | 1 | 6/6 | 7.833 | — |
| 3 | 1 group of 4 equal-rank cards + 1 trip + 6 singletons | 1 | 6/6 | 7.667 | — |
| 4 | 1 group of 4 equal-rank cards + 2 pairs + 5 singletons | 2 | 12/12 | 7.500 | 0.00–9.00 |
| 5 | 1 trip + 3 pairs + 4 singletons | 3 | 18/18 | 7.056 | 6.01–8.10 |
| 6 | 2 trips + 1 pair + 5 singletons | 1 | 5/6 | 6.167 | — |
| 7 | 1 trip + 1 pair + 8 singletons | 2 | 9/12 | 5.917 | 0.00–9.00 |
| 8 | 1 trip + 10 singletons | 1 | 4/6 | 5.667 | — |
| 9 | 2 pairs + 9 singletons | 1 | 3/6 | 5.167 | — |
| 10 | 1 trip + 2 pairs + 6 singletons | 3 | 9/18 | 5.111 | 1.03–9.00 |
| 11 | 4 pairs + 5 singletons | 7 | 11/42 | 4.310 | 3.69–4.93 |
| 12 | 1 group of 6 equal-rank cards + 7 singletons | 1 | 3/6 | 4.167 | — |

### What happened to the five-pair training hands?

These four rows are training examples only. The last column is the optimizer’s estimated rows won on its training scenarios, NOT an observed held-out result or win probability.

| Training deal | Front / middle / back chosen by optimizer | Training estimate / 9 |
| ---: | --- | ---: |
| 23 | high card / flush / flush | 5.750 |
| 56 | pair / two pair / two pair | 5.938 |
| 60 | pair / pair / flush | 5.938 |
| 91 | pair / two pair / two pair | 5.375 |

Even five original pairs did not always lead to pair / two pair / two pair. One hand supplied two flushes, so the optimizer broke pairs to use that suit structure. Those examples suggest what to investigate next; they do not establish a five-pair winning rule.

## 2. Rank every final layout category with an Expert majority win

Ranked by mean rows won over ALL observed uses of that category combination, not just its winning uses. Frequency rank is reported separately so a rare strong hand is not confused with a common winning layout. These are observational, unadjusted rankings—not causal comparisons of interchangeable strategies.

| Score rank | Front / middle / back | Wins / uses | Distinct hands | Mean wins / 9 | Frequency rank |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | high card / pair / straight | 1/1 | 1 | 9.000 | 22 |
| 1 | high card / two pair / full house | 1/1 | 1 | 9.000 | 22 |
| 3 | high card / full house / full house | 3/3 | 1 | 8.000 | 11 |
| 3 | high card / trips / trips | 1/1 | 1 | 8.000 | 22 |
| 5 | pair / two pair / quads | 6/6 | 1 | 7.833 | 3 |
| 6 | pair / trips / full house | 3/3 | 1 | 7.667 | 11 |
| 7 | high card / trips / quads | 5/5 | 1 | 7.400 | 7 |
| 7 | pair / straight / flush | 5/5 | 1 | 7.400 | 7 |
| 9 | pair / trips / straight | 6/6 | 3 | 7.333 | 3 |
| 10 | high card / flush / full house | 9/9 | 2 | 7.222 | 1 |
| 11 | pair / pair / quads | 3/3 | 1 | 7.000 | 11 |
| 11 | pair / pair / trips | 2/3 | 2 | 7.000 | 16 |
| 11 | pair / trips / flush | 2/3 | 2 | 7.000 | 16 |
| 14 | high card / straight / full house | 7/7 | 2 | 6.714 | 2 |
| 15 | pair / flush / flush | 6/6 | 1 | 6.667 | 3 |
| 15 | high card / two pair / quads | 3/3 | 1 | 6.667 | 11 |
| 17 | high card / two pair / straight | 2/3 | 2 | 6.000 | 16 |
| 18 | high card / trips / straight | 4/6 | 1 | 5.667 | 9 |
| 19 | pair / pair / flush | 6/12 | 3 | 5.583 | 3 |
| 20 | high card / two pair / flush | 3/4 | 2 | 5.250 | 11 |
| 21 | pair / pair / full house | 1/1 | 1 | 5.000 | 22 |
| 22 | pair / pair / straight | 4/13 | 3 | 4.692 | 9 |
| 23 | high card / high card / full house | 1/2 | 1 | 4.500 | 22 |
| 24 | high card / straight / straight | 2/5 | 1 | 4.400 | 16 |
| 25 | high card / two pair / two pair | 1/4 | 2 | 4.000 | 22 |
| 26 | pair / pair / two pair | 2/11 | 2 | 3.818 | 16 |
| 27 | high card / pair / quads | 2/5 | 1 | 3.400 | 16 |
| 27 | high card / pair / full house | 1/5 | 2 | 3.400 | 22 |

The complete rankings for every dealer policy are in `dealer_all_winning_layout_rankings.csv`. The combination with the most winning tables is not necessarily the one with the highest mean score. Group ranks are descriptive; small-support categories need more independent hands.

## 3. How the dealer chose: five actual winning examples

All examples below use the mixed population. Baseline scores are paired on the same actual dealt table. They show what happened after reveal; the Expert did NOT see those actual opponent layouts when choosing. Original rejected-candidate estimates were not logged, so we cannot reconstruct an exact original counterfactual utility gap.

### Deal 22: 4 pairs + 5 singletons

Original cards: `4d-A 4h-A 5c-A 7s-A 9s-A Jc-A Qs-A Kh-A 2d-B 2s-B 5s-B 8d-B Ks-B`.

Rank groups: `{"2": 2, "4": 2, "5": 2, "7": 1, "8": 1, "9": 1, "J": 1, "K": 2, "Q": 1}`. High singletons: **2**; largest suit: **6 cards**; straight windows: **none**.

| Row | Chosen physical cards | Category | Observed wins |
| --- | --- | --- | ---: |
| Front | 5c-A Jc-A 8d-B | high card | 0/3 |
| Middle | 4d-A 4h-A Kh-A 2d-B Ks-B | two pair | 3/3 |
| Back | 7s-A 9s-A Qs-A 2s-B 5s-B | flush | 3/3 |

Four original pairs did not force a front pair. The Expert used kings/fours in middle and reserved suited cards for a back flush. Its high-card front lost all three comparisons, but middle and back each swept. Compare the exact cards below rather than apply “always put a pair in front.”

Recorded Expert estimate before evaluation: **4.938/9**. Actual revealed outcome: **6/9**. Same-table greedy: **4/9**; fixed balanced: **4/9**; simple learned: **4/9**.

### Deal 2: 1 trip + 1 pair + 8 singletons

Original cards: `2d-A 2h-A 3h-A 6s-A 9h-A Qs-A 2c-B 5c-B 7d-B 8d-B Tc-B Jc-B Qd-B`.

Rank groups: `{"2": 3, "3": 1, "5": 1, "6": 1, "7": 1, "8": 1, "9": 1, "J": 1, "Q": 2, "T": 1}`. High singletons: **1**; largest suit: **4 cards**; straight windows: **5-6-7-8-9,6-7-8-9-T,7-8-9-T-J,8-9-T-J-Q**.

| Row | Chosen physical cards | Category | Observed wins |
| --- | --- | --- | ---: |
| Front | 3h-A Qs-A Qd-B | pair | 3/3 |
| Middle | 2d-A 2h-A 6s-A 2c-B 5c-B | trips | 3/3 |
| Back | 9h-A 7d-B 8d-B Tc-B Jc-B | straight | 2/3 |

The Expert kept the three twos in middle, put the two queens in front, and made a straight in back. Greedy back-first instead put a full house at back and a straight in middle. Expert gained three front wins while giving up one back win on this table: a net gain of two.

Recorded Expert estimate before evaluation: **6.688/9**. Actual revealed outcome: **8/9**. Same-table greedy: **6/9**; fixed balanced: **6/9**; simple learned: **6/9**.

### Deal 3: 1 group of 4 equal-rank cards + 2 pairs + 5 singletons

Original cards: `2d-A 3d-A 5s-A Js-A Qs-A Ah-A 2c-B 5s-B 7s-B Tc-B Qc-B Qd-B Qs-B`.

Rank groups: `{"2": 2, "3": 1, "5": 2, "7": 1, "A": 1, "J": 1, "Q": 4, "T": 1}`. High singletons: **2**; largest suit: **6 cards**; straight windows: **none**.

| Row | Chosen physical cards | Category | Observed wins |
| --- | --- | --- | ---: |
| Front | 3d-A Ah-A Tc-B | high card | 2/3 |
| Middle | 5s-A Js-A Qs-A 5s-B 7s-B | flush | 3/3 |
| Back | 2d-A 2c-B Qc-B Qd-B Qs-B | full house | 3/3 |

The four original queens were not kept together. One queen supported the middle flush; the other three joined the pair of twos in a back full house. Greedy preserved four queens at back, but the split allocation gained one front win and one middle win while retaining all three back wins on this table. The flush contains both physical copies of five of spades, allowed by the current duplicate-face setting; forbidding identical faces within a row would remove this option.

Recorded Expert estimate before evaluation: **7.312/9**. Actual revealed outcome: **8/9**. Same-table greedy: **6/9**; fixed balanced: **8/9**; simple learned: **8/9**.

### Deal 4: 2 trips + 2 pairs + 3 singletons

Original cards: `2d-A 3h-A 8h-A 9c-A Jc-A Jh-A Ad-A 3s-B 8s-B 9c-B 9h-B Ts-B Js-B`.

Rank groups: `{"2": 1, "3": 2, "8": 2, "9": 3, "A": 1, "J": 3, "T": 1}`. High singletons: **1**; largest suit: **4 cards**; straight windows: **none**.

| Row | Chosen physical cards | Category | Observed wins |
| --- | --- | --- | ---: |
| Front | 2d-A Ad-A Ts-B | high card | 2/3 |
| Middle | 3h-A 9c-A 3s-B 9c-B 9h-B | full house | 3/3 |
| Back | 8h-A Jc-A Jh-A 8s-B Js-B | full house | 3/3 |

Two original trips plus two pairs supplied two full houses: nines full of threes in middle and jacks full of eights in back. The leftover high-card front was sufficient for two additional wins. Both five-card rows swept.

Recorded Expert estimate before evaluation: **7.938/9**. Actual revealed outcome: **8/9**. Same-table greedy: **8/9**; fixed balanced: **8/9**; simple learned: **8/9**.

### Deal 17: 1 group of 6 equal-rank cards + 7 singletons

Original cards: `2s-A 4d-A 4h-A 7d-A Qs-A 3c-B 4c-B 4d-B 4h-B 4s-B 6h-B 8s-B Th-B`.

Rank groups: `{"2": 1, "3": 1, "4": 6, "6": 1, "7": 1, "8": 1, "Q": 1, "T": 1}`. High singletons: **1**; largest suit: **4 cards**; straight windows: **none**.

| Row | Chosen physical cards | Category | Observed wins |
| --- | --- | --- | ---: |
| Front | 7d-A Qs-A Th-B | high card | 1/3 |
| Middle | 2s-A 4d-A 4h-A 3c-B 6h-B | pair | 1/3 |
| Back | 4c-B 4d-B 4h-B 4s-B 8s-B | quads | 3/3 |

Six fours in the original hand are physically possible with two decks. They were split into four fours at back and a pair of fours in middle; this does not create a forbidden five-of-a-kind row. The resulting layout narrowly reached five total wins. A rank-heavy starting hand is not automatically dominant.

Recorded Expert estimate before evaluation: **5.062/9**. Actual revealed outcome: **5/9**. Same-table greedy: **4/9**; fixed balanced: **5/9**; simple learned: **5/9**.

## 4. What decision information is actually available?

- **Expert:** enumerates legal layouts and maximizes expected row wins against shared sampled tables. Its original chosen estimate is logged. Rejected candidate utilities and original scenarios are unavailable; after-reveal success is not proof of the reason it chose a layout.
- **Learned policies:** their exact feature checks and selected recipe can be reconstructed from the saved JSON trees. `dealer_winning_hand_profiles.csv` includes that trace. They do not run Monte Carlo for each choice.
- **Baselines:** greedy and balanced use their fixed numerical recipes; random has no strategic rationale. Policies are not pooled into one invented decision story.

## 5. Strategy observations worth testing next

1. **Do not require a front pair.** 46 of 92 Expert majority wins used a high-card front. The other wins used other front categories; this does not justify always weakening front.
2. **Two productive five-card rows often carried the outcome.** 45 of 92 Expert majority wins swept both middle and back.
3. **Original rank groups are resources, not locked poker hands.** Splitting quads into a flush plus full house can help; preserving trips in middle can free a front pair and back straight. Compare the entire allocation.
4. **Count suit/straight structure alongside pairs.** The same “four pairs + five singletons” label can support very different straight/flush opportunities and outcomes. High singleton count alone is not an arrangement rule.
5. **Do not infer a five-pair winning recipe from this test set.** It has zero held-out examples of that structure. The training examples show optimizer choices, not independently measured success.
6. **Treat these as hypotheses, not guaranteed rules.** Support is small, observations share hands across populations, exact ranks and opponents matter, and policy choices were not randomized within each hand.

## Files and reproduction

- `dealer_starting_hands.csv`: exact training/test rank groups, high singleton counts, suits and runs.
- `dealer_input_pattern_ranking.csv`: every policy’s original-hand ranking.
- `dealer_all_winning_layout_rankings.csv`: every observed winning final category combination, ranked per policy.
- `dealer_start_to_finish.csv`: original structure → final arrangement category → outcome.
- `dealer_winning_hand_profiles.csv`: winning rounds with exact cards, features, selected recipes and available traces.
- `training_five_pair_examples.csv`: training-only five-pair cases; not held-out results.

Reproduce with `python -m evaluation.starting_hand_analysis`. No new simulation is run by this command.
