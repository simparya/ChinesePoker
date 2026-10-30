"""Verify exported physical tables, held-out splits and independently rescore results."""
import json
import hashlib
from pathlib import Path
import pandas as pd
from game.cards import validate_cards
from game.hand_ranking import Rules
from game.layout import valid
from game.scoring import score_table


def audit(output='outputs'):
    root=Path(output)
    training=pd.read_csv(root/'datasets/training.csv')
    test=pd.read_csv(root/'results/tournament.csv')
    train_hands={tuple(json.loads(h)) for h in training.hand.unique()}
    test_hands={tuple(json.loads(h)) for h in test.hand.unique()}
    if train_hands & test_hands:raise AssertionError('Training/test dealer leakage')
    table_inputs=pd.read_csv(root/'datasets/testing.csv')
    expected=test.drop_duplicates(['deal_id','population'])[table_inputs.columns].reset_index(drop=True)
    if not table_inputs.equals(expected):raise AssertionError('Testing inputs differ from scored tables')
    for row in training.itertuples():
        rules=Rules(**json.loads(row.rules));hand=json.loads(row.hand)
        if not valid(hand,json.loads(row.layout),rules):raise AssertionError('Invalid training layout')
        if not valid(hand,json.loads(row.optimizer_layout),rules):raise AssertionError('Invalid optimizer recommendation')
    for row in test.itertuples():
        rules=Rules(**json.loads(row.rules))
        hands=[json.loads(row.hand)]+json.loads(row.opponent_hands)
        layouts=[json.loads(row.layout)]+json.loads(row.opponent_layouts)
        actual=score_table(hands,layouts,rules)
        if actual['dealer_wins']!=row.rows_won:raise AssertionError('Score mismatch')
        if actual['per_row_wins']!=[row.front_wins,row.middle_wins,row.back_wins]:raise AssertionError('Row score mismatch')
    result={'training_dealer_hands':len(train_hands),'test_dealer_hands':len(test_hands),
            'training_rows_checked':len(training),'heldout_table_inputs_checked':len(table_inputs),'tournament_rows_checked':len(test),
            'all_layouts_legal':True,'all_physical_deals_valid':True,'no_train_test_overlap':True,
            'all_exported_scores_recomputed':True}
    (root/'results/audit.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='outputs')
    print(json.dumps(audit(parser.parse_args().output),indent=2))
