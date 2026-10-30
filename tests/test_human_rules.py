from pathlib import Path
import json
import numpy as np
import pytest
from agents.human_rules import safe_fallback
from agents.rule_distiller import predict_recipe, features
from game.deck import deal
from game.cards import DECK
from game.hand_ranking import Rules
from game.layout import valid


def test_safe_fallback_on_random_and_rank_heavy_hands():
    rng=np.random.default_rng(71043)
    hands=[deal(rng)[0] for _ in range(500)]
    # Extreme physical multiplicities: eight cards of one rank, five of another.
    hands.append(tuple([c for c in DECK if c%52//4==12]+[c for c in DECK if c%52//4==0][:5]))
    hands.append(tuple(range(13)))
    for hand in hands:
        for duplicates in ('allow','forbid_within_row'):
            rules=Rules(duplicate_faces=duplicates)
            assert valid(hand,safe_fallback(hand,rules),rules)
        assert safe_fallback(hand)==safe_fallback(hand)
    with pytest.raises(ValueError):safe_fallback(hands[0],Rules(equal_rows_legal=False))


def test_plain_simple_tree_summary_matches_saved_model():
    model=json.loads(Path('outputs/models/simple.json').read_text())['model']
    rng=np.random.default_rng(71044)
    for _ in range(500):
        hand=deal(rng)[0];x=features(hand)
        summary='balanced' if x[4]>=5 or (x[6]<=5 and x[8]==5) else 'protect_middle'
        assert predict_recipe(model,hand)==summary


def test_documented_bot_example_matches_actual_results():
    import pandas as pd
    from game.cards import parse
    from game.hand_ranking import rank, BASE
    frame=pd.read_csv('outputs/results/tournament.csv')
    row=frame[(frame.deal_id==0)&(frame.population=='mixed')&(frame.policy=='simple')].iloc[0]
    rows=json.loads(row.layout)
    assert tuple(rank(r)//BASE for r in rows)==(0,4,5)
    assert row.rows_won==4
    assert rows==[[parse(c) for c in text.split()] for text in (
        '5d-A Tc-B Kc-B', 'Js-A 8s-B 9c-B Td-B Qc-B', '3h-B 5h-B 8h-B Jh-B Ah-B')]

    winning=frame[(frame.deal_id==2)&(frame.population=='mixed')&(frame.policy=='simple')].iloc[0]
    winning_rows=json.loads(winning.layout)
    assert (winning.front_wins,winning.middle_wins,winning.back_wins)==(0,3,3)
    assert winning.rows_won==6
    assert tuple(rank(r)//BASE for r in winning_rows)==(0,4,6)
    assert winning_rows==[[parse(c) for c in text.split()] for text in (
        '3h-A 5c-B Jc-B', '6s-A 9h-A 7d-B 8d-B Tc-B', '2d-A 2h-A Qs-A 2c-B Qd-B')]
