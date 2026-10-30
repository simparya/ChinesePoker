"""Verify every full-card example and strategic comparison in the quick guide."""
import json
from pathlib import Path
from game.cards import parse, validate_cards
from game.hand_ranking import rank, BASE
from game.layout import valid


def examples():
    return json.loads(Path('docs/examples/quick_strategy.json').read_text())


def rows(case, name):
    return tuple(tuple(parse(c+'-A') for c in text.split()) for text in case[name])


def test_same_physical_hand_and_valid_rankings_for_every_alternative():
    guide=Path('QUICK_RULES.md').read_text()
    for case in examples().values():
        a,b=rows(case,'A'),rows(case,'B')
        hand=validate_cards(sum(a,()),13)
        assert set(sum(b,()))==set(hand)
        assert valid(hand,a) and valid(hand,b)
        assert [rank(r)//BASE for r in a]==case['categories_A']
        assert [rank(r)//BASE for r in b]==case['categories_B']
        for text in case['A']+case['B']:
            assert '`'+text+'`' in guide


def test_documented_tradeoffs():
    cases=examples()
    def strengths(key,name):return [rank(r) for r in rows(cases[key],name)]
    a,b=strengths('two_rows','A'),strengths('two_rows','B')
    assert a[0]>b[0] and a[1]>b[1] and a[2]<b[2]
    a,b=strengths('middle_trips','A'),strengths('middle_trips','B')
    assert a[0]<b[0] and a[1]>b[1] and a[2]<b[2]
    a,b=strengths('front_pair','A'),strengths('front_pair','B')
    assert a[0]<b[0] and a[1]>b[1] and a[2]>b[2]
    a,b=strengths('back_kicker','A'),strengths('back_kicker','B')
    assert a[0]>b[0] and a[1]==b[1] and a[2]<b[2]
    a,b=strengths('unchanged_back','A'),strengths('unchanged_back','B')
    assert a[0]<b[0] and a[1]>b[1] and a[2]==b[2]
    opponent_front=tuple(parse(c+'-B') for c in 'Qh Qs 2c'.split())
    opponent_middle=tuple(parse(c+'-B') for c in 'Ac Ad Qc Qd 3d'.split())
    opponent_back=tuple(parse(c+'-B') for c in '8h 8s 8d Kh Kd'.split())
    own=rows(cases['unchanged_back'],'A')
    validate_cards(sum(own,())+opponent_front+opponent_middle+opponent_back,26)
    assert valid(opponent_front+opponent_middle+opponent_back,(opponent_front,opponent_middle,opponent_back))
    front_q=rank(opponent_front)
    middle_aq=rank(opponent_middle)
    assert a[0]<front_q<b[0] and a[1]>middle_aq>b[1]
    tie_a=[parse(c+'-A') for c in 'Ac Ad 3h'.split()]
    tie_b=[parse(c+'-A') for c in 'As Ah 3d'.split()]
    assert not set(tie_a)&set(tie_b) and rank(tie_a)==rank(tie_b)
