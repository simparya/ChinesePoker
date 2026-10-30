# Simple dealer ruleset (9 rules: 3 recipes + 6 point-table lines)

Learned with the **scored mini** learner from 12000 optimizer-labelled hands; validation regret 0.107 rows/hand vs the Monte Carlo optimizer (in-sample Q estimates; held-out tournament results are in outputs/results/REPORT.md).

Rules config: `{"num_decks": 2, "five_of_a_kind": "above_straight_flush", "wheel_straight": true, "duplicate_suit_flush": true, "foul_on_equal": false, "tie_winner": "dealer", "fouled_hand": "loses_all_rows", "reveal_opponent_hands_after_round": true}` (hash `311f116f`)

## How to use

1. Build one candidate arrangement with **each** recipe below. A recipe only ever considers **legal** arrangements (back ≥ middle ≥ front), so no candidate can foul.
2. Score each candidate: add up the points of its front, middle and back rows from the point table (rank = 2…10, J=11, Q=12, K=13, A=14; for pairs/trips/full houses use the rank of the pair/trips; for two pair the higher pair; for straights the top card; otherwise the highest card). Points are clipped to 0…100.
3. Play the candidate with the most points. If points tie, play the one from the recipe listed first.

## Recipes (candidates)

1. **McBcFc|FMB** — Among all legal arrangements, prefer in order: (1) strongest **middle hand type**; then (2) strongest **back hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
2. **BcFcMc|FMB** — Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **front hand type**; then (3) strongest **middle hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
3. **FcMcBc|FBM** — Among all legal arrangements, prefer in order: (1) strongest **front hand type**; then (2) strongest **middle hand type**; then (3) strongest **back hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **back** (rank & kickers); then (6) strongest **middle** (rank & kickers).

## Point table

Any hand type not listed scores 0 in that row.

- Front — High card: **-38 + 7 × rank**
- Front — Pair / Three of a kind: **62 + 2 × rank**
- Middle — High card / Pair / Two pair: **19 + 2 × rank**
- Middle — Three of a kind / Straight / Flush / Full house / Four of a kind / Straight flush / Five of a kind: **76 + 1 × rank**
- Back — High card / Pair / Two pair / Three of a kind / Straight / Flush: **13 + 3 × rank**
- Back — Full house / Four of a kind / Straight flush / Five of a kind: **69 + 2 × rank**

## Worked examples

Hand `5♦¹ 7♠¹ T♦¹ J♦¹ Q♣¹ A♣¹ A♠¹ 7♦² 7♥² 9♦² 9♠² T♦² A♣²` — candidate points: McBcFc|FMB: 226, BcFcMc|FMB: 264, FcMcBc|FBM: 212 → play **BcFcMc|FMB**:

```
Front : Q♣¹ 9♦² 9♠²   [Pair (Nines)]
Middle: 5♦¹ T♦¹ J♦¹ 7♦² T♦²   [Flush, Jack high]
Back  : 7♠¹ A♣¹ A♠¹ 7♥² A♣²   [Full house (Aces)]
```

Hand `3♥¹ 3♠¹ 8♦¹ 8♥¹ T♠¹ 2♦² 5♠² 6♥² 9♠² Q♥² Q♠² K♥² A♠²` — candidate points: McBcFc|FMB: 200, BcFcMc|FMB: 176, FcMcBc|FBM: 176 → play **McBcFc|FMB**:

```
Front : 8♦¹ 2♦² A♠²   [High card, Ace high]
Middle: 3♠¹ T♠¹ 5♠² 9♠² Q♠²   [Flush, Queen high]
Back  : 3♥¹ 8♥¹ 6♥² Q♥² K♥²   [Flush, King high]
```

Hand `2♦¹ 6♣¹ 7♦¹ 9♦¹ 2♥² 4♣² 4♥² 6♣² 6♠² 8♥² J♥² Q♠² K♣²` — candidate points: McBcFc|FMB: 111, BcFcMc|FMB: 161, FcMcBc|FBM: 124 → play **BcFcMc|FMB**:

```
Front : J♥² Q♠² K♣²   [High card, King high]
Middle: 7♦¹ 9♦¹ 4♣² 4♥² 8♥²   [Pair (Fours)]
Back  : 2♦¹ 6♣¹ 2♥² 6♣² 6♠²   [Full house (Sixes)]
```

