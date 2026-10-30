from pathlib import Path
import json
import pandas as pd
from game.cards import parse
from agents.rule_distiller import predict_recipe
from evaluation.starting_hand_analysis import profile, learned_trace, aggregate


def test_pair_signature_keeps_larger_rank_groups_separate():
    hand=[parse(c+'-A') for c in '2c 2d 4c 4d 7c 7d Jc Jd Kc Kd Ac Qd Th'.split()]
    p=profile(hand)
    assert p['input_pattern']=='5 pairs + 3 singletons'
    assert p['pairs']==5 and p['singletons']==3
    assert p['high_singletons']==2 and p['high_cards']==6
    six=[parse(c) for c in '4c-A 4d-A 4h-A 4s-A 4c-B 4d-B 2c-A 3c-A 6c-A 7c-A 8c-A Tc-A Qc-A'.split()]
    p=profile(six)
    assert p['pairs']==0 and p['pair_capacity']==3
    assert p['input_pattern']=='1 group of 6 equal-rank cards + 7 singletons'


def test_exported_starting_structures_and_winning_links():
    inputs=pd.read_csv('outputs/results/dealer_starting_hands.csv')
    test=inputs[inputs.split=='test'];training=inputs[inputs.split=='training']
    assert len(test)==24 and len(training)==96
    assert sum(test.input_pattern=='4 pairs + 5 singletons')==7
    assert sum(test.input_pattern=='5 pairs + 3 singletons')==0
    assert sum(training.input_pattern=='5 pairs + 3 singletons')==4
    source=pd.read_csv('outputs/results/tournament.csv')
    for filename in ('dealer_input_pattern_ranking.csv','dealer_start_to_finish.csv'):
        summary=pd.read_csv('outputs/results/'+filename)
        assert summary.uses.sum()==len(source)
        assert summary.wins.sum()==sum(source.rows_won>=5)
    wins=pd.read_csv('outputs/results/dealer_winning_hand_profiles.csv')
    assert len(wins)==sum(source.rows_won>=5)
    assert (wins.rows_won>=5).all()
    model=json.loads(Path('outputs/models/simple.json').read_text())['model']
    row=wins[wins.policy=='simple'].iloc[0];hand=json.loads(row.hand)
    assert row.selected_recipe==predict_recipe(model,hand)
    assert row.decision_mechanism==learned_trace(model,hand)
    assert wins[wins.policy!='mc'].selected_layout_estimated_wins.isna().all()


def test_ranked_scores_use_losses_too_and_cluster_by_hand():
    frame=pd.DataFrame({'policy':['mc']*3,'input_pattern':['example']*3,
                        'deal_id':[1,1,2],'rows_won':[9,0,6],
                        'front_wins':[3,0,2],'middle_wins':[3,0,2],'back_wins':[3,0,2]})
    row=aggregate(frame,['policy','input_pattern']).iloc[0]
    assert row.uses==3 and row.wins==2 and row.distinct_hands==2
    assert row.mean_rows_won==5
    assert row.ci95_low<=5<=row.ci95_high
    assert row.observed_win_rate==2/3
