"""Reference checks for the documented two-deck dealer-versus-three game."""
from itertools import combinations

import pytest

from game.cards import parse
from game.hand_ranking import Rules, rank
from game.layout import enumerate_layouts
from game.scoring import score_table


def cards(text):
    return tuple(map(parse, text.split()))


def legal_partitions_reference(hand, rules):
    """Enumerate physical card sets directly, using the row ranker as an oracle."""
    ranked_subsets = {
        frozenset(subset): rank(subset, rules)
        for size in (3, 5)
        for subset in combinations(hand, size)
    }
    all_cards = frozenset(hand)
    expected = {}
    for front_cards in combinations(hand, 3):
        front = frozenset(front_cards)
        remainder = all_cards - front
        for middle_cards in combinations(sorted(remainder), 5):
            middle = frozenset(middle_cards)
            back = remainder - middle
            strengths = tuple(ranked_subsets[row] for row in (front, middle, back))
            front_rank, middle_rank, back_rank = strengths
            if front_rank < 0 or middle_rank < 0 or back_rank < 0:
                continue
            if rules.equal_rows_legal:
                ordered = front_rank <= middle_rank <= back_rank
            else:
                ordered = front_rank < middle_rank < back_rank
            if ordered:
                expected[(front, middle, back)] = strengths
    return expected


@pytest.mark.parametrize(
    'rules', [
        Rules(five_of_a_kind='forbidden', duplicate_faces='allow', equal_rows_legal=True),
        Rules(five_of_a_kind='highest', duplicate_faces='forbid_within_row', equal_rows_legal=False),
    ],
    ids=['forbid-five-allow-copies-allow-equal', 'allow-five-forbid-copies-strict-order'],
)
def test_every_legal_physical_layout_matches_the_exhaustive_reference(rules):
    hand = cards('Ac-A Ac-B Ad-A Ad-B Ah-A As-A Kc-A Kc-B 8h-A 8h-B 6d-A 4c-A 2s-A')
    reference = legal_partitions_reference(hand, rules)
    assert reference
    layouts = enumerate_layouts(tuple(reversed(hand)), rules)
    actual = {
        tuple(map(frozenset, layouts.layout(index))): tuple(strengths)
        for index, strengths in enumerate(layouts.strengths)
    }
    assert len(actual) == len(layouts.ids), 'A physical layout must appear only once'
    assert actual == reference


def test_dealer_table_scoring_matches_nine_hand_derived_comparisons():
    dealer = (
        cards('2c-A 2d-A 7h-A'),                     # pair of twos, seven kicker
        cards('4c-A 4d-A 8h-A 9s-A Jc-A'),           # pair of fours
        cards('6c-A 7c-A 8c-A 9c-A Tc-A'),           # ten-high straight flush
    )
    tied = tuple(tuple(card + 52 for card in row) for row in dealer)
    second = (
        cards('2h-A 2s-A 8s-A'),                     # eight kicker beats seven
        cards('3h-A 3s-A 6s-A 9h-A Js-A'),           # pair of threes loses
        cards('7d-A 8d-A 9d-A Td-A Jd-A'),           # jack-high beats ten-high
    )
    third = (
        cards('2h-B 2s-B 7s-A'),                     # same ranks as dealer
        cards('4h-A 4s-A 8s-B 9h-B Jd-B'),           # same ranks as dealer
        cards('3s-B 4s-B 5s-A 6s-B 7s-B'),           # seven-high loses
    )
    layouts = [dealer, tied, second, third]
    hands = [sum(rows, ()) for rows in layouts]
    result = score_table(hands, layouts)
    assert result['comparisons'] == [[True, True, True], [False, True, False], [True, True, True]]
    assert result['ties'] == [[True, True, True], [False, False, False], [True, True, False]]
    assert result['per_row_wins'] == [2, 3, 2]
    assert result['dealer_wins'] == 7

    reversed_rows = [tuple(row[::-1] for row in rows) for rows in layouts]
    assert score_table(hands, reversed_rows) == result
