# Ifthen dealer ruleset (9 rules)

Pure IF-THEN decision list (no point table), kept as a comparison point.

Rules config: `{"num_decks": 2, "five_of_a_kind": "above_straight_flush", "wheel_straight": true, "duplicate_suit_flush": true, "foul_on_equal": false, "tie_winner": "dealer", "fouled_hand": "loses_all_rows", "reveal_opponent_hands_after_round": true}` (hash `311f116f`)

## How to use

1. Compute the hand facts listed in the glossary below (all are visible from your 13 cards).
2. Go down the rules **in order** and apply the first rule whose conditions all hold.
3. Arrange with that rule's recipe. Only **legal** arrangements (back ≥ middle ≥ front) are ever considered, so the result can never foul.
4. If two arrangements are still exactly tied after every step of the recipe, the rows have identical strength, so either choice scores the same; the program takes the first in its fixed enumeration order.

## Rules

1. **If** hand type of the best 5 of the remaining 8 cards after taking the best 5 is at least Two pair **and** number of suits with 5+ cards is at most 1 → use recipe **BcFcMc|FBM**.
2. **If** most cards held in one suit is at most 4 **and** 1 if five consecutive ranks are available, else 0 is at most 0 → use recipe **BcFcMc|FMB**.
3. **If** number of ranks held exactly twice is at least 4 **and** hand type of the best 5 of the remaining 8 cards after taking the best 5 is at most Two pair → use recipe **FcMcBc|FMB**.
4. **If** hand type of the best 5 of the remaining 8 cards after taking the best 5 is at least Three of a kind **and** number of ranks held exactly three times is at least 1 → use recipe **FcMcBc|FBM**.
5. **If** number of ranks held exactly three times is exactly 1 → use recipe **McFcBc|FBM**.
6. **If** number of ranks held exactly three times is at least 1 → use recipe **McBcFc|FBM**.
7. **If** hand type of the best 5 of the remaining 8 cards after taking the best 5 is at least Two pair → use recipe **BcMcFc|FMB**.
8. **If** rank of your second highest pair-or-better (-1 if none) is at least Queen → use recipe **FcMcBc|FMB**.
9. **Otherwise** → use recipe **McBcFc|FMB**.

## Recipes

- **BcFcMc|FBM**: Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **front hand type**; then (3) strongest **middle hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **back** (rank & kickers); then (6) strongest **middle** (rank & kickers).
- **BcFcMc|FMB**: Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **front hand type**; then (3) strongest **middle hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
- **BcMcFc|FMB**: Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **middle hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
- **FcMcBc|FBM**: Among all legal arrangements, prefer in order: (1) strongest **front hand type**; then (2) strongest **middle hand type**; then (3) strongest **back hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **back** (rank & kickers); then (6) strongest **middle** (rank & kickers).
- **FcMcBc|FMB**: Among all legal arrangements, prefer in order: (1) strongest **front hand type**; then (2) strongest **middle hand type**; then (3) strongest **back hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
- **McBcFc|FBM**: Among all legal arrangements, prefer in order: (1) strongest **middle hand type**; then (2) strongest **back hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **back** (rank & kickers); then (6) strongest **middle** (rank & kickers).
- **McBcFc|FMB**: Among all legal arrangements, prefer in order: (1) strongest **middle hand type**; then (2) strongest **back hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
- **McFcBc|FBM**: Among all legal arrangements, prefer in order: (1) strongest **middle hand type**; then (2) strongest **front hand type**; then (3) strongest **back hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **back** (rank & kickers); then (6) strongest **middle** (rank & kickers).

Hand types from weakest to strongest: High card, Pair, Two pair, Three of a kind, Straight, Flush, Full house, Four of a kind, Straight flush, Five of a kind.
A 3-card front can only be high card, pair or three of a kind.

## Glossary of hand facts

- `best5`: hand type of the best 5-card hand you can make
- `mid_after`: hand type of the best 5 of the remaining 8 cards after taking the best 5
- `front_after`: hand type of the 3 cards left after greedily building back then middle
- `pairs`: number of ranks held exactly twice
- `trips`: number of ranks held exactly three times
- `quads_plus`: number of ranks held four or more times
- `top_pair`: rank of your highest pair-or-better (-1 if none)
- `second_pair`: rank of your second highest pair-or-better (-1 if none)
- `high_card`: rank of your highest card
- `aces`: number of aces
- `max_suit`: most cards held in one suit
- `flush_suits`: number of suits with 5+ cards
- `straight`: 1 if five consecutive ranks are available, else 0
- `identical`: number of rank+suit cards held in both copies

## Worked examples

