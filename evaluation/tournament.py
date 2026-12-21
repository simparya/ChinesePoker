import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
from game.deck import deal
from game.cards import hand_identity, label
from game.layout import enumerate_layouts, valid
from game.hand_ranking import rank
from agents.opponent_simulator import arrange, DEFAULT_MIXTURE
from agents.monte_carlo_optimizer import optimize
from agents.rule_distiller import choose, features
from agents.tradeoff_evaluator import recipe_index

POLICIES = ('random','greedy','balanced','mc','simple','balanced_rules','advanced','decision_list','threshold')
TABLE_FIELDS = ("deal_id", "population", "seed", "hand", "opponent_hands", "opponent_layouts", "rules")

POPULATIONS={
 'random':{'random':1},'greedy':{'greedy':1},'balanced':{'balanced':1},
 'optimization':{'mc':1},'mixed':DEFAULT_MIXTURE,
 'unseen_shift':{'middle':.65,'mc':.35}}


def tournament(count,budget,seed,rules,models,output='outputs',populations=None,training_hands=(), opponent_budget=4):
    if count<2 or budget<2:
        raise ValueError('At least two deals and two scenarios required')
    populations=populations or POPULATIONS
    root=Path(output);(root/'results').mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng(seed);records=[];seen={hand_identity(h) for h in training_hands};test_seen=set()
    for i in range(count):
        while True:
            hands=deal(rng);hand=hand_identity(hands[0])
            if hand not in seen and hand not in test_seen:
                break
        test_seen.add(hand)
        # Same dealer AND same three opponent hands across all population shifts.
        search_started=time.perf_counter()
        layouts=enumerate_layouts(hand,rules)
        search_seconds=time.perf_counter()-search_started
        for population,mixture in populations.items():
            options=list(mixture);weights=np.array(list(mixture.values()));weights=weights/weights.sum()
            opponent_layouts=[arrange(h,str(rng.choice(options,p=weights)),rules,rng,opponent_budget) for h in hands[1:]]
            opponent=np.array([[rank(row,rules) for row in a] for a in opponent_layouts])
            decision=optimize(layouts,mixture,rng,budget,opponent_mc_budget=opponent_budget)
            for name in POLICIES:
                started=time.perf_counter()
                if name=='mc':
                    rows=decision.layout;elapsed=decision.seconds
                elif name=='random':
                    rows=layouts.layout(int(rng.integers(len(layouts.ids))));elapsed=time.perf_counter()-started
                elif name in ('greedy','balanced'):
                    rows=layouts.layout(recipe_index(layouts,name));elapsed=time.perf_counter()-started
                else:
                    key='balanced' if name=='balanced_rules' else name
                    rows=choose(layouts,models[key]);elapsed=time.perf_counter()-started
                legal=valid(hand,rows,rules)
                if not legal:raise RuntimeError('Policy produced foul; tournament aborted')
                strengths=np.array([rank(row,rules) for row in rows]);wins=strengths>=opponent
                records.append({'deal_id':i,'population':population,'policy':name,'seed':seed,
                                'hand':json.dumps(hand),'hand_labels':' '.join(label(c) for c in hand),
                                'layout':json.dumps(rows),'opponent_hands':json.dumps(hands[1:]),
                                'opponent_layouts':json.dumps(opponent_layouts),'front_wins':int(wins[:,0].sum()),
                                'middle_wins':int(wins[:,1].sum()),'back_wins':int(wins[:,2].sum()),
                                'rows_won':int(wins.sum()),'at_least_five':int(wins.sum()>=5),
                                'illegal':0,'decision_seconds':elapsed,'enumeration_seconds':search_seconds,
                                'total_decision_seconds':elapsed+search_seconds,'opponent_mc_budget':opponent_budget,'duplicate_faces':features(hand)[5],
                                'hand_category':'duplicate-heavy' if features(hand)[5]>=2 else 'duplicate' if features(hand)[5] else 'no-duplicate',
                                'optimizer_estimate':decision.expected_wins,'optimizer_se':decision.standard_error,
                                'rules':json.dumps(rules.metadata(),sort_keys=True)})
        if (i+1)%5==0:print(f'Tournament {i+1}/{count}',flush=True)
    frame=pd.DataFrame(records);frame.to_csv(root/'results/tournament.csv',index=False)
    (root/'datasets').mkdir(parents=True,exist_ok=True)
    frame.drop_duplicates(['deal_id','population'])[list(TABLE_FIELDS)].to_csv(root/'datasets/testing.csv',index=False)
    return frame
