import pytest

from game.hand_ranking import Rules
from game.objective import verify_score
from game.scoring import score_table
from public_web.server import score_duel


@pytest.fixture
def table():
    # One suit per seat. The first opponent ties all rows. The second trades
    # a four for a five, winning front but breaking the middle straight flush.
    hands = [[4 * rank + suit for rank in range(13)] for suit in range(4)]
    layouts = [[hand[:3], hand[3:8], hand[8:]] for hand in hands]
    front, middle, _ = layouts[2]
    front[-1], middle[0] = middle[0], front[-1]
    # Both straight flushes become ordinary flushes for the last opponent.
    _, middle, back = layouts[3]
    middle[-1], back[0] = back[0], middle[-1]
    return hands, layouts


def test_hand_derived_results(table):
    hands, layouts = table
    score = score_table(hands, layouts)
    assert score['comparisons'] == [[True] * 3, [False, True, True], [True] * 3]
    assert score['ties'] == [[True] * 3, [False, False, True], [True, False, False]]
    assert score['per_row_wins'] == [2, 3, 3]
    assert score['dealer_wins'] == 8
    assert verify_score(hands, layouts, Rules(), score) == score

    duel = score_duel(hands[::2], layouts[::2], Rules())
    assert duel['comparisons'] == [[False, True, True]]
    assert duel['ties'] == [[False, False, True]]
    assert (duel['dealer_wins'], duel['player_wins']) == (2, 1)
    assert verify_score(hands[::2], layouts[::2], Rules(), duel) == duel


@pytest.mark.parametrize('seats, scorer', [(2, score_duel), (4, score_table)], ids=['duel', 'table'])
def test_score_and_verifier_accept_nested_one_shot_iterators(table, seats, scorer):
    hands, layouts = table
    # The duel uses the opponent who wins Front and ties Back.
    if seats == 2:
        hands, layouts = hands[::2], layouts[::2]
    rules = Rules()
    expected = scorer(hands, layouts, rules)

    def inputs():
        return [iter(hand) for hand in hands], [(iter(row) for row in rows) for rows in layouts]

    assert scorer(*inputs(), rules) == expected
    assert verify_score(*inputs(), rules, expected) == expected


@pytest.mark.parametrize('seats, scorer', [(2, score_duel), (4, score_table)], ids=['duel', 'table'])
@pytest.mark.parametrize('invalid, message', [
    ('uneven-hands', 'Wrong card count'),
    ('missing-rows', 'Invalid layout'),
    ('duplicate-across-hands', 'repeated physical card'),
])
def test_score_and_verifier_reject_invalid_deals_and_layouts(table, seats, scorer, invalid, message):
    hands, layouts = table
    hands, layouts = hands[:seats], layouts[:seats]
    rules = Rules()
    score = scorer(hands, layouts, rules)

    if invalid == 'uneven-hands':
        # Keep the total unchanged while giving one seat 12 cards and another 14.
        hands[1].append(hands[0].pop())
    elif invalid == 'missing-rows':
        layouts[0] = None
    else:
        # Both hands are individually valid but share one physical card.
        hands[1][0] = hands[0][0]

    with pytest.raises(ValueError, match=message):
        scorer(hands, layouts, rules)
    with pytest.raises(ValueError, match=message):
        verify_score(hands, layouts, rules, score)


@pytest.mark.parametrize('field, replacement', [
    ('dealer_wins', 7), ('dealer_wins', 8.0), ('per_row_wins', [3, 2, 3]),
    ('per_row_wins', (2, 3, 3)), ('comparisons', [[True] * 3] * 3),
    ('ties', []), ('strengths', None), ('player_wins', 1),
])
def test_reject_wrong_totals_types_shapes_and_extra_fields(table, field, replacement):
    hands, layouts = table
    score = score_table(hands, layouts)
    score[field] = replacement
    with pytest.raises(ValueError):
        verify_score(hands, layouts, Rules(), score)


@pytest.mark.parametrize('field', ['comparisons', 'ties', 'strengths'])
def test_reject_numerically_equal_scalar_substitutions(table, field):
    hands, layouts = table
    score = score_table(hands, layouts)
    value = score[field][-1][-1]
    score[field][-1][-1] = float(value) if field == 'strengths' else int(value)
    with pytest.raises(ValueError):
        verify_score(hands, layouts, Rules(), score)


def test_duel_rejects_boolean_player_wins_and_missing_fields(table):
    hands, layouts = table
    score = score_duel(hands[:2], layouts[:2], Rules())
    score['player_wins'] = False
    with pytest.raises(ValueError):
        verify_score(hands[:2], layouts[:2], Rules(), score)
    del score['player_wins']
    with pytest.raises(ValueError):
        verify_score(hands[:2], layouts[:2], Rules(), score)


def test_verify_rejects_invalid_deals_and_fouls_before_score_checks(table):
    hands, layouts = table
    score = score_duel(hands[:2], layouts[:2], Rules())
    with pytest.raises(ValueError, match='repeated physical'):
        verify_score([hands[0]] * 2, [layouts[0]] * 2, Rules(), score)
    with pytest.raises(ValueError, match='fouled'):
        verify_score(hands[:2], layouts[1::-1], Rules(), score)
    with pytest.raises(ValueError):
        verify_score(hands[:3], layouts[:3], Rules(), score)
    with pytest.raises(ValueError):
        verify_score(None, layouts, Rules(), score)
    with pytest.raises(ValueError):
        verify_score(hands[:2], layouts[:2], None, score)
    layouts[0][1], layouts[0][2] = layouts[0][2], layouts[0][1]
    with pytest.raises(ValueError, match='fouled'):
        verify_score(hands[:2], layouts[:2], Rules(), score)


def test_table_rejects_consistent_score_from_wrong_ranks(table, monkeypatch):
    monkeypatch.setattr('game.scoring.rank', lambda row, rules: 0)
    with pytest.raises(ValueError, match='strengths'):
        score_table(*table)


def test_fouled_policy_cannot_earn_sampled_wins(table):
    from agents.reward import sampled_wins

    hands, layouts = table
    with pytest.raises(ValueError, match='fouled'):
        sampled_wins(hands[0], Rules(), layouts[1], [[[0, 0, 0]] * 3])
