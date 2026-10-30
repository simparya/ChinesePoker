# Advanced dealer ruleset (25 rules: 6 recipes + 19 point-table lines)

Learned with the **scored full** learner from 12000 optimizer-labelled hands; validation regret 0.024 rows/hand vs the Monte Carlo optimizer (in-sample Q estimates; held-out tournament results are in outputs/results/REPORT.md).

Rules config: `{"num_decks": 2, "five_of_a_kind": "above_straight_flush", "wheel_straight": true, "duplicate_suit_flush": true, "foul_on_equal": false, "tie_winner": "dealer", "fouled_hand": "loses_all_rows", "reveal_opponent_hands_after_round": true}` (hash `311f116f`)

## How to use

1. Build one candidate arrangement with **each** recipe below. A recipe only ever considers **legal** arrangements (back ≥ middle ≥ front), so no candidate can foul.
2. Score each candidate: add up the points of its front, middle and back rows from the point table (rank = 2…10, J=11, Q=12, K=13, A=14; for pairs/trips/full houses use the rank of the pair/trips; for two pair the higher pair; for straights the top card; otherwise the highest card). Points are clipped to 0…100.
3. Play the candidate with the most points. If points tie, play the one from the recipe listed first.

## Recipes (candidates)

1. **McBcFc|FMB** — Among all legal arrangements, prefer in order: (1) strongest **middle hand type**; then (2) strongest **back hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
2. **FcBcMc|FBM** — Among all legal arrangements, prefer in order: (1) strongest **front hand type**; then (2) strongest **back hand type**; then (3) strongest **middle hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **back** (rank & kickers); then (6) strongest **middle** (rank & kickers).
3. **BcFcMc|FMB** — Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **front hand type**; then (3) strongest **middle hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
4. **FcMcBc|FMB** — Among all legal arrangements, prefer in order: (1) strongest **front hand type**; then (2) strongest **middle hand type**; then (3) strongest **back hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
5. **BcFcMc|BFM** — Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **front hand type**; then (3) strongest **middle hand type**; then (4) strongest **back** (rank & kickers); then (5) strongest **front** (rank & kickers); then (6) strongest **middle** (rank & kickers).
6. **BcMcFc|FMB** — Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **middle hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).

## Point table

Any hand type not listed scores 0 in that row.

- Front — High card: **-38 + 7 × rank**
- Front — Pair: **61 + 3 × rank**
- Front — Three of a kind: **100**
- Middle — High card: **-35 + 3 × rank**
- Middle — Pair: **6 + 2 × rank**
- Middle — Two pair: **27 + 3 × rank**
- Middle — Three of a kind: **70 + 1 × rank**
- Middle — Straight: **75 + 1 × rank**
- Middle — Flush: **78 + 1 × rank**
- Middle — Full house: **98**
- Middle — Four of a kind / Straight flush / Five of a kind: **100**
- Back — High card / Pair: **-2 + 1 × rank**
- Back — Two pair: **10 + 1 × rank**
- Back — Three of a kind: **24 + 1 × rank**
- Back — Straight: **29 + 1 × rank**
- Back — Flush: **13 + 3 × rank**
- Back — Full house: **63 + 2 × rank**
- Back — Four of a kind: **97**
- Back — Straight flush / Five of a kind: **100**

## Worked examples

Hand `5♦¹ 7♠¹ T♦¹ J♦¹ Q♣¹ A♣¹ A♠¹ 7♦² 7♥² 9♦² 9♠² T♦² A♣²` — candidate points: McBcFc|FMB: 235, FcBcMc|FBM: 230, BcFcMc|FMB: 268, FcMcBc|FMB: 230, BcFcMc|BFM: 262, BcMcFc|FMB: 235 → play **BcFcMc|FMB**:

```
Front : Q♣¹ 9♦² 9♠²   [Pair (Nines)]
Middle: 5♦¹ T♦¹ J♦¹ 7♦² T♦²   [Flush, Jack high]
Back  : 7♠¹ A♣¹ A♠¹ 7♥² A♣²   [Full house (Aces)]
```

Hand `3♥¹ 3♠¹ 8♦¹ 8♥¹ T♠¹ 2♦² 5♠² 6♥² 9♠² Q♥² Q♠² K♥² A♠²` — candidate points: McBcFc|FMB: 202, FcBcMc|FBM: 170, BcFcMc|FMB: 170, FcMcBc|FMB: 170, BcFcMc|BFM: 147, BcMcFc|FMB: 202 → play **McBcFc|FMB**:

```
Front : 8♦¹ 2♦² A♠²   [High card, Ace high]
Middle: 3♠¹ T♠¹ 5♠² 9♠² Q♠²   [Flush, Queen high]
Back  : 3♥¹ 8♥¹ 6♥² Q♥² K♥²   [Flush, King high]
```

Hand `2♦¹ 6♣¹ 7♦¹ 9♦¹ 2♥² 4♣² 4♥² 6♣² 6♠² 8♥² J♥² Q♠² K♣²` — candidate points: McBcFc|FMB: 122, FcBcMc|FBM: 111, BcFcMc|FMB: 142, FcMcBc|FMB: 111, BcFcMc|BFM: 138, BcMcFc|FMB: 142 → play **BcFcMc|FMB**:

```
Front : J♥² Q♠² K♣²   [High card, King high]
Middle: 7♦¹ 9♦¹ 4♣² 4♥² 8♥²   [Pair (Fours)]
Back  : 2♦¹ 6♣¹ 2♥² 6♣² 6♠²   [Full house (Sixes)]
```