**Rule 1** fires for `5♦¹ 7♠¹ T♦¹ J♦¹ Q♣¹ A♣¹ A♠¹ 7♦² 7♥² 9♦² 9♠² T♦² A♣²`:

```
Front : Q♣¹ 9♦² 9♠²   [Pair (Nines)]
Middle: 5♦¹ T♦¹ J♦¹ 7♦² T♦²   [Flush, Jack high]
Back  : 7♠¹ A♣¹ A♠¹ 7♥² A♣²   [Full house (Aces)]
```

**Rule 2** fires for `2♦¹ 6♣¹ 7♦¹ 9♦¹ 2♥² 4♣² 4♥² 6♣² 6♠² 8♥² J♥² Q♠² K♣²`:

```
Front : J♥² Q♠² K♣²   [High card, King high]
Middle: 7♦¹ 9♦¹ 4♣² 4♥² 8♥²   [Pair (Fours)]
Back  : 2♦¹ 6♣¹ 2♥² 6♣² 6♠²   [Full house (Sixes)]
```

**Rule 3** fires for `2♦¹ 3♥¹ 4♦¹ T♥¹ J♥¹ Q♦¹ K♥¹ 3♠² 7♠² 9♠² T♥² J♥² Q♥²`:

```
Front : 3♥¹ 3♠² 9♠²   [Pair (Threes)]
Middle: 2♦¹ 4♦¹ Q♦¹ 7♠² Q♥²   [Pair (Queens)]
Back  : T♥¹ J♥¹ K♥¹ T♥² J♥²   [Flush, King high]
```

**Rule 4** fires for `3♦¹ 3♥¹ 3♠¹ 8♠¹ J♦¹ 2♦² 4♣² 4♦² 9♠² T♠² J♦² J♠² Q♦²`:

```
Front : 3♥¹ 4♣² 4♦²   [Pair (Fours)]
Middle: 3♠¹ 8♠¹ 9♠² T♠² J♠²   [Flush, Jack high]
Back  : 3♦¹ J♦¹ 2♦² J♦² Q♦²   [Flush, Queen high]
```

**Rule 5** fires for `4♥¹ 6♠¹ 8♣¹ T♦¹ T♥¹ T♠¹ 2♣² 4♦² 5♦² 5♠² 9♦² J♠² Q♠²`:

```
Front : 6♠¹ T♦¹ T♥¹   [Pair (Tens)]
Middle: 4♥¹ 2♣² 4♦² 5♦² 5♠²   [Two pair (Fives)]
Back  : 8♣¹ T♠¹ 9♦² J♠² Q♠²   [Straight, Queen high]
```

**Rule 6** fires for `4♦¹ 5♦¹ 9♥¹ J♣¹ J♦¹ K♥¹ 6♦² 6♠² 8♣² 9♦² 9♠² J♥² A♣²`:

```
Front : K♥¹ 8♣² A♣²   [High card, Ace high]
Middle: 4♦¹ 5♦¹ 9♥¹ 9♦² 9♠²   [Three of a kind (Nines)]
Back  : J♣¹ J♦¹ 6♦² 6♠² J♥²   [Full house (Jacks)]
```

**Rule 7** fires for `3♥¹ 3♠¹ 8♦¹ 8♥¹ T♠¹ 2♦² 5♠² 6♥² 9♠² Q♥² Q♠² K♥² A♠²`:

```
Front : 8♦¹ 2♦² A♠²   [High card, Ace high]
Middle: 3♠¹ T♠¹ 5♠² 9♠² Q♠²   [Flush, Queen high]
Back  : 3♥¹ 8♥¹ 6♥² Q♥² K♥²   [Flush, King high]
```

**Rule 8** fires for `2♥¹ 8♣¹ 8♥¹ T♦¹ J♠¹ Q♣¹ Q♠¹ A♣¹ 4♦² 6♥² 7♠² K♣² K♦²`:

```
Front : 8♣¹ 8♥¹ A♣¹   [Pair (Eights)]
Middle: T♦¹ J♠¹ Q♣¹ Q♠¹ 7♠²   [Pair (Queens)]
Back  : 2♥¹ 4♦² 6♥² K♣² K♦²   [Pair (Kings)]
```

**Rule 9** fires for `3♦¹ 3♠¹ 5♦¹ 6♣¹ T♣¹ K♦¹ 2♠² 3♣² 3♦² 9♣² T♠² J♥² Q♥²`:

```
Front : 5♦¹ 6♣¹ T♣¹   [High card, Ten high]
Middle: K♦¹ 9♣² T♠² J♥² Q♥²   [Straight, King high]
Back  : 3♦¹ 3♠¹ 2♠² 3♣² 3♦²   [Four of a kind (Threes)]
```

