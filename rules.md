# Chinese Poker: the human playbook

**The aim:** win as many of the dealer's nine row comparisons as possible.
A good arrangement gives all three rows a chance. One spectacular back hand can
still lose the round if the other two rows are weak.

**Timing:** use **60 seconds as a practice target**, not a proven human decision
time. Hidden opponent cards mean no rules can guarantee a win. The timed routine
below is a proposed human shortcut; the bot's published performance does not
validate that shortcut.

## 1. Remember these six rules

1. **Make a legal hand first.** Front has 3 cards, middle 5, back 5. Back must be
   at least as strong as middle; middle must be at least as strong as front.
2. **Look for two useful five-card hands together.** Check for straights, flushes,
   full houses and quads before committing cards to the back. Do not sacrifice
   the middle automatically to make the back stronger.
3. **A front pair is useful when it is affordable.** Keep a pair in front if that
   still leaves useful, legal middle and back hands. Do not break two good
   five-card hands merely to force a front pair.
4. **Front trips need support.** Put trips in front only if BOTH five-card rows
   remain at least as strong. Trips in front do not guarantee a win: an opponent
   can have higher trips.
5. **Compare at most two layouts during practice.** Start with a balanced layout.
   Then try strengthening the middle without making the back illegal. Use this
   as a way to limit thinking time, not as a promise that you found the best layout.
6. **Stop improving before the deadline.** Recount 3-5-5, check every physical
   card is used once, and check back >= middle >= front. An invalid attempt is rejected; legal placement alone does not guarantee points.

## 2. A 60-second practice routine

| Time | What to do |
| --- | --- |
| 0-10 seconds | Sort by rank. Notice pairs/trips, five cards of one suit, and possible five-rank runs. |
| 10-30 seconds | Build one balanced layout. Preserve two useful five-card hands; use the three leftovers in front if legal. |
| 30-40 seconds | Try one alternative that strengthens the middle. Keep the first layout available so you can restore it. |
| 40-60 seconds | Choose one, then check card counts and row order. Stop the timer and record your actual time. |

If you cannot form a legal layout, record a failed or late attempt. Do not count
it as a successful 60-second decision. Learn the safe fallback below before
relying on a deadline; do not assume you can execute it in the final few seconds.

**Which of two layouts should I keep?** Prefer preserving two useful rows over
making just one row impressive. If you cannot judge the trade-off quickly, keep
the legal balanced layout you already have. This is a human heuristic, not an
exact way to calculate winning probabilities against hidden hands.

## 3. What the saved simple bot actually chooses

The current saved six-leaf tree reduces to this shorter, equivalent decision:

- **At least five cards share a suit:** use the balanced allocation recipe.
- **Otherwise, at most five cards are J/Q/K/A AND the hand contains all five
  different ranks of a straight:** use the balanced recipe.
- **Otherwise:** use the recipe that gives extra emphasis to the middle.

A straight can include A-2-3-4-5 or 10-J-Q-K-A. Duplicate ranks count once when
checking for a run. This summary was checked against the saved tree on 500
sampled hands; the original exported conditions remain available for reference.

**Important difference:** the bot still searches legal layouts to carry out its
chosen recipe exactly. A person following the six tips above is using an
approximation. The arithmetic and deterministic card-selection details are in
[the simple bot reference](outputs/rules/simple_rules.md), not required reading
for the timed practice routine.

## 4. Two real examples: one win, one weaker result

### Win the middle and back even when the front loses

In mixed-opponent test deal 2, the simple bot chose:

| Row | Cards | Hand | Comparisons won |
| --- | --- | --- | ---: |
| Front | 3-hearts A, 5-clubs B, J-clubs B | Jack-high | 0 of 3 |
| Middle | 6-spades A, 9-hearts A, 7-diamonds B, 8-diamonds B, 10-clubs B | Ten-high straight | 3 of 3 |
| Back | 2-diamonds A, 2-hearts A, Q-spades A, 2-clubs B, Q-diamonds B | Full house: twos over queens | 3 of 3 |

**Result: 6 of 9 comparisons won**, despite losing every front comparison. This
shows why protecting two useful five-card rows can matter more than forcing a
strong front. It is one observed result, not proof that the arrangement always
wins. Source: `outputs/results/tournament.csv`, deal 2, population `mixed`,
policy `simple`.

### A legal straight and flush can still lose a majority

In the pilot's first mixed-opponent test deal, the simple bot arranged:

| Row | Cards | Hand |
| --- | --- | --- |
| Front | 5-diamonds A, 10-clubs B, K-clubs B | King-high |
| Middle | J-spades A, 8-spades B, 9-clubs B, 10-diamonds B, Q-clubs B | Queen-high straight |
| Back | 3-hearts B, 5-hearts B, 8-hearts B, J-hearts B, A-hearts B | Ace-high flush |

A/B marks the physical deck copy. The hand has five hearts, so the simple bot
uses its balanced recipe. It leaves a high-card front while preserving a
straight and a flush. Forcing a pair of fives, eights, tens or jacks into front
would take cards out of those two five-card hands.

This layout was legal and won **4 of 9** comparisons: front 2, middle 1, back 1.
It did **not** win a majority. This is a real result, not a guaranteed-winning
example. Source: `outputs/results/tournament.csv`, deal 0, population `mixed`,
policy `simple`.

## 5. Safe fallback: arrange specific cards without searching every layout

This fallback is for **legal placement**, not strong play. It requires the
current convention that equal-strength rows are legal.

1. If you have three or more different ranks, put one card from each of the
   **three lowest different ranks** in front. With several copies, use the lowest
   suit in the order clubs, diamonds, hearts, spades, then copy A before B.
2. If the entire hand has only two ranks, put a pair of the lower rank in front,
   using different suits, plus one card of the higher rank. A physically possible
   13-card two-deck hand cannot have only one rank: there are at most eight copies.
3. Sort the ten remaining cards from low rank to high rank. Within a rank, sort
   clubs, diamonds, hearts, spades, then A before B. Keep identical face copies
   adjacent.
4. Deal those ten cards alternately into two piles: first card left, second
   right, third left, and so on. Each pile now has five cards.
5. Compare the piles using normal poker strength. Put the stronger pile at the
   back and the other in the middle. Equal piles can go either way under the
   current convention; for repeatable practice, put the left pile in the middle.
6. Recount the three rows and check legality before submitting.

The implementation is `agents/human_rules.py`. Tests cover 500 sampled hands
plus duplicate-heavy edge cases. On the existing 24-hand, six-population pilot,
this safety-only fallback averaged **0.813 rows out of nine**; it was weak.
That is a retrospective diagnostic on reused tables, not fresh confirmation.
**Do not mistake this fallback for the learned simple policy or a winning strategy.**

## 6. Rules you must confirm before a competition

- Two decks: copies A and B are different physical cards.
- Dealer wins tied row comparisons. Suit does not break ties.
- Front recognizes high card, pair and trips; no front straight or flush.
- Current provisional settings allow identical faces in a row, allow equal row
  strengths, and forbid five-of-a-kind rows. Change `config/rules.yaml` if the
  organizer confirms different conventions. The fallback is not offered for
  strict row-order settings.

For a company presentation, read [How the bot decides](docs/COMPANY_BRIEF.md).
For actual performance and confidence intervals, read
[the measured report](outputs/results/report.md).
