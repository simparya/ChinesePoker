"""Retrospective diagnostic for the manual safety fallback; no new held-out claim."""
import argparse
import json
from pathlib import Path
import time
import pandas as pd
from agents.human_rules import safe_fallback
from game.hand_ranking import Rules
from game.scoring import score_table
from .metrics import interval


def evaluate(output='outputs'):
    root=Path(output)/'results';frame=pd.read_csv(root/'tournament.csv');records=[]
    for row in frame.drop_duplicates(['deal_id','population']).itertuples():
        hand=json.loads(row.hand);rules=Rules(**json.loads(row.rules))
        started=time.perf_counter();layout=safe_fallback(hand,rules);seconds=time.perf_counter()-started
        score=score_table([hand]+json.loads(row.opponent_hands),[layout]+json.loads(row.opponent_layouts),rules)
        records.append({'deal_id':row.deal_id,'population':row.population,'policy':'manual_fallback',
                        'rows_won':score['dealer_wins'],'layout':json.dumps(layout),
                        'computer_seconds':seconds,'illegal':0,'rules':row.rules})
    result=pd.DataFrame(records);result.to_csv(root/'human_fallback.csv',index=False)
    summary=interval(result.groupby('deal_id').rows_won.mean(),(0,9))
    summary.update({'tables':len(result),'interpretation':'Retrospective reuse of pilot tables; safety only, not a winning policy.',
                    'human_time_measured':False,'illegal_layouts_observed':int(result.illegal.sum()),
                    'assumptions':'Equal row strengths must be legal; see rules column for full settings.'})
    (root/'human_fallback_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',default='outputs')
    print(json.dumps(evaluate(parser.parse_args().output),indent=2))
