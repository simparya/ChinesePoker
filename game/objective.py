"""Verify completed two-deck scores independently of the scoring implementations."""

from copy import deepcopy

from .cards import validate_cards
from .hand_ranking import Rules, rank
from .layout import valid


def _matches(actual, expected):
    """Require exact list shapes and scalar types, including bool versus int."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _matches(a, e) for a, e in zip(actual, expected)
        )
    return actual == expected


def normalized_score_inputs(hands, layouts, seats):
    """Snapshot IDs once so validation and scoring see the same physical cards."""
    hands = tuple(validate_cards(hand, 13) for hand in hands)
    try:
        layouts = tuple(tuple(validate_cards(row) for row in rows) for rows in layouts)
    except TypeError as exc:
        raise ValueError('Invalid layout') from exc
    if len(hands) != seats or len(layouts) != seats:
        raise ValueError('Unexpected number of hands or layouts')
    validate_cards([card for hand in hands for card in hand], seats * 13)
    return hands, layouts


def verify_score(hands, layouts, rules, score):
    """Return a verified duel or table score, raising ValueError on any mismatch."""
    if not isinstance(rules, Rules):
        raise ValueError('Expected two-deck rules')
    try:
        seats = len(hands)
        if seats not in (2, 4) or len(layouts) != seats:
            raise ValueError('Expected a duel or a four-player table')
        hands, layouts = normalized_score_inputs(hands, layouts, seats)
        if not all(valid(hand, rows, rules) for hand, rows in zip(hands, layouts)):
            raise ValueError('Cannot verify a fouled layout')
    except TypeError as exc:
        raise ValueError('Invalid hands or layouts') from exc

    strengths = [[rank(row, rules) for row in rows] for rows in layouts]
    dealer = strengths[0]
    comparisons, ties = [], []
    for opponent in strengths[1:]:
        comparisons.append([d > o or d == o for d, o in zip(dealer, opponent)])
        ties.append([d == o for d, o in zip(dealer, opponent)])

    row_wins = [sum(column) for column in zip(*comparisons)]
    expected = dict(strengths=strengths, comparisons=comparisons, ties=ties,
                    dealer_wins=sum(row_wins))
    if seats == 4:
        expected['per_row_wins'] = row_wins
    else:
        expected['player_wins'] = comparisons[0].count(False)

    if type(score) is not dict or score.keys() != expected.keys():
        raise ValueError('Invalid score fields')
    for field, value in expected.items():
        if not _matches(score[field], value):
            raise ValueError(f'Incorrect score field: {field}')
    return expected


def checked_result(scorer, hands, layouts, rules):
    """Keep the committed deal and proposed rows out of the scorer's mutable inputs."""
    result = scorer(deepcopy(hands), deepcopy(layouts), rules)
    return verify_score(hands, layouts, rules, result)
