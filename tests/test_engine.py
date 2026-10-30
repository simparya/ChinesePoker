"""Experiment A - exhaustive search & ranking correctness."""
from itertools import combinations

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from agents.exhaustive_searcher import ExhaustiveSearcher
from game.cards import card_str, make_card, parse_card, parse_cards
from game.deck import deal, deal_from_remaining, identity_counts, validate_physical
from game.hand_ranking import (FIVE_KIND, FLUSH, FULL_HOUSE, HIGH_CARD, PAIR, QUADS, STRAIGHT,
                               STRAIGHT_FLUSH, TRIPS, TWO_PAIR, get_evaluator, reference_strength,
                               strength_category)
from game.layout import Layout, partition_tables
from game.rules_config import RulesConfig, load_rules
from game.scoring import dealer_row_wins, score_table

CFG = load_rules()
EV = get_evaluator(CFG)


def S(text, cfg=CFG):
    return reference_strength(parse_cards(text), cfg)


def cat(text, cfg=CFG):
    return int(strength_category(S(text, cfg), cfg))


# ---------------------------------------------------------------- cards / deck
def test_card_roundtrip():
    for c in range(104):
        assert parse_card(card_str(c)) == c
        assert parse_card(card_str(c, symbols=False)) == c
    assert parse_card("As") == make_card(12, 3, 0)
    assert parse_card("As#2") == make_card(12, 3, 1)


def test_deal_is_physically_valid():
    rng = np.random.default_rng(1)
    for _ in range(500):
        hands = deal(rng)
        assert hands.shape == (4, 13)
        validate_physical(hands)
        assert identity_counts(hands).sum(axis=0).max() <= 2


def test_validate_rejects_impossible():
    with pytest.raises(ValueError):
        validate_physical(np.array([[0, 0, 1]]))
    with pytest.raises(ValueError):
        validate_physical(np.array([[200]]))


def test_deal_from_remaining_excludes_dealer():
    rng = np.random.default_rng(2)
    dealer = deal(rng)[0]
    opps = deal_from_remaining(rng, dealer, 3)
    validate_physical(np.vstack([dealer, opps]))


# ---------------------------------------------------------------- categories
@pytest.mark.parametrize("hand,expected", [
    ("2c 7d 9h Js Kc", HIGH_CARD),
    ("2c 2d 9h Js Kc", PAIR),
    ("2c 2d 9h 9s Kc", TWO_PAIR),
    ("2c 2d 2h 9s Kc", TRIPS),
    ("5c 6d 7h 8s 9c", STRAIGHT),
    ("Ac 2d 3h 4s 5c", STRAIGHT),
    ("Tc Jd Qh Ks Ac", STRAIGHT),
    ("2h 7h 9h Jh Kh", FLUSH),
    ("2c 2d 2h 9s 9c", FULL_HOUSE),
    ("9c 9d 9h 9s Kc", QUADS),
    ("5h 6h 7h 8h 9h", STRAIGHT_FLUSH),
    ("Ah 2h 3h 4h 5h", STRAIGHT_FLUSH),
    ("9c 9d 9h 9s 9c#2", FIVE_KIND),
    ("Ah Ah#2 Kh Qh Jh", FLUSH),       # duplicate-card flush (also a pair)
    ("2c 7d Kc", HIGH_CARD), ("Kc Kd 2c", PAIR), ("Kc Kd Kh", TRIPS),
])
def test_categories(hand, expected):
    assert cat(hand) == expected


def test_category_order():
    order = ["2c 7d 9h Js Kc", "2c 2d 9h Js Kc", "2c 2d 9h 9s Kc", "2c 2d 2h 9s Kc",
             "5c 6d 7h 8s 9c", "2h 7h 9h Jh Kh", "2c 2d 2h 9s 9c", "9c 9d 9h 9s Kc",
             "5h 6h 7h 8h 9h", "9c 9d 9h 9s 9c#2"]
    vals = [S(h) for h in order]
    assert vals == sorted(vals) and len(set(vals)) == len(vals)


def test_kickers_and_ties():
    assert S("Ac Ad Kh 7s 2c") > S("Ac Ad Qh Js Tc")
    assert S("Kc Kd 5h 5s 2c") > S("Qc Qd Jh Js Ac")
    assert S("Kc Kd 5h 5s 3c") > S("Kc Kd 5h 5s 2c")
    assert S("Ac 2d 3h 4s 5c") < S("2c 3d 4h 5s 6c")          # wheel is lowest straight
    assert S("Tc Jd Qh Ks Ac") > S("9c Td Jh Qs Kc")
    assert S("Ah Ah#2 Kh Qh Jh") > S("Ah Kh Qh Jh 9h")         # A A K Q J flush beats A K Q J 9
    assert S("2c 7d 9h Js Kc") == S("2d 7h 9s Jc Kd")          # suits never break ties
    assert S("As Kd 4c") == S("As#2 Kd#2 4c#2")                 # copies never break ties
    # front 3-card vs middle 5-card on one scale
    assert S("Kc Kd Ac") < S("Kh Ks Ad Qc Jc")
    assert S("Kc Kd Ac") > S("Qc Qd Ah Kc Jc")
    assert S("7c 7d 7h") < S("7c 7d 7h 2c 3d")


def test_five_kind_config_variants():
    five, sf = "9c 9d 9h 9s 9c#2", "5h 6h 7h 8h 9h"
    quads = "Ac Ad Ah As Kc"
    above = RulesConfig(five_of_a_kind="above_straight_flush")
    below = RulesConfig(five_of_a_kind="below_straight_flush")
    asq = RulesConfig(five_of_a_kind="as_quads")
    assert S(five, above) > S(sf, above)
    assert S(quads, below) < S(five, below) < S(sf, below)
    assert cat(five, asq) == QUADS and S(five, asq) < S(quads, asq)


