"""Specific foul explanations remain consistent with the existing legality gate."""
import itertools
import random
import pytest
from game.cards import parse
from game.hand_ranking import Rules
from game.layout import layout_errors, layout_feedback, valid


def layout(*rows):
    return [[parse(face) for face in row.split()] for row in rows]


def hand(rows):
    return [card for row in rows for card in row]


LEGAL = layout('2c-A 3d-A 4h-A', '5c-A 5d-A 2h-A 3s-A 6c-A', '7c-A 7d-A 8h-A 9s-A Tc-A')


def test_legal_arrangement_has_no_foul_explanation():
    assert layout_errors(hand(LEGAL), LEGAL) == []
    assert valid(hand(LEGAL), LEGAL)


@pytest.mark.parametrize('fouled', [False, True], ids=['legal', 'swapped-middle-and-back'])
def test_layout_checks_accept_one_shot_hand_and_row_iterators(fouled):
    rows = [LEGAL[0], LEGAL[2], LEGAL[1]] if fouled else LEGAL

    assert valid(iter(hand(LEGAL)), (iter(row) for row in rows)) is not fouled
    errors, order_rows = layout_feedback(iter(hand(LEGAL)), (iter(row) for row in rows))
    if fouled:
        assert len(errors) == 1
        assert 'Back (pair) is weaker than Middle (pair)' in errors[0]
        assert order_rows == [1, 2]
    else:
        assert (errors, order_rows) == ([], [])


@pytest.mark.parametrize('rows,expected', [
    (layout('Ac-A Ad-A Ah-A', 'Kc-A Kd-A 2h-A 3s-A 4c-A', 'Tc-A Jc-A Qc-A Ks-A 9d-A'),
     'Middle (pair) is weaker than Front (trips)'),
    (layout('Ac-A Ad-A 2h-A', 'Kc-A Kd-A 3h-A 4s-A 5c-A', '2c-A 3d-A 4h-A 5s-A 6c-A'),
     'Middle (pair) is weaker than Front (pair)'),
    (layout('2c-A 3d-A 4h-A', 'Ac-A Ad-A 5h-A 6s-A 7c-A', 'Kc-A Kd-A 8h-A 9s-A Tc-A'),
     'Back (pair) is weaker than Middle (pair)'),
])
def test_order_errors_use_full_rank_including_kickers(rows, expected):
    errors = layout_errors(hand(rows), rows, Rules(five_of_a_kind='highest'))
    assert len(errors) == 1
    assert expected in errors[0]


def test_equal_strength_rows_only_fail_under_strict_ordering():
    rows = layout('2c-A 3d-A 4h-A', 'Ac-A Kd-A Qh-A Js-A 9c-A', 'Ac-B Kd-B Qh-B Js-B 9c-B')
    assert layout_errors(hand(rows), rows, Rules(equal_rows_legal=True)) == []
    errors, order_rows = layout_feedback(hand(rows), rows, Rules(equal_rows_legal=False))
    assert order_rows == [1, 2]
    assert len(errors) == 1 and 'Back and Middle have equal strength' in errors[0]
    assert 'strictly stronger' in errors[0]


def test_physical_copies_and_forbidden_face_rule_have_distinct_explanations():
    rows = layout('2c-A 3d-A 4h-A', '5c-A 5c-B 2h-A 3s-A 6c-A', '7c-A 7d-A 8h-A 9s-A Tc-A')
    assert layout_errors(hand(rows), rows, Rules(duplicate_faces='allow')) == []
    errors = layout_errors(hand(rows), rows, Rules(duplicate_faces='forbid_within_row'))
    assert len(errors) == 1 and 'Middle contains identical faces from both decks' in errors[0]


def test_five_of_a_kind_is_allowed_or_explained_under_the_round_rules():
    rows = layout('2c-A 3d-A 4h-A', '5c-A 5d-A 2h-A 3s-A 6c-A', 'Ac-A Ad-A Ah-A As-A Ac-B')
    assert layout_errors(hand(rows), rows, Rules(five_of_a_kind='highest')) == []
    errors = layout_errors(hand(rows), rows, Rules(five_of_a_kind='forbidden'))
    assert len(errors) == 1 and 'Back contains five of a kind' in errors[0]


def test_wrong_counts_repeated_cards_and_foreign_cards():
    rows = [row[:] for row in LEGAL]
    rows[1].append(rows[0].pop())
    errors = layout_errors(hand(LEGAL), rows)
    assert errors == ['Front needs 3 cards; it currently has 2.', 'Middle needs 5 cards; it currently has 6.']
    rows = [row[:] for row in LEGAL]; rows[0][0] = rows[1][0]
    assert 'Each card may appear only once' in layout_errors(hand(LEGAL), rows)[0]
    rows = [row[:] for row in LEGAL]; rows[0][0] = next(c for c in range(104) if c not in hand(LEGAL))
    assert 'outside your hand' in layout_errors(hand(LEGAL), rows)[0]


@pytest.mark.parametrize('rows', [None, [], [1, 2, 3], [[None]*3, [None]*5, [None]*5], [[True]*3, [False]*5, [0]*5]])
def test_malformed_arrangements_have_explanations(rows):
    assert layout_errors(hand(LEGAL), rows)


def test_feedback_agrees_with_unchanged_legality_gate_across_rules():
    # Deterministic deals, not security-sensitive randomness.
    rng = random.Random(30418)  # nosec B311
    for five, duplicates, equal in itertools.product(('highest', 'forbidden'), ('allow', 'forbid_within_row'), (True, False)):
        rules = Rules(five_of_a_kind=five, duplicate_faces=duplicates, equal_rows_legal=equal)
        for _ in range(100):
            cards = rng.sample(range(104), 13)
            rows = [cards[:3], cards[3:8], cards[8:]]
            assert (not layout_errors(cards, rows, rules)) == valid(cards, rows, rules)



def test_both_order_violations_highlight_each_row_once():
    rows = layout('Ac-A Ad-A Ah-A', 'Kc-A Kd-A 2h-A 3s-A 4c-A', '2c-A 5h-A 7d-A 9s-A Jc-A')
    errors, order_rows = layout_feedback(hand(rows), rows)
    assert len(errors) == 2
    assert order_rows == [0, 1, 2]
