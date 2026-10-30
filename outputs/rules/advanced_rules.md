# Advanced dealer rules

Experimental, not proven optimal. Training assumptions:
```json
{
  "seed": 10413,
  "training_deals": 96,
  "budget": 16,
  "rules": {
    "five_of_a_kind": "forbidden",
    "duplicate_faces": "allow",
    "equal_rows_legal": true
  },
  "mixture": {
    "random": 0.2,
    "greedy": 0.2,
    "balanced": 0.2,
    "front": 0.2,
    "middle": 0.2
  },
  "seconds": 58.71169422800085
}
```

Rows below are FRONT (3), MIDDLE (5), BACK (5). Use physical copy IDs to distinguish duplicates.
Only consider non-fouling partitions. Hand strength means category, then standard kickers; suits do not break ties.
Encode a rank as category + kicker1/15 + kicker2/225 + ... (high card category 0 through five-of-a-kind 9, if enabled).
For every exact tie, sort the 13 physical IDs, then select the lexicographically smallest front-index tuple, then middle-index tuple.
These rules specify exact cards via deterministic layout selection, but scanning all legal partitions can be too slow for unaided humans. Manual simplification is NOT validated.

1. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window <= 4.5 AND distinct_ranks <= 8.5 AND high_cards <= 3**: Choose the strongest legal back, then strongest front, then strongest middle. Use the specified tie-break above to choose the actual physical cards.
2. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window <= 4.5 AND distinct_ranks <= 8.5 AND high_cards > 3**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
3. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window <= 4.5 AND distinct_ranks > 8.5 AND high_cards <= 4.5**: Maximize front/4 + 2*middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
4. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window <= 4.5 AND distinct_ranks > 8.5 AND high_cards > 4.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
5. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window > 4.5 AND high_cards <= 3.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
6. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window > 4.5 AND high_cards > 3.5 AND distinct_ranks <= 9.5**: Maximize front/4 + 2*middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
7. **max_suit_count <= 4.5 AND high_cards <= 5.5 AND straight_window > 4.5 AND high_cards > 3.5 AND distinct_ranks > 9.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
8. **max_suit_count <= 4.5 AND high_cards > 5.5**: Maximize front/4 + 2*middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
9. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces <= 1.5 AND pairs <= 1.5 AND high_cards <= 3.5 AND max_suit_count <= 5.5 AND distinct_ranks <= 9.5**: Maximize front/4 + 2*middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
10. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces <= 1.5 AND pairs <= 1.5 AND high_cards <= 3.5 AND max_suit_count <= 5.5 AND distinct_ranks > 9.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
11. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces <= 1.5 AND pairs <= 1.5 AND high_cards <= 3.5 AND max_suit_count > 5.5**: Choose the strongest legal back, then strongest front, then strongest middle. Use the specified tie-break above to choose the actual physical cards.
12. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces <= 1.5 AND pairs <= 1.5 AND high_cards > 3.5 AND straight_window <= 4.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
13. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces <= 1.5 AND pairs <= 1.5 AND high_cards > 3.5 AND straight_window > 4.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
14. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces <= 1.5 AND pairs > 1.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
15. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces > 1.5 AND high_cards <= 3.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
16. **max_suit_count > 4.5 AND pairs <= 3.5 AND duplicate_faces > 1.5 AND high_cards > 3.5**: Maximize 2*front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
17. **max_suit_count > 4.5 AND pairs > 3.5 AND high_cards <= 4.5 AND max_suit_count <= 5.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
18. **max_suit_count > 4.5 AND pairs > 3.5 AND high_cards <= 4.5 AND max_suit_count > 5.5**: Maximize front/4 + middle/9 + back/9 hand-strength units. Use the specified tie-break above to choose the actual physical cards.
19. **max_suit_count > 4.5 AND pairs > 3.5 AND high_cards > 4.5 AND duplicate_faces <= 0.5**: Choose the strongest legal front, then strongest middle, then strongest back. Use the specified tie-break above to choose the actual physical cards.
20. **max_suit_count > 4.5 AND pairs > 3.5 AND high_cards > 4.5 AND duplicate_faces > 0.5**: Maximize the strongest normalized row; break ties by their normalized sum. Use the specified tie-break above to choose the actual physical cards.

Feature definitions: pairs/trips count ranks occurring exactly 2/3 times; quads_or_more counts ranks occurring >=4 times. max_rank_count/max_suit_count are maximum counts. duplicate_faces counts extra copies of identical rank-suit faces. high_cards counts J/Q/K/A cards. distinct_ranks counts distinct ranks. straight_window is the largest number of distinct ranks present in any five-rank straight window (including wheel).
