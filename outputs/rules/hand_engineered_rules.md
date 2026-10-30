# Hand_engineered dealer ruleset (5 rules)

Rules config: `{"num_decks": 2, "five_of_a_kind": "above_straight_flush", "wheel_straight": true, "duplicate_suit_flush": true, "foul_on_equal": false, "tie_winner": "dealer", "fouled_hand": "loses_all_rows", "reveal_opponent_hands_after_round": true}` (hash `311f116f`)

## How to use

1. Compute the hand facts listed in the glossary below (all are visible from your 13 cards).
2. Go down the rules **in order** and apply the first rule whose conditions all hold.
3. Arrange with that rule's recipe. Only **legal** arrangements (back ≥ middle ≥ front) are ever considered, so the result can never foul.
4. If two arrangements are still exactly tied after every step of the recipe, the rows have identical strength, so either choice scores the same; the program takes the first in its fixed enumeration order.

## Rules

1. **If** hand type of the best 5-card hand you can make is at least Full house → use recipe **BcMcFc|FMB**.
2. **If** hand type of the best 5-card hand you can make is at least Straight → use recipe **BcFcMc|FMB**.
3. **If** number of ranks held exactly twice is at least 3 → use recipe **BcFcMc|FMB**.
4. **If** number of ranks held exactly twice is at most 1 **and** number of ranks held exactly three times is exactly 0 → use recipe **BcMcFc|FMB**.
5. **Otherwise** → use recipe **BcFcMc|FMB**.

## Recipes

- **BcFcMc|FMB**: Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **front hand type**; then (3) strongest **middle hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).
- **BcMcFc|FMB**: Among all legal arrangements, prefer in order: (1) strongest **back hand type**; then (2) strongest **middle hand type**; then (3) strongest **front hand type**; then (4) strongest **front** (rank & kickers); then (5) strongest **middle** (rank & kickers); then (6) strongest **back** (rank & kickers).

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
Front : 5♦¹ J♦¹ Q♣¹   [High card, Queen high]
Middle: 7♠¹ T♦¹ 7♦² 7♥² T♦²   [Full house (Sevens)]
Back  : A♣¹ A♠¹ 9♦² 9♠² A♣²   [Full house (Aces)]
```

**Rule 2** fires for `3♥¹ 3♠¹ 8♦¹ 8♥¹ T♠¹ 2♦² 5♠² 6♥² 9♠² Q♥² Q♠² K♥² A♠²`:

```
Front : 8♦¹ 8♥¹ K♥²   [Pair (Eights)]
Middle: 3♥¹ 2♦² 6♥² Q♥² Q♠²   [Pair (Queens)]
Back  : 3♠¹ T♠¹ 5♠² 9♠² A♠²   [Flush, Ace high]
```

**Rule 3** fires for `4♣¹ 5♥¹ 7♠¹ 9♥¹ J♣¹ K♠¹ A♠¹ 6♣² 7♦² T♥² J♣² K♠² A♦²`:

```
Front : K♠¹ T♥² K♠²   [Pair (Kings)]
Middle: 5♥¹ 9♥¹ A♠¹ 6♣² A♦²   [Pair (Aces)]
Back  : 4♣¹ 7♠¹ J♣¹ 7♦² J♣²   [Two pair (Jacks)]
```

**Rule 5** fires for `2♠¹ 3♥¹ 6♠¹ 7♥¹ J♥¹ K♠¹ A♣¹ 2♦² 4♥² 8♦² 9♣² 9♦² Q♣²`:

```
Front : J♥¹ K♠¹ Q♣²   [High card, King high]
Middle: 6♠¹ 7♥¹ A♣¹ 4♥² 8♦²   [High card, Ace high]
Back  : 2♠¹ 3♥¹ 2♦² 9♣² 9♦²   [Two pair (Nines)]
```

