# Dealer Rules: How to Set Your 13 Cards

These rules tell the dealer how to place 13 cards into three legs to **win as many legs as possible** against the other players. They need no counting or points: you set the cards one of four ways, and 9 yes/no questions tell you which way to play. Evidence that they work is at the end.

## The basics

- You have three legs: the **strongest leg** (5 cards), the **middle leg** (5 cards) and the **weakest leg** (3 cards).
- They must go strongest to weakest: the strongest leg must be at least as good as the middle leg, and the middle leg at least as good as the weakest leg. Equal is fine.
- Each of your legs is compared with the same leg of each opponent. With three opponents that is 9 legs. **The dealer wins ties.** The aim is to win as many of the 9 as you can.
- Kinds of hands, weakest to strongest: No pair, Pair, Two pair, Three of a kind, Straight, Flush, Full house, Four of a kind, Straight flush, Five of a kind. The weakest leg has only 3 cards, so it can only be no pair, a pair or three of a kind.
- With two decks you may hold two identical cards. Treat them as the same card. In the examples **T means 10**, and the small ¹ or ² only shows which deck a card came from.

## Step 1 — The four ways to set your cards

Each way is a short recipe. Follow the steps in order, and always keep the legs strongest to weakest. You only need to set up a way when a question in Step 2 asks about it.

### Way 1 — Middle leg first

1. Make the best kind of hand you can in the **middle leg**.
2. Without making that worse, make the best kind of hand you can in the **strongest leg**.
3. Without making either of those worse, make the best kind of hand you can in the **weakest leg** (three of a kind if you can, otherwise a pair).
4. Now swap cards around, keeping each leg's kind of hand the same, so the **weakest leg** gets the highest pair and highest cards it can, then the **middle leg**. The **strongest leg** gets what is left.

### Way 2 — Weakest leg first, then strongest

1. Make the best kind of hand you can in the **weakest leg** (three of a kind if you can, otherwise a pair).
2. Without making that worse, make the best kind of hand you can in the **strongest leg**.
3. Without making either of those worse, make the best kind of hand you can in the **middle leg**.
4. Now swap cards around, keeping each leg's kind of hand the same, so the **weakest leg** gets the highest pair and highest cards it can, then the **strongest leg**. The **middle leg** gets what is left.

### Way 3 — Strongest leg first

1. Make the best kind of hand you can in the **strongest leg**.
2. Without making that worse, make the best kind of hand you can in the **weakest leg** (three of a kind if you can, otherwise a pair).
3. Without making either of those worse, make the best kind of hand you can in the **middle leg**.
4. Now swap cards around, keeping each leg's kind of hand the same, so the **weakest leg** gets the highest pair and highest cards it can, then the **middle leg**. The **strongest leg** gets what is left.

### Way 4 — Weakest leg first, then middle

1. Make the best kind of hand you can in the **weakest leg** (three of a kind if you can, otherwise a pair).
2. Without making that worse, make the best kind of hand you can in the **middle leg**.
3. Without making either of those worse, make the best kind of hand you can in the **strongest leg**.
4. Now swap cards around, keeping each leg's kind of hand the same, so the **weakest leg** gets the highest pair and highest cards it can, then the **middle leg**. The **strongest leg** gets what is left.

Often two or more ways end up with the same cards. That is normal.

Keeping the legs in order always comes first. That is why the weakest leg sometimes cannot take your highest pair: if the middle leg could not beat it, the hand would be out of order.

## Step 2 — Answer the questions

Start at **Q1** and follow the arrows until you reach **play Way …**. Then play that setup.

