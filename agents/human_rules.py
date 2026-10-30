"""Concrete low-search fallback for the human guide; not the learned optimizer."""
from collections import defaultdict
from game.cards import validate_cards
from game.hand_ranking import Rules, rank
from game.layout import valid


def safe_fallback(hand, rules=Rules()):
    """Weakest easy front, alternating piles, stronger five-card pile at back.

    Does not search layouts or sample opponents. Equal-strength rows must be legal.
    The number of sort/placement steps is bounded, not a measured human time limit.
    """
    hand=validate_cards(hand,13)
    if not rules.equal_rows_legal:
        raise ValueError('Human fallback requires equal-strength rows to be legal')
    by_rank=defaultdict(list)
    ordered=sorted(hand,key=lambda c:(c%52//4,c%4,c//52))
    for c in ordered:
        by_rank[c%52//4].append(c)
    ranks=sorted(by_rank)
    if len(ranks)>=3:
        front=tuple(by_rank[r][0] for r in ranks[:3])
    else:
        # Thirteen physical cards cannot all have one rank (maximum eight).
        lower,upper=ranks
        distinct_faces=list(dict.fromkeys(c%52 for c in by_rank[lower]))
        pair=[next(c for c in by_rank[lower] if c%52==face) for face in distinct_faces[:2]]
        front=tuple(pair+by_rank[upper][:1])
    remaining=[c for c in ordered if c not in front]
    first,second=tuple(remaining[::2]),tuple(remaining[1::2])
    middle,back=(first,second) if rank(first,rules)<=rank(second,rules) else (second,first)
    rows=(front,middle,back)
    if not valid(hand,rows,rules):
        raise RuntimeError('Fallback violated its assumptions')
    return rows
