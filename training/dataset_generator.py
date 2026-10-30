import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
from game.deck import deal
from game.cards import label
from game.layout import enumerate_layouts
from agents.rule_distiller import features, FEATURE_NAMES
from agents.tradeoff_evaluator import RECIPES, recipe_index
from agents.monte_carlo_optimizer import optimize, utilities
from agents.opponent_simulator import DEFAULT_MIXTURE, scenarios


def generate(count, budget, seed, rules, output='outputs'):
    if count<2 or budget<2:
        raise ValueError('At least two training deals and two scenarios required')
    root=Path(output);(root/'datasets').mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng(seed); records=[]; hands_seen=set()
    started=time.perf_counter()
    for i in range(count):
        while True:
            hand=tuple(sorted(deal(rng)[0]))
            if hand not in hands_seen:
                break
        hands_seen.add(hand)
        layouts=enumerate_layouts(hand,rules)
        sample=scenarios(hand,rules,DEFAULT_MIXTURE,rng,budget)
        q,_=utilities(layouts,sample)
        optimal=optimize(layouts,DEFAULT_MIXTURE,rng,sampled=sample)
        options=[recipe_index(layouts,name) for name in RECIPES]
        best=int(np.argmax(q[options])); ordered=np.sort(q[options])
        for recipe,index in zip(RECIPES,options):
            records.append({'deal_id':i,'seed':seed,'hand':json.dumps(hand),
                            'hand_labels':' '.join(label(c) for c in hand),'recipe':recipe,
                            'layout':json.dumps(layouts.layout(index)),
                            **dict(zip(FEATURE_NAMES,features(hand))),
                            'front_strength':int(layouts.strengths[index,0]),
                            'middle_strength':int(layouts.strengths[index,1]),'back_strength':int(layouts.strengths[index,2]),
                            'estimated_rows_won':float(q[index]),'optimizer_rows_won':optimal.expected_wins,
                            'optimizer_layout':json.dumps(optimal.layout),
                            'optimizer_se':optimal.standard_error,'gap_to_optimizer':float(optimal.expected_wins-q[index]),
                            'best_recipe':RECIPES[best],'recipe_margin':float(ordered[-1]-ordered[-2]),
                            'scenario_budget':budget,'opponent_mixture':json.dumps(DEFAULT_MIXTURE,sort_keys=True),
                            'rules':json.dumps(rules.metadata(),sort_keys=True)})
        if (i+1)%10==0:
            print(f'Training {i+1}/{count}, elapsed {time.perf_counter()-started:.1f}s',flush=True)
    frame=pd.DataFrame(records);frame.to_csv(root/'datasets/training.csv',index=False)
    metadata={'seed':seed,'training_deals':count,'budget':budget,'rules':rules.metadata(),
              'mixture':DEFAULT_MIXTURE,'seconds':time.perf_counter()-started}
    (root/'datasets/training_metadata.json').write_text(json.dumps(metadata,indent=2)+'\n')
    return frame,metadata
