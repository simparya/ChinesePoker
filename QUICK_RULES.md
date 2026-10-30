# Chinese Poker: practical strategy with examples

For the two-deck, nine-comparison format. These examples illustrate trade-offs;
they are not a human-tested winning system. Opponent cards remain unknown.

**Card key:** `T` = 10; `c/d/h/s` = clubs/diamonds/hearts/spades. Each A/B table
rearranges the **same 13 cards**; A and B name layouts, not deck copies. The full layouts show different card faces, so deck-copy labels are omitted.

## 1. Improve two rows before polishing one

**What to do:** compare the strongest-back layout with a layout that spreads
strength. Do not pick a full house automatically just because it beats a flush.

| Layout | Front | Middle | Back |
| --- | --- | --- | --- |
| A | `6c Jc Jh` — pair of jacks | `9h 3h 5h 8h Kh` — king-high flush | `2s 9s Ks Js Qs` — king-high flush |
| B | `2s 3h 5h` — five-high | `9h 9s 6c 8h Qs` — pair of nines | `Ks Jc Jh Js Kh` — full house, jacks over kings |

**Decision:** B upgrades back from flush to full house, but gives up a front pair
and a middle flush. Favor A when those two sacrifices seem likely to cost more
comparisons than the back upgrade gains. B can still be better against opponents
with strong flushes and weak front/middle rows.

## 2. Do not automatically break middle trips for a back flush

**What to do:** identify exactly what survives after you move the suited cards.
Trips are worth preserving when losing their middle-row advantage costs more
than you gain elsewhere.

| Layout | Front | Middle | Back |
| --- | --- | --- | --- |
| A | `2h 4d 6s` — six-high | `7h 7c 7d Kh Ah` — three sevens | `8h 9d Tc Js Qd` — queen-high straight |
| B | `4d 6s Js` — jack-high | `7c 7d 9d Tc Qd` — pair of sevens | `2h 7h 8h Kh Ah` — ace-high flush |

**Decision:** B improves back and front, but drops middle from trips to a pair.
If opponents' middle rows are often two pair, A beats those rows while B loses
them. If they usually have only middle pairs below sevens, B may retain those wins and
make its flush upgrade more worthwhile. These are conditional judgments, not
predictions that the next opponents will repeat their history.

## 3. A front pair can be too expensive

**What to do:** before moving a pair forward, name the complete hands you would
break. Do not evaluate the front improvement by itself.

| Layout | Front | Middle | Back |
| --- | --- | --- | --- |
| A | `5d Tc Kc` — king-high | `8s 9c Td Js Qc` — queen-high straight | `3h 5h 8h Jh Ah` — ace-high flush |
| B | `5d 8h 8s` — pair of eights | `3h 5h 9c Tc Td` — pair of tens | `Js Jh Qc Kc Ah` — pair of jacks |

**Decision:** B creates a front pair by removing an eight from both the straight
and the flush. That is a substantial two-row cost. Keep A unless you have a
specific reason to expect B's front gain to outweigh both losses; "a front pair
is always best" is the wrong shortcut.

## 4. Avoid paying a lot for a tiny back improvement

**What to do:** distinguish a meaningful upgrade from merely improving a kicker.
Ask which opposing hands the upgrade would actually beat.

| Layout | Front | Middle | Back |
| --- | --- | --- | --- |
| A | `Ac Ad 3c` — pair of aces | `8c 8d 8h 4d Ks` — three eights | `Qc Qd Qh Qs Kd` — four queens, king kicker |
| B | `Ad Kd 3c` — ace-high | `8c 8d 8h 4d Ks` — unchanged | `Qc Qd Qh Qs Ac` — four queens, ace kicker |

**Decision:** B spends a front ace pair to improve only the kicker behind four
queens. That kicker changes the comparison only against another four-queens
hand, which is possible with two decks. It does not help against lower quads,
higher quads, or other categories. Consider that narrow back benefit before
giving up the broader front improvement. Do not assume equal quads are impossible.

## 5. Ignore unchanged rows when comparing layouts

**What to do:** when back stays exactly the same, decide only whether the front
gain is worth the middle loss.

| Layout | Front | Middle | Back |
| --- | --- | --- | --- |
| A | `8c 8d 3c` — pair of eights | `Ac Ad Kc Kd 4h` — aces and kings | `Qc Qd Qh 9c 9d` — queens full of nines |
| B | `Ac Ad 3c` — pair of aces | `8c 8d Kc Kd 4h` — kings and eights | `Qc Qd Qh 9c 9d` — unchanged |

**Decision:** B strengthens front but weakens middle. Against a front pair of
queens and a middle two pair of aces/queens, A wins middle and loses front; B
wins front and loses middle. You have moved one win, not created an extra win.
Choose based on the other opponents too, not merely the attractive ace pair.

## 6. Exploit repeated habits, not one memorable hand

**What to do:** after each reveal, note whether each player tends to sacrifice
front, concentrate on back, or preserve middle. Treat a few observations as clues,
not certainty.

**Example:** one opponent shows a high-card front in four of five observed
rounds. A cheap front pair may be useful against that player. In example 3,
however, the pair is expensive: it destroys two stronger rows. Do not use the
opponent's weak-front habit as a reason to make that sacrifice automatically.
If another opponent repeatedly fields front pairs, compare putting more strength
into your five-card rows rather than entering a costly front-pair contest.

## 7. Count gains across all three opponents

**What to do:** count potential row wins, not the number of impressive hands or
the satisfaction of beating one strong opponent.

**Hypothetical illustration, not a forecast:** suppose layout A wins 2 front,
2 middle and 1 back comparison: **5 total**. Layout B wins 0 front, 1 middle and
all 3 back comparisons: **4 total**. A is better for this objective even though
B sweeps back. Before the reveal, these counts must be estimates; do not pretend
you know the hidden hands.

## 8. Spend less to beat a tie when you are the dealer

**What to do:** remember that the same matching strength has different value for
the dealer and an opponent. A copy from the other deck does not break the tie.

**Example:** `Ac Ad 3h` and `As Ah 3d` are equal front hands: pair of aces,
three kicker. If you are the dealer, you already win that comparison. Spending a
useful card to improve the kicker adds no win against that particular hand.
If you face the dealer, the same tie is a loss, so improving the kicker can matter.
This example assumes that opposing row; before reveal, it is only one possible
scenario, not known information.

**Fast decision:** keep two layouts visible. Say: **"What does this change in
front, middle and back—and against how many opponents?"** Prefer the better
whole-table trade-off, not a fixed command such as "always keep middle trips."
