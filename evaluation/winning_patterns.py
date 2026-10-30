"""Extract observed dealer-majority rounds and describe their layout categories."""
import argparse
import json
from pathlib import Path
import pandas as pd
from game.cards import label
from game.hand_ranking import Rules, rank, category

ROWS=('front','middle','back')


def extract(output='outputs'):
    root=Path(output)/'results'
    source=root/'tournament.csv'
    frame=pd.read_csv(source)
    for name in ROWS:
        frame[name+'_category']=''
        frame[name+'_cards']=''
    for i,row in frame.iterrows():
        rules=Rules(**json.loads(row.rules));layout=json.loads(row.layout)
        for name,cards in zip(ROWS,layout):
            frame.loc[i,name+'_category']=category(rank(cards,rules))
            frame.loc[i,name+'_cards']=' '.join(label(c) for c in cards)
    frame['dealer_majority_win']=(frame.rows_won>=5).astype(int)
    winners=frame[frame.dealer_majority_win==1].copy()
    winners.to_csv(root/'dealer_winning_rounds.csv',index=False)
    group_fields=['policy']+[r+'_category' for r in ROWS]
    summary=frame.groupby(group_fields,sort=True).agg(
        uses=('rows_won','size'),wins=('dealer_majority_win','sum'),
        distinct_dealer_hands=('deal_id','nunique'),mean_rows_won=('rows_won','mean'),
        mean_front_wins=('front_wins','mean'),mean_middle_wins=('middle_wins','mean'),
        mean_back_wins=('back_wins','mean')).reset_index()
    policy_wins=winners.groupby('policy').size().to_dict()
    summary['observed_win_rate']=summary.wins/summary.uses
    summary['share_of_policy_wins']=summary.apply(lambda r:r.wins/policy_wins[r.policy] if policy_wins.get(r.policy,0) else 0.,axis=1)
    winning_support=winners.groupby(group_fields).deal_id.nunique().to_dict()
    summary['distinct_winning_dealer_hands']=[winning_support.get(tuple(row),0) for row in summary[group_fields].itertuples(index=False,name=None)]
    summary=summary.sort_values(['policy','wins','uses']+group_fields[1:],ascending=[True,False,False,True,True,True])
    summary.to_csv(root/'dealer_combination_summary.csv',index=False)
    by_policy=frame.groupby('policy').agg(tables=('rows_won','size'),majority_wins=('dealer_majority_win','sum'),independent_dealer_hands=('deal_id','nunique')).reset_index()
    by_policy['observed_majority_win_rate']=by_policy.majority_wins/by_policy.tables
    by_policy.to_csv(root/'dealer_win_summary.csv',index=False)
    lines=['# Which combinations appeared in dealer-winning rounds?','',
           '**Definition:** a dealer win here means winning at least 5 of 9 row comparisons. Dealer-favored ties are included. The primary competition metric remains mean rows won, not this majority threshold.','',
           f'Source: `{source.as_posix()}`. This is simulated tournament data, not recorded human matches. There are {frame.deal_id.nunique()} distinct dealer hands, reused across {frame.population.nunique()} opponent populations and {frame.policy.nunique()} policies; repeated policy/table outcomes are not independent hands.','',
           '## Most common winning combinations','',
           'Rows below are front / middle / back. “Wins” counts majority-winning tables; “uses” includes losing uses too. Frequency among winners is not proof that a combination is intrinsically best.','']
    for policy,title in [('mc','Expert Monte Carlo dealer'),('simple','Simple learned dealer')]:
        subset=summary[(summary.policy==policy)&(summary.wins>0)].head(7)
        counts=by_policy[by_policy.policy==policy].iloc[0]
        lines += [f'### {title}','',f'{int(counts.majority_wins)} majority wins out of {int(counts.tables)} tested tables.','',
                  '| Front | Middle | Back | Wins / uses | Share of this policy’s wins | Distinct winning dealer hands |',
                  '| --- | --- | --- | ---: | ---: | ---: |']
        for row in subset.itertuples():
            lines.append(f'| {row.front_category} | {row.middle_category} | {row.back_category} | {row.wins}/{row.uses} | {row.share_of_policy_wins:.1%} | {row.distinct_winning_dealer_hands} |')
        lines.append('')
    top=summary[(summary.policy=='mc')&(summary.wins>0)].iloc[0]
    chosen=winners[(winners.policy=='mc') &
        (winners.front_category==top.front_category)&(winners.middle_category==top.middle_category)&(winners.back_category==top.back_category)]
    example=chosen.sort_values(['deal_id','population']).iloc[0]
    lines += ['## Main finding','',
              f'The most frequent winning Expert pattern was **{top.front_category} front + {top.middle_category} middle + {top.back_category} back**. It appeared in {int(top.wins)} of {int(policy_wins["mc"])} Expert winning tables, across only {int(top.distinct_winning_dealer_hands)} distinct dealer hands.','',
              f'In those winning uses, average row wins were front **{chosen.front_wins.mean():.2f}/3**, middle **{chosen.middle_wins.mean():.2f}/3**, back **{chosen.back_wins.mean():.2f}/3**. This describes how the observed wins were obtained; it does not identify a causal or guaranteed strategy.','',
              '**Human takeaway:** compare preserving two competitive five-card rows with upgrading front. A weaker front can be worthwhile when middle and back produce more total wins. Do not force this exact pattern when the dealt cards do not support it.','',
              '## Actual Expert example','',
              f'Deal {example.deal_id}, population `{example.population}`: **{example.rows_won}/9** row wins.','',
              '| Row | Physical cards | Category | Comparisons won |','| --- | --- | --- | ---: |']
    for name in ROWS:
        lines.append(f'| {name.title()} | {example[name+"_cards"]} | {example[name+"_category"]} | {example[name+"_wins"]}/3 |')
    lines += ['', '## Limits','',
              f'- The leading combination comes from only {int(top.distinct_winning_dealer_hands)} distinct dealer hands in this pilot. A perfect observed rate for a small subgroup is not a guaranteed future win.',
              '- Combinations were selected by policies, not assigned randomly. Hand quality, opponent policy and exact ranks/kickers also affect outcomes.',
              '- Different policies often reuse the same layout. Pooling them would overstate the amount of independent evidence.',
              '- This is a retrospective descriptive extraction. No new simulation or human-play validation was performed.', '',
              'Reproduce: `python -m evaluation.winning_patterns`. Detailed cards and opponents are in `dealer_winning_rounds.csv`; all winning and losing uses are summarized in `dealer_combination_summary.csv`.']
    (root/'dealer_winning_analysis.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return winners,summary,by_policy


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',default='outputs')
    winners,summary,policies=extract(parser.parse_args().output)
    print(policies.to_string(index=False))
    print(summary[summary.policy=='mc'].head(7).to_string(index=False))
