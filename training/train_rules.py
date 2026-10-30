import json
from pathlib import Path
import numpy as np
from agents.rule_distiller import train_models, FEATURE_NAMES, export_rules


def train(frame,metadata,output='outputs'):
    hands=frame.drop_duplicates('deal_id')
    models=train_models(hands[list(FEATURE_NAMES)].to_numpy(),hands.best_recipe.to_numpy(),
                        1+hands.recipe_margin.to_numpy(),metadata['seed'])
    root=Path(output)
    for folder in ('models','rules'):(root/folder).mkdir(parents=True,exist_ok=True)
    counts={}
    for name,model in models.items():
        payload={'model':model,'training':metadata,'features':FEATURE_NAMES}
        (root/f'models/{name}.json').write_text(json.dumps(payload,indent=2)+'\n')
        counts[name]=export_rules(name,model,metadata,root/f'rules/{name}_rules.md')
    return models,counts
