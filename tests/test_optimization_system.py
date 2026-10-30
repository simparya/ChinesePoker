import json
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pytest
from game.deck import deal
from game.layout import enumerate_layouts, valid
from game.hand_ranking import Rules, rank
from agents.opponent_simulator import scenarios, arrange, DEFAULT_MIXTURE
from agents.monte_carlo_optimizer import optimize, utilities
from agents.opponent_profiler import OpponentProfiler
from agents.tradeoff_evaluator import shortlist, RECIPES, recipe_index
from agents.rule_distiller import train_models, choose, features, predict_recipe
from evaluation.metrics import interval


def test_common_scenarios_and_pruning_regret():
    hand=deal(np.random.default_rng(30))[0];layouts=enumerate_layouts(hand)
    rng=np.random.default_rng(31);sample=scenarios(hand,Rules(),{'random':1},rng,3)
    full=optimize(layouts,DEFAULT_MIXTURE,rng,sampled=sample)
    pruned=optimize(layouts,DEFAULT_MIXTURE,rng,sampled=sample,prune=True,shortlist_size=32)
    assert full.expected_wins>=pruned.expected_wins-1e-12
    assert full.scenarios==pruned.scenarios==3
    selected=shortlist(layouts,32)
    assert set(recipe_index(layouts,r) for r in RECIPES)<=set(selected)
    assert valid(hand,full.layout)
    with pytest.raises(ValueError):shortlist(layouts,2)


def test_simulator_excludes_dealer_and_repeats():
    dealer=deal(np.random.default_rng(41))[0];captured=[]
    def spy(hand,policy,rules,rng,mc_budget=4):
        assert not set(hand)&set(dealer)
        captured.append(tuple(hand))
        return arrange(hand,policy,rules,rng,mc_budget)
    with patch('agents.opponent_simulator.arrange',side_effect=spy):
        a=scenarios(dealer,Rules(),{'random':1},np.random.default_rng(42),2)
    b=scenarios(dealer,Rules(),{'random':1},np.random.default_rng(42),2)
    assert np.array_equal(a,b)
    assert len(captured)==6
    for group in (captured[:3],captured[3:]):
        assert len(set(sum((list(h) for h in group),[])))==39


def test_profiler_smoothing_and_partial_observations():
    p=OpponentProfiler({'random':.5,'greedy':.5},smoothing=20)
    p.calibrate(Rules(),hands=3)
    rows=arrange(deal(np.random.default_rng(7))[0],'greedy',Rules(),np.random.default_rng(8))
    observed=[rank(row) for row in rows]
    before=p.mixture();after=p.observe(observed,Rules())
    assert sum(after.values())==pytest.approx(1)
    assert all(v>0 for v in after.values())
    assert max(abs(before[k]-after[k]) for k in before)<.05
    assert p.observations==1
    with pytest.raises(ValueError):p.observe([1,2],Rules())


def test_rules_are_deterministic_and_legal():
    rng=np.random.default_rng(55)
    hands=[deal(rng)[0] for _ in range(12)]
    x=np.array([features(h) for h in hands]);y=np.array(['front','middle','balanced']*4)
    models=train_models(x,y,np.ones(len(y)),seed=55)
    for hand in hands[:4]:
        layouts=enumerate_layouts(hand)
        for model in models.values():
            a=choose(layouts,model)
            assert valid(hand,a)
            assert a==choose(layouts,model)
    # Published trained models must also be legal on unseen hands.
    for path in Path('outputs/models').glob('*.json'):
        payload=json.loads(path.read_text())
        for hand in hands[:3]:
            assert valid(hand,choose(enumerate_layouts(hand),payload['model']))


def test_round_interval():
    result=interval([1,3,5])
    assert result['mean']==3 and result['n']==3
    assert result['low']<3<result['high']
    assert interval([1])['low'] is None


def test_adaptive_allocation_is_bounded_and_reproducible():
    hand=deal(np.random.default_rng(209))[0];layouts=enumerate_layouts(hand)
    a=optimize(layouts,{'random':1},np.random.default_rng(210),budget=2,max_budget=4)
    b=optimize(layouts,{'random':1},np.random.default_rng(210),budget=2,max_budget=4)
    assert 2<=a.scenarios<=4
    assert a.layout==b.layout and a.expected_wins==b.expected_wins
    assert 0<=a.ci95[0]<=a.expected_wins<=a.ci95[1]<=9
