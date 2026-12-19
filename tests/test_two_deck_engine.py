from itertools import combinations
from numbers import Integral
import numpy as np
import pytest
from game.cards import DECK, label, parse, validate_cards
from game.deck import deal
from game.hand_ranking import Rules, rank, BASE
from game.layout import partitions, enumerate_layouts, layout_feedback, valid
from game.scoring import score_table
from game.objective import verify_score
from agents.opponent_simulator import arrange
from agents.monte_carlo_optimizer import optimize, utilities


def cs(text):
    return tuple(parse(x) for x in text.split())


def test_physical_composition():
    assert validate_cards(np.array([0,52]))==(0,52)
    assert len(DECK)==len(set(DECK))==104
    assert all(sum(c%52==face for c in DECK)==2 for face in range(52))
    for c in DECK:
        assert parse(label(c))==c
    for seed in range(10):
        hands=deal(np.random.default_rng(seed))
        validate_cards([c for h in hands for c in h],52)
        assert all(len(h)==13 for h in hands)


def test_card_generator_normalizes_numpy_integers():
    cards = validate_cards((np.int64(c) for c in (0, 52, 103)), size=3)
    assert cards == (0, 52, 103)
    assert all(type(card) is int for card in cards)
    assert label(np.int64(103)) == 'As-B'


@pytest.mark.parametrize('text', ['AhA', 'Ah-Ax', 'Ah/A', 'ah-A', 'Ah-C'])
def test_parse_rejects_noncanonical_physical_card_labels(text):
    with pytest.raises(ValueError):
        parse(text)


@pytest.mark.parametrize('cards', [None, [True], [False], [1.0], ['1'], [-1], [104], [0, 0]])
def test_invalid_physical_cards(cards):
    with pytest.raises(ValueError):
        validate_cards(cards)


def test_negative_card_with_custom_less_than():
    class Magnitude(int):
        def __lt__(self, other):
            return abs(self) < other

    with pytest.raises(ValueError):
        validate_cards([Magnitude(-1)])


@pytest.mark.parametrize('card', [-1, 104])
def test_card_bounds_ignore_subclass_comparisons(card):
    class AlwaysInRange(int):
        def __ge__(self, other):
            return True

        def __lt__(self, other):
            return True

    with pytest.raises(ValueError):
        validate_cards([AlwaysInRange(card)])


def test_card_identity_uses_integer_index_for_labels_and_duplicates():
    class Misleading(int):
        def __int__(self):
            return 200

        def __hash__(self):
            return 200

    card = Misleading(5)
    ids = validate_cards([card])
    assert ids == (5,) and type(ids[0]) is int
    assert label(card) == '3d-A'
    with pytest.raises(ValueError, match='repeated physical card'):
        validate_cards([card, 5])


def test_integral_without_index_is_rejected():
    @Integral.register
    class MissingIndex:
        pass

    with pytest.raises(ValueError, match='Physical card IDs'):
        validate_cards([MissingIndex()])


def test_layout_compares_normalized_dealt_ids():
    class MimicsZero(int):
        def __hash__(self):
            return 0

        def __eq__(self, other):
            return other == 0

    rows = ((0, 5, 10), (12, 13, 18, 23, 28), (32, 33, 34, 38, 41))
    hand = sum(rows, ())
    assert valid(hand, rows)
    assert not valid((MimicsZero(1), *hand[1:]), rows)


def test_layout_ranks_the_same_ids_it_checked():
    class ChangingIndex(np.int64):
        def __index__(self):
            self.calls = getattr(self, 'calls', 0) + 1
            return int(self) if self.calls == 1 else 0

    rows = ((48, 49, 10), (12, 13, 18, 23, 28), (32, 33, 34, 38, 41))
    hand = sum(rows, ())
    # A pair of aces in front beats the middle pair of fives.
    for check in (valid, layout_feedback):
        card = ChangingIndex(48)
        candidate = ((card, 49, 10), *rows[1:])
        assert check(hand, candidate) == check(hand, rows)
        assert card.calls == 1


def test_reported_lengths_cannot_repartition_rows():
    class Front(tuple):
        def __len__(self):
            return 3

    class Middle(tuple):
        def __len__(self):
            return 5

    hand = (0, 5, 10, 12, 13, 18, 23, 28, 32, 33, 34, 38, 41)
    rows = (Front(hand[:2]), Middle(hand[2:8]), hand[8:])
    assert not valid(hand, rows)
    assert layout_feedback(hand, rows)[0]


@pytest.mark.parametrize('players', [2, 4])
def test_score_uses_only_validated_card_values(players):
    from public_web.server import score_duel

    class Alternating(np.int64):
        def __index__(self):
            self.calls = getattr(self, 'calls', 0) + 1
            return 0 if self.calls % 2 else 48

    hands = [tuple(range(i, i + 13)) for i in range(0, players * 13, 13)]
    rows = [list(map(list, enumerate_layouts(h).layout(0))) for h in hands]
    score = score_duel if players == 2 else score_table
    expected = score(hands, rows, Rules())
    rows[0][0][0] = Alternating(0)
    assert score(hands, rows, Rules()) == expected
    assert rows[0][0][0].calls == 1
    rows[0][0][0] = Alternating(0)
    assert verify_score(hands, rows, Rules(), expected) == expected
    assert rows[0][0][0].calls == 1


def test_wrong_card_count():
    with pytest.raises(ValueError):
        validate_cards([0, 52], size=3)


