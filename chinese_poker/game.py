"""Standard high-poker evaluation; no royalties or special 13-card hands."""
from collections import Counter
import random

RANKS = '23456789TJQKA'
DECK = tuple(r + s for r in RANKS for s in 'cdhs')
CATEGORIES = ('high_card', 'pair', 'two_pair', 'trips', 'straight',
              'flush', 'full_house', 'quads', 'straight_flush')


def rank(cards):
    if len(cards) not in (3, 5) or len(set(cards)) != len(cards) or any(c not in DECK for c in cards):
        raise ValueError('Expected 3 or 5 distinct standard cards')
    values = sorted((RANKS.index(c[0]) + 2 for c in cards), reverse=True)
    groups = sorted(((count, value) for value, count in Counter(values).items()), reverse=True)
    straight = 0
    flush = len(cards) == 5 and len({c[1] for c in cards}) == 1
    if len(cards) == 5 and len(groups) == 5:
        if values[0] - values[-1] == 4:
            straight = values[0]
        elif values == [14, 5, 4, 3, 2]:
            straight = 5
    counts = [g[0] for g in groups]
    ordered = [g[1] for g in groups]
    if straight and flush:
        result = (8, straight)
    elif counts[0] == 4:
        result = (7, *ordered)
    elif counts == [3, 2]:
        result = (6, *ordered)
    elif flush:
        result = (5, *values)
    elif straight:
        result = (4, straight)
    elif counts[0] == 3:
        result = (3, *ordered)
    elif counts[:2] == [2, 2]:
        result = (2, *ordered)
    elif counts[0] == 2:
        result = (1, *ordered)
    else:
        result = (0, *values)
    return result + (0,) * (6 - len(result))


def valid(hand, arrangement):
    if len(arrangement) != 3 or tuple(map(len, arrangement)) != (5, 5, 3):
        return False
    flat = sum((list(row) for row in arrangement), [])
    if len(set(flat)) != 13 or sorted(flat) != sorted(hand):
        return False
    try:
        return rank(arrangement[0]) >= rank(arrangement[1]) >= rank(arrangement[2])
    except ValueError:
        return False


def random_legal(hand, rng):
    # Rejection sampling preserves a random baseline; no strength optimization.
    for _ in range(100000):
        cards = rng.sample(list(hand), 13)
        rows = (cards[:5], cards[5:10], cards[10:])
        if valid(hand, rows):
            return tuple(tuple(sorted(row)) for row in rows)
    raise RuntimeError('Legal arrangement sampling exhausted')


def score(hand, rows, opponent_hand, opponent_rows):
    ours, theirs = valid(hand, rows), valid(opponent_hand, opponent_rows)
    if not ours or not theirs:
        return (0 if ours == theirs else 6 if ours else -6), None
    outcomes = tuple((rank(a) > rank(b)) - (rank(a) < rank(b)) for a, b in zip(rows, opponent_rows))
    return sum(outcomes), outcomes


def placement_points(strengths):
    """Competition ranking: tied players each receive +1, consuming tied slots."""
    if len(strengths) != 4:
        raise ValueError('Four players required')
    return [1 if strengths.count(value) > 1 else
            (3, 1, -1, -3)[sum(other > value for other in strengths)]
            for value in strengths]


def final_rewards(totals):
    """Split the occupied payout slots equally on final-score ties."""
    if len(totals) != 4:
        raise ValueError('Four players required')
    payouts = (2, 1, -1, -2)
    return [sum(payouts[sum(t > value for t in totals):
                               sum(t > value for t in totals) + totals.count(value)])
            / totals.count(value) for value in totals]


def score_table(hands, arrangements):
    if len(hands) != 4 or len(arrangements) != 4:
        raise ValueError('Four players required')
    if len(set(c for hand in hands for c in hand)) != 52:
        raise ValueError('Expected four disjoint 13-card hands')
    legal = [valid(hand, rows) for hand, rows in zip(hands, arrangements)]
    rows = []
    for column in range(3):
        strengths = [rank(a[column]) if ok else (-1,) * 6
                     for a, ok in zip(arrangements, legal)]
        points = placement_points(strengths)
        rows.append([value if ok else 0 for value, ok in zip(points, legal)])
    totals = [sum(row[i] for row in rows) if legal[i] else -6 for i in range(4)]
    rewards = final_rewards(totals)
    return [{'legal': legal[i], 'back_score': rows[0][i], 'middle_score': rows[1][i],
             'front_score': rows[2][i], 'points': totals[i],
             'final_position': 1 + sum(t > totals[i] for t in totals),
             'winner': int(totals[i] == max(totals)),
             'sole_winner': int(totals[i] == max(totals) and totals.count(totals[i]) == 1),
             'reward_units': rewards[i]} for i in range(4)]