**Q1.** Set the cards **Way 1**. Is the key card of its weakest leg **King or higher**? (Key card = the pair's rank if it has a pair, otherwise its highest card.)  
  Yes → go to Q2. No → go to Q5.

**Q2.** Set the cards **Way 1**. Is its strongest leg **Straight or better**?  
  Yes → **play Way 1**. No → go to Q3.

**Q3.** Set the cards **Way 3**. Is its strongest leg **Full house or better**?  
  Yes → go to Q4. No → **play Way 4**.

**Q4.** Set the cards **Way 2**. Is its strongest leg **Straight or better**?  
  Yes → **play Way 1**. No → **play Way 3**.

**Q5.** Set the cards **Way 1**. Is its weakest leg **Pair or better**?  
  Yes → **play Way 1**. No → go to Q6.

**Q6.** Set the cards **Way 2**. Is its middle leg **Three of a kind or better**?  
  Yes → **play Way 2**. No → go to Q7.

**Q7.** Set the cards **Way 1**. Is its middle leg **Three of a kind or better**?  
  Yes → go to Q8. No → go to Q9.

**Q8.** Set the cards **Way 4**. Is its middle leg **Two pair or better**?  
  Yes → **play Way 4**. No → **play Way 1**.

**Q9.** Set the cards **Way 2**. Is its strongest leg **Straight or better**?  
  Yes → **play Way 2**. No → **play Way 4**.

The same questions as a diagram:

```mermaid
flowchart TD
  N0{"Q1: Way 1: weakest-leg key card King+?"}
  N1{"Q5: Way 1: weakest leg Pair or better?"}
  N2{"Q6: Way 2: middle leg Three of a kind or better?"}
  N3{"Q7: Way 1: middle leg Three of a kind or better?"}
  N4{"Q9: Way 2: strongest leg Straight or better?"}
  N5(["Play Way 4"])
  N6(["Play Way 2"])
  N7{"Q8: Way 4: middle leg Two pair or better?"}
  N8(["Play Way 1"])
  N9(["Play Way 4"])
  N10(["Play Way 2"])
  N11(["Play Way 1"])
  N12{"Q2: Way 1: strongest leg Straight or better?"}
  N13{"Q3: Way 3: strongest leg Full house or better?"}
  N14(["Play Way 4"])
  N15{"Q4: Way 2: strongest leg Straight or better?"}
  N16(["Play Way 3"])
  N17(["Play Way 1"])
  N18(["Play Way 1"])
  N0 -->|Yes| N12
  N0 -->|No| N1
  N1 -->|Yes| N11
  N1 -->|No| N2
  N2 -->|Yes| N10
  N2 -->|No| N3
  N3 -->|Yes| N7
  N3 -->|No| N4
  N4 -->|Yes| N6
  N4 -->|No| N5
  N7 -->|Yes| N9
  N7 -->|No| N8
  N12 -->|Yes| N18
  N12 -->|No| N13
  N13 -->|Yes| N15
  N13 -->|No| N14
  N15 -->|Yes| N17
  N15 -->|No| N16
```

## Examples

Real hands, followed through the questions. Each one was checked against the program.

### Example 1

Your cards: `2♦¹ 2♥¹ 3♣¹ 4♦¹ 7♦¹ 7♥¹ T♥¹ 3♦² 3♥² 5♠² 7♦² 8♦² J♥²`

- **Q1** Way 1: weakest-leg key card King+? Way 1 puts `3♣¹ 3♦² 5♠²` (Pair (Threes)) there. → **No**
- **Q5** Way 1: weakest leg Pair or better? Way 1 puts `3♣¹ 3♦² 5♠²` (Pair (Threes)) there. → **Yes**

**Play Way 1:**

| Leg | Cards | Kind of hand |
|---|---|---|
| Strongest leg | 2♥¹ 7♥¹ T♥¹ 3♥² J♥² | Flush, Jack high |
| Middle leg | 2♦¹ 4♦¹ 7♦¹ 7♦² 8♦² | Flush, Eight high |
| Weakest leg | 3♣¹ 3♦² 5♠² | Pair (Threes) |

### Example 2

Your cards: `4♣¹ 9♠¹ T♥¹ J♠¹ K♥¹ K♠¹ A♦¹ 2♥² 3♦² 3♠² 7♦² 9♠² K♣²`

- **Q1** Way 1: weakest-leg key card King+? Way 1 puts `T♥¹ J♠¹ A♦¹` (No pair, Ace high) there. → **Yes**
- **Q2** Way 1: strongest leg Straight or better? Way 1 puts `4♣¹ K♥¹ K♠¹ 2♥² K♣²` (Three of a kind (Kings)) there. → **No**
- **Q3** Way 3: strongest leg Full house or better? Way 3 puts `K♥¹ K♠¹ 3♦² 3♠² K♣²` (Full house (Kings)) there. → **Yes**
- **Q4** Way 2: strongest leg Straight or better? Way 2 puts `T♥¹ J♠¹ K♥¹ K♠¹ K♣²` (Three of a kind (Kings)) there. → **No**

**Play Way 3:**

| Leg | Cards | Kind of hand |
|---|---|---|
| Strongest leg | K♥¹ K♠¹ 3♦² 3♠² K♣² | Full house (Kings) |
| Middle leg | 4♣¹ 9♠¹ 2♥² 7♦² 9♠² | Pair (Nines) |
| Weakest leg | T♥¹ J♠¹ A♦¹ | No pair, Ace high |

### Example 3

Your cards: `T♥¹ T♠¹ J♣¹ J♠¹ K♠¹ 3♥² 4♥² 8♥² T♦² J♦² Q♣² Q♦² K♦²`

- **Q1** Way 1: weakest-leg key card King+? Way 1 puts `3♥² 4♥² 8♥²` (No pair, Eight high) there. → **No**
- **Q5** Way 1: weakest leg Pair or better? Way 1 puts `3♥² 4♥² 8♥²` (No pair, Eight high) there. → **No**
- **Q6** Way 2: middle leg Three of a kind or better? Way 2 puts `T♥¹ T♠¹ 3♥² 4♥² T♦²` (Three of a kind (Tens)) there. → **Yes**

**Play Way 2:**

| Leg | Cards | Kind of hand |
|---|---|---|
| Strongest leg | J♣¹ J♠¹ J♦² Q♣² Q♦² | Full house (Jacks) |
| Middle leg | T♥¹ T♠¹ 3♥² 4♥² T♦² | Three of a kind (Tens) |
| Weakest leg | K♠¹ 8♥² K♦² | Pair (Kings) |

### Example 4

Your cards: `2♥¹ 3♥¹ 6♦¹ 8♠¹ 9♣¹ J♠¹ K♠¹ A♥¹ 2♠² 6♠² T♦² K♥² A♣²`

- **Q1** Way 1: weakest-leg key card King+? Way 1 puts `9♣¹ J♠¹ T♦²` (No pair, Jack high) there. → **No**
- **Q5** Way 1: weakest leg Pair or better? Way 1 puts `9♣¹ J♠¹ T♦²` (No pair, Jack high) there. → **No**
- **Q6** Way 2: middle leg Three of a kind or better? Way 2 puts `3♥¹ 8♠¹ 9♣¹ A♥¹ A♣²` (Pair (Aces)) there. → **No**
- **Q7** Way 1: middle leg Three of a kind or better? Way 1 puts `6♦¹ 8♠¹ K♠¹ 6♠² K♥²` (Two pair (Kings)) there. → **No**
- **Q9** Way 2: strongest leg Straight or better? Way 2 puts `2♥¹ 6♦¹ 2♠² 6♠² T♦²` (Two pair (Sixes)) there. → **No**

**Play Way 4:**

| Leg | Cards | Kind of hand |
|---|---|---|
| Strongest leg | 2♥¹ 3♥¹ 6♦¹ 2♠² 6♠² | Two pair (Sixes) |
| Middle leg | 8♠¹ 9♣¹ A♥¹ T♦² A♣² | Pair (Aces) |
| Weakest leg | J♠¹ K♠¹ K♥² | Pair (Kings) |

## Why you can trust these rules

### How they were made

1. **A computer found the best possible setup for each hand.** For a dealer's 13 cards there are 72,072 ways to split them into the three legs. The computer checked every one, threw out the ones that break the order rule, and dealt thousands of possible opponent hands to see which setup wins the most legs on average. This computer dealer is the benchmark.
2. **The rules were learned from 12,000 hands** that the computer had solved. The learning was only allowed to use a few fixed ways of setting the cards and yes/no questions a dealer can answer by looking at the cards, so the result stays easy to follow.
3. **The size of the rule list was chosen on 4,000 different hands.** More questions only help a little, so the list was kept short.
4. **The final rules were tested on 4,000 brand-new deals** (4 players each) that were never used to make or choose them. They were tested against 12 different opponent styles. Four of those styles were **never seen while the rules were made**, to check that the rules still work against players who behave differently. (An earlier draft was compared on a separate set of deals; the final rules were then chosen on the practice hands only and tested here.)

### Results: legs won by the dealer out of 9, on the new deals

| Dealer strategy | All 12 opponent styles | The 4 never-seen styles |
|---|---|---|
| Computer checking every setup (benchmark) | 5.54 | 5.01 |
| **These rules** | 5.40 | 4.83 |
| Points-chart version (needs adding up) | 5.44 | 4.93 |
| Older if-then rules (harder to read) | 5.37 | 4.85 |
| Keep all legs even (simple habit) | 5.06 | 4.37 |
| Always put the best hand in the strongest leg | 4.12 | 3.71 |
| Random legal setup | 1.32 | 0.54 |

In plain terms: these rules win about **5.4 of the 9 legs** per deal. That is only **0.13 legs per deal less than the computer** that checks every setup, and **1.3 legs per deal more** than always putting your best hand in the strongest leg.

**They never broke the order rule** in 120,000 test hands, including 20,000 hands full of identical cards.

### Against each opponent style

“Behind the computer” is how many fewer legs per deal these rules win than the benchmark, with the range it falls in 95 times out of 100 (both were played on exactly the same deals).

| Opponents | These rules | Computer | Behind the computer |
|---|---|---|---|
| Random (any legal setup) | 8.54 | 8.59 | 0.04 (between 0.03 and 0.06) |
| Puts the best hand in the strongest leg first | 5.67 | 5.79 | 0.13 (between 0.10 and 0.15) |
| Keeps all three legs evenly strong | 4.95 | 5.12 | 0.17 (between 0.15 and 0.19) |
| Makes the weakest leg as strong as possible | 5.23 | 5.30 | 0.07 (between 0.05 and 0.10) |
| Makes the middle leg as strong as possible | 5.35 | 5.45 | 0.10 (between 0.07 and 0.12) |
| Computer-optimised players | 4.38 | 4.55 | 0.17 (between 0.14 and 0.19) |
| Mixed table: three of the stronger styles | 4.99 | 5.15 | 0.16 (between 0.14 and 0.18) |
| Mixed table: three of the weaker styles | 6.40 | 6.47 | 0.07 (between 0.05 and 0.09) |
| **New style:** sensible but sloppy | 4.78 | 4.96 | 0.18 (between 0.16 and 0.21) |
| **New style:** always a pair in the weakest leg | 5.14 | 5.38 | 0.24 (between 0.21 and 0.27) |
| **New style:** computer player with different beliefs | 4.58 | 4.68 | 0.10 (between 0.08 and 0.12) |
| **New style:** a mix of the three new styles | 4.82 | 5.01 | 0.19 (between 0.17 and 0.21) |

The rules give up the most against **new style: always a pair in the weakest leg** (0.24 legs per deal) and the least against **random (any legal setup)**.

### Other things the testing showed

- **Thinking harder stops helping quickly.** The computer dealer did just as well looking at 500 possible opponent hands as at 20,000 (difference at most 0.011 legs). So the benchmark is not being held back by computer time.
- **Don't assume everyone plays the same way.** A computer dealer that assumed all opponents play randomly won 8.76 legs against random players, but only 4.23 against strong players. One that assumed a mix of styles won 4.49 against strong players. These rules were built assuming a mix of styles.
- **Watching your opponents can add more.** When the computer dealer learned each opponent's habits from the cards they showed, it won up to 0.26 more legs per deal. These rules are fixed and do not do this, so an experienced dealer who reads the table may do even better.
- **The questions matter.** On the practice hands, always playing one single way (the best one, Way 1) fell 0.29 legs per deal short of the computer. The 9 questions cut that to 0.10.

## Things to know

- These rules assume: equal legs are allowed, five of a kind beats a straight flush, A-2-3-4-5 is a straight, and five cards of one suit count as a flush even if two are identical. If the competition says otherwise, the rules must be rebuilt.
- The opponents in testing were computer players with many different styles, including four the rules never saw. Real people may still play differently.

## For programmers

Generated by `python main.py dealer-rules` (learn, test, write) or `python main.py rulebook` (write only) from `outputs/rules/dealer_rules.json`, the exact rules the code runs. Ways 1–4 are `McBcFc|FMB`, `FcBcMc|FBM`, `BcFcMc|FMB`, `FcMcBc|FMB` in `agents/rule_distiller.py` (`template_layout`); the questions are `FlowchartRuleSet` nodes. Test results: `outputs/results/dealer_tournament.csv`, `dealer_legality.csv`, `flowchart_sweep.csv`. The points-chart and other versions are in `outputs/rules/`.