def test_wheel_and_dup_flush_configs():
    no_wheel = RulesConfig(wheel_straight=False)
    assert cat("Ac 2d 3h 4s 5c", no_wheel) == HIGH_CARD
    no_dup = RulesConfig(duplicate_suit_flush=False)
    assert cat("Ah Ah#2 Kh Qh Jh", no_dup) == PAIR


# ---------------------------------------------------------------- vectorized == reference
@settings(max_examples=300, deadline=None)
@given(st.lists(st.integers(0, 103), min_size=5, max_size=5, unique=True),
       st.sampled_from(["above_straight_flush", "below_straight_flush", "as_quads"]),
       st.booleans(), st.booleans())
def test_vectorized_matches_reference(cards, five, wheel, dup):
    cfg = RulesConfig(five_of_a_kind=five, wheel_straight=wheel, duplicate_suit_flush=dup)
    ev = get_evaluator(cfg)
    arr = np.array(cards)
    assert int(ev.eval5(arr)) == reference_strength(cards, cfg)
    assert int(ev.eval3(arr[:3])) == reference_strength(cards[:3], cfg)


def test_vectorized_matches_reference_dup_heavy():
    rng = np.random.default_rng(3)
    # hands drawn from a tiny pool of identities so duplicates / five-kinds are common
    pool = np.array([make_card(r, s, c) for r in (10, 11, 12) for s in (2, 3) for c in (0, 1)]
                    + [make_card(12, s, c) for s in (0, 1) for c in (0, 1)])
    for _ in range(2000):
        cards = rng.choice(pool, 5, replace=False)
        assert int(EV.eval5(cards)) == reference_strength(cards.tolist(), CFG)


# ---------------------------------------------------------------- partitions
def test_partition_count_and_completeness():
    t = partition_tables()
    assert len(t.comb3) == 286 and len(t.comb5) == 1287 and len(t.front) == 72072
    seen = set()
    for f, m, b in zip(t.front, t.middle, t.back):
        rows = (frozenset(t.comb3[f].tolist()), frozenset(t.comb5[m].tolist()),
                frozenset(t.comb5[b].tolist()))
        assert len(rows[0] | rows[1] | rows[2]) == 13          # every position exactly once
        seen.add(rows)
    assert len(seen) == 72072                                  # no duplicate partitions


def test_partitions_match_bruteforce():
    t = partition_tables()
    ours = {(tuple(t.comb3[f]), tuple(t.comb5[m]), tuple(t.comb5[b]))
            for f, m, b in zip(t.front, t.middle, t.back)}
    brute = set()
    for f in combinations(range(13), 3):
        rest = [p for p in range(13) if p not in f]
        for m in combinations(rest, 5):
            brute.add((f, m, tuple(p for p in rest if p not in m)))
    assert ours == brute


def test_every_physical_card_used_once_with_duplicates():
    hand = np.sort(np.array(parse_cards(
        "As As#2 Ks Ks#2 Qh Qh#2 2c 2c#2 3d 3d#2 4h 5s 9c"), dtype=np.int64))
    ls = ExhaustiveSearcher(CFG).search(hand)
    for idx in np.random.default_rng(0).choice(72072, 300, replace=False):
        assert sorted(ls.layout(idx).cards()) == sorted(hand.tolist())


# ---------------------------------------------------------------- fouling
def test_foul_detection_matches_reference():
    rng = np.random.default_rng(4)
    s = ExhaustiveSearcher(CFG)
    for _ in range(5):
        ls = s.search(deal(rng)[0])
        for idx in rng.choice(72072, 300, replace=False):
            lay = ls.layout(idx)
            f, m, b = (reference_strength(r, CFG) for r in (lay.front, lay.middle, lay.back))
            assert (f, m, b) == tuple(ls.strengths(idx))
            assert ls.legal[idx] == (b >= m >= f)


def test_equal_rows_legal_by_default_but_configurable():
    hand = parse_cards("Ac Kc Qc Jc 9c Ac#2 Kc#2 Qc#2 Jc#2 9c#2 2d 3h 4s")
    lay = Layout.from_rows(hand[10:], hand[5:10], hand[:5])
    assert lay.is_legal(get_evaluator(CFG))
    assert not lay.is_legal(get_evaluator(CFG.with_(foul_on_equal=True)))


def test_lex_best_is_legal_and_greedy_back():
    rng = np.random.default_rng(5)
    s = ExhaustiveSearcher(CFG)
    for _ in range(50):
        ls = s.search(deal(rng)[0])
        idx = ls.lex_best()
        assert ls.legal[idx]
        assert ls.back[idx] == ls.s5.max()
        assert len(ls.unique_idx) <= len(ls.legal_idx)


# ---------------------------------------------------------------- scoring
def test_dealer_wins_ties():
    d = np.array([100, 200, 300])
    assert dealer_row_wins(d, d).all()
    assert dealer_row_wins(d, np.array([101, 199, 300])).tolist() == [False, True, True]


def test_fouled_hands():
    d, o = np.array([1, 2, 3]), np.array([5, 6, 7])
    assert not dealer_row_wins(d, o, dealer_fouled=True).any()
    assert dealer_row_wins(d, o, opp_fouled=True).all()
    assert dealer_row_wins(d, o, True, True).all()


def test_score_table_counts_nine():
    res = score_table([5, 5, 5], [[5, 5, 5], [6, 4, 5], [1, 1, 9]], CFG)
    assert res.rows_won == 3 + 2 + 2
