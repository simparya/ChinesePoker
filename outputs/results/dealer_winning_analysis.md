# Which combinations appeared in dealer-winning rounds?

**Definition:** a dealer win here means winning at least 5 of 9 row comparisons. Dealer-favored ties are included. The primary competition metric remains mean rows won, not this majority threshold.

Source: `outputs/results/tournament.csv`. This is simulated tournament data, not recorded human matches. There are 24 distinct dealer hands, reused across 6 opponent populations and 9 policies; repeated policy/table outcomes are not independent hands.

## Most common winning combinations

Rows below are front / middle / back. “Wins” counts majority-winning tables; “uses” includes losing uses too. Frequency among winners is not proof that a combination is intrinsically best.

### Expert Monte Carlo dealer

92 majority wins out of 144 tested tables.

| Front | Middle | Back | Wins / uses | Share of this policy’s wins | Distinct winning dealer hands |
| --- | --- | --- | ---: | ---: | ---: |
| high card | flush | full house | 9/9 | 9.8% | 2 |
| high card | straight | full house | 7/7 | 7.6% | 2 |
| pair | pair | flush | 6/12 | 6.5% | 3 |
| pair | flush | flush | 6/6 | 6.5% | 1 |
| pair | trips | straight | 6/6 | 6.5% | 3 |
| pair | two pair | quads | 6/6 | 6.5% | 1 |
| high card | trips | quads | 5/5 | 5.4% | 1 |

### Simple learned dealer

88 majority wins out of 144 tested tables.

| Front | Middle | Back | Wins / uses | Share of this policy’s wins | Distinct winning dealer hands |
| --- | --- | --- | ---: | ---: | ---: |
| high card | flush | full house | 12/12 | 13.6% | 2 |
| high card | straight | full house | 10/12 | 11.4% | 2 |
| pair | pair | flush | 9/18 | 10.2% | 3 |
| high card | full house | full house | 6/6 | 6.8% | 1 |
| high card | trips | quads | 6/6 | 6.8% | 1 |
| pair | flush | flush | 6/6 | 6.8% | 1 |
| pair | pair | quads | 6/6 | 6.8% | 1 |

## Main finding

The most frequent winning Expert pattern was **high card front + flush middle + full house back**. It appeared in 9 of 92 Expert winning tables, across only 2 distinct dealer hands.

In those winning uses, average row wins were front **1.22/3**, middle **3.00/3**, back **3.00/3**. This describes how the observed wins were obtained; it does not identify a causal or guaranteed strategy.

**Human takeaway:** compare preserving two competitive five-card rows with upgrading front. A weaker front can be worthwhile when middle and back produce more total wins. Do not force this exact pattern when the dealt cards do not support it.

## Actual Expert example

Deal 3, population `balanced`: **8/9** row wins.

| Row | Physical cards | Category | Comparisons won |
| --- | --- | --- | ---: |
| Front | 3d-A Ah-A Tc-B | high card | 2/3 |
| Middle | 5s-A Js-A Qs-A 5s-B 7s-B | flush | 3/3 |
| Back | 2d-A 2c-B Qc-B Qd-B Qs-B | full house | 3/3 |

## Limits

- The leading combination comes from only 2 distinct dealer hands in this pilot. A perfect observed rate for a small subgroup is not a guaranteed future win.
- Combinations were selected by policies, not assigned randomly. Hand quality, opponent policy and exact ranks/kickers also affect outcomes.
- Different policies often reuse the same layout. Pooling them would overstate the amount of independent evidence.
- This is a retrospective descriptive extraction. No new simulation or human-play validation was performed.

Reproduce: `python -m evaluation.winning_patterns`. Detailed cards and opponents are in `dealer_winning_rounds.csv`; all winning and losing uses are summarized in `dealer_combination_summary.csv`.
