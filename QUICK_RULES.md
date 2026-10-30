# Chinese Poker: quick playing rules

**Goal:** win the most row comparisons out of nine. Dealer wins ties.

1. **Stay legal:** front 3 cards, middle 5, back 5. Keep **back >= middle >= front**. Use each physical card once.
2. **Judge all three rows together:** do not improve the back automatically if it weakens the other two rows.
3. **Compare keeping trips in the middle:** do not break them just to make a back flush. Choose the option that improves the whole arrangement; neither option always wins.
4. **Keep a front pair when affordable:** compare its benefit with the cost of breaking a middle straight or back flush.
5. **Use front trips only with support:** both five-card rows must remain at least as strong. Higher opponent trips can still beat them.
6. **Make a final check:** count 3-5-5, check row strength order, and confirm no physical card is repeated.

**How the Expert bot decides:** it tests every legal arrangement against the same simulated opponent tables, then chooses the highest estimated total row wins.

This checklist guides human comparisons; it does not reproduce the bot's calculations or guarantee a win.