def test_exact_all_72072_partitions():
    masks, indices=partitions()
    assert masks.shape==(72072,3)
    assert indices.shape==(72072,13)
    assert len({tuple(row) for row in masks})==72072
    assert np.all(np.sort(indices,axis=1)==np.arange(13))
    assert np.all(masks[:,0] | masks[:,1] | masks[:,2] == 8191)
    assert np.all((masks[:,0]&masks[:,1])==0)
    assert np.all((masks[:,0]&masks[:,2])==0)
    assert np.all((masks[:,1]&masks[:,2])==0)
    # Independent set construction, not the implementation's iterator.
    expected={sum(1<<i for i in row) for row in combinations(range(13),3)}
    assert set(masks[:,0])==expected
    assert all(np.sum(masks[:,0]==mask)==252 for mask in expected)


def test_rankings_and_duplicates():
    examples=['Ac-A Kd-A 9h-A 6s-A 3c-A','Ac-A Ad-A 9h-A 6s-A 3c-A',
              'Ac-A Ad-A 9h-A 9s-A 3c-A','Ac-A Ad-A Ah-A 6s-A 3c-A',
              'Ac-A 2d-A 3h-A 4s-A 5c-A','Ac-A Jc-A 9c-A 6c-A 3c-A',
              'Ac-A Ad-A Ah-A 6s-A 6c-A','Ac-A Ad-A Ah-A As-A 3c-A',
              '9c-A Tc-A Jc-A Qc-A Kc-A']
    assert [rank(cs(x))//BASE for x in examples]==list(range(9))
    assert rank(cs('Ac-A 2d-A 3h-A 4s-A 5c-A'))<rank(cs('2c-A 3d-A 4h-A 5s-A 6c-A'))
    assert rank(cs('Ac-A Ad-A Ah-A'))//BASE==3
    assert rank(cs('Ac-A Kc-A Qc-A'))//BASE==0
    assert rank(cs('Ac-A Ac-B 9h-A 6s-A 3c-A'))//BASE==1
    assert rank(cs('Ac-A Ac-B 9h-A 6s-A 3c-A'),Rules(duplicate_faces='forbid_within_row'))==-1
    five=cs('Ac-A Ac-B Ad-A Ah-A As-A')
    assert rank(five)==-1
    assert rank(five,Rules(five_of_a_kind='highest'))//BASE==9
    with pytest.raises(ValueError):rank(cs('Ac-A Ac-A Ad-A'))


def test_equal_row_conventions_and_fouls():
    rows=(cs('2c-A 3d-A 4h-A'),cs('Ac-A Kd-A 9h-A 6s-A 5c-A'),cs('Ac-B Kd-B 9h-B 6s-B 5c-B'))
    hand=sum(rows,())
    assert valid(hand,rows)
    assert not valid(hand,rows,Rules(equal_rows_legal=False))
    assert not valid(hand,(rows[0],rows[2],rows[0]))
    for seed in range(3):
        hand=deal(np.random.default_rng(seed))[0]
        layouts=enumerate_layouts(hand)
        for i in np.linspace(0,len(layouts.ids)-1,20,dtype=int):
            assert valid(hand,layouts.layout(i))
            assert np.array_equal(layouts.strengths[i],[rank(r) for r in layouts.layout(i)])


def test_ties_and_fast_utilities():
    # Known equal rows win ties for the dealer; comparison is >=, never >.
    hand=deal(np.random.default_rng(8))[0]
    layouts=enumerate_layouts(hand)
    opponent=np.tile(layouts.strengths[0],(4,3,1))
    q, probs=utilities(layouts,opponent)
    assert q[0]==9 and np.all(probs[0]==1)
    direct=np.array([(x>=opponent).sum(axis=(1,2)).mean() for x in layouts.strengths[:20]])
    assert np.allclose(q[:20],direct)
    a=optimize(layouts,{'random':1},np.random.default_rng(9),sampled=opponent)
    b=optimize(layouts,{'random':1},np.random.default_rng(10),sampled=opponent)
    assert a.partition_id==b.partition_id
    assert valid(hand,a.layout)


def test_full_table_and_policy_reproducibility():
    rng=np.random.default_rng(22);hands=deal(rng)
    rows=[arrange(h,'balanced',Rules(),rng) for h in hands]
    result=score_table(hands,rows)
    assert 0<=result['dealer_wins']<=9
    assert result['dealer_wins']==sum(result['per_row_wins'])
    assert arrange(hands[0],'random',Rules(),np.random.default_rng(4))==arrange(hands[0],'random',Rules(),np.random.default_rng(4))
    with pytest.raises(ValueError):score_table([hands[0]]*4,rows)


def test_physical_ties_on_real_four_player_table():
    rng=np.random.default_rng(501)
    first=tuple(rng.permutation(52)[:13].tolist())
    dealer=arrange(first,'balanced',Rules(),rng)
    second=tuple(c+52 for c in first)
    tied=tuple(tuple(c+52 for c in row) for row in dealer)
    rest=[c for c in DECK if c not in set(first+second)]
    cards=rng.permutation(rest)[:26].tolist()
    third,fourth=tuple(cards[:13]),tuple(cards[13:])
    result=score_table([first,second,third,fourth],
                       [dealer,tied,arrange(third,'balanced',Rules(),rng),arrange(fourth,'balanced',Rules(),rng)])
    assert result['ties'][0]==[True,True,True]
    assert result['comparisons'][0]==[True,True,True]
    assert result['dealer_wins']>=3


def test_single_deck_rank_regression_against_legacy_evaluator():
    from chinese_poker.game import rank as legacy_rank
    from game.cards import RANKS, SUITS
    rng=np.random.default_rng(502)
    for size in (3,5):
        for _ in range(200):
            cards=rng.choice(52,size=size,replace=False).tolist()
            faces=[RANKS[c//4]+SUITS[c%4] for c in cards]
            old=legacy_rank(faces)
            expected=old[0]*BASE+sum(v*15**(4-i) for i,v in enumerate(old[1:]))
            assert rank(cards)==expected
