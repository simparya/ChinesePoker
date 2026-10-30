"""Describe dealt rank structure, final layouts and observed paired outcomes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import pandas as pd
import numpy as np
from scipy.stats import t
from game.cards import RANKS, SUITS, label, validate_cards
from game.hand_ranking import Rules, rank, category
from agents.rule_distiller import features, FEATURE_NAMES, predict_recipe


def profile(hand):
    hand=validate_cards(hand,13)
    ranks=Counter(c%52//4 for c in hand);mult=Counter(ranks.values())
    labels={1:('singleton','singletons'),2:('pair','pairs'),3:('trip','trips')}
    parts=[]
    for size,count in sorted(mult.items(),reverse=True):
        if size in labels:
            parts.append(f'{count} {labels[size][count!=1]}')
        else:
            parts.append(f'{count} group'+('s' if count!=1 else '')+f' of {size} equal-rank cards')
    high_single=sum(count==1 and r>=9 for r,count in ranks.items())
    unique={r+2 for r in ranks}
    if 14 in unique:unique.add(1)
    straight_windows=[]
    for start in range(1,11):
        if all(r in unique for r in range(start,start+5)):
            straight_windows.append('-'.join('A' if r==1 else RANKS[r-2] for r in range(start,start+5)))
    result=dict(zip(FEATURE_NAMES,features(hand)))
    result.update({'input_pattern':' + '.join(parts),'rank_signature':'+'.join(str(n) for n in sorted(ranks.values(),reverse=True)),
                   'singletons':mult[1],'high_singletons':high_single,
                   'pair_capacity':sum(n//2 for n in ranks.values()),
                   'rank_groups':json.dumps({RANKS[r]:n for r,n in sorted(ranks.items())},sort_keys=True),
                   'suit_counts':json.dumps({s:sum(c%4==j for c in hand) for j,s in enumerate(SUITS)},sort_keys=True),
                   'straight_windows':','.join(straight_windows),
                   'can_make_suited_five':int(max(Counter(c%4 for c in hand).values())>=5)})
    return result


def learned_trace(model,hand):
    x=features(hand)
    if model['kind']!='tree':return 'Selected recipe: '+predict_recipe(model,hand)
    node=0;steps=[]
    while model['left'][node]!=-1:
        index=model['feature'][node];cut=model['threshold'][node];left=x[index]<=cut
        steps.append(f'{FEATURE_NAMES[index]}={x[index]} {"<=" if left else ">"} {cut:g}')
        node=model['left'][node] if left else model['right'][node]
    return '; '.join(steps)+'; recipe='+model['prediction'][node]


def aggregate(frame,keys):
    records=[]
    for values,group in frame.groupby(keys,sort=True):
        if not isinstance(values,tuple):values=(values,)
        wins=group[group.rows_won>=5]
        # Cluster ratio SE: same point estimand as mean over all table uses,
        # while treating each dealer hand (not each row/table) as independent.
        clusters=group.groupby('deal_id').rows_won.agg(['sum','count'])
        n=len(clusters);mean=float(group.rows_won.mean())
        if n<2:
            ci={'low':None,'high':None}
        else:
            residual=clusters['sum']-mean*clusters['count']
            se=float(np.sqrt(n/(n-1)*(residual**2).sum())/clusters['count'].sum())
            margin=float(t.ppf(.975,n-1)*se)
            ci={'low':max(0.,mean-margin),'high':min(9.,mean+margin)}
        records.append({**dict(zip(keys,values)),'uses':len(group),'wins':len(wins),
                        'distinct_hands':group.deal_id.nunique(),'distinct_winning_hands':wins.deal_id.nunique(),
                        'observed_win_rate':len(wins)/len(group),'mean_rows_won':group.rows_won.mean(),
                        'ci95_low':ci['low'],'ci95_high':ci['high'],
                        'mean_front_wins':group.front_wins.mean(),'mean_middle_wins':group.middle_wins.mean(),
                        'mean_back_wins':group.back_wins.mean()})
    result=pd.DataFrame(records)
    result['score_rank']=result.groupby('policy').mean_rows_won.rank(ascending=False,method='min').astype(int)
    result['frequency_rank']=result.groupby('policy').wins.rank(ascending=False,method='min').astype(int)
    return result.sort_values(['policy','score_rank','wins']+keys[1:],ascending=[True,True,False]+[True]*(len(keys)-1))


def build(output='outputs'):
    root=Path(output);results=root/'results';frame=pd.read_csv(results/'tournament.csv')
    training=pd.read_csv(root/'datasets/training.csv').drop_duplicates('deal_id')
    test=frame.drop_duplicates('deal_id'); profiles=[]
    test_profiles={}
    for split,table in [('training',training),('test',test)]:
        for row in table.itertuples():
            p=profile(json.loads(row.hand))
            profiles.append({'split':split,'deal_id':row.deal_id,'hand':row.hand,'hand_labels':row.hand_labels,**p})
            if split=='test':test_profiles[row.deal_id]=p
    pd.DataFrame(profiles).to_csv(results/'dealer_starting_hands.csv',index=False)
    models={p.stem:json.loads(p.read_text())['model'] for p in (root/'models').glob('*.json')}
    records=[]
    for row in frame.itertuples():
        hand=json.loads(row.hand);layout=json.loads(row.layout);rules=Rules(**json.loads(row.rules))
        mapping={'simple':'simple','balanced_rules':'balanced','advanced':'advanced','decision_list':'decision_list','threshold':'threshold'}
        recipe='';trace=''
        if row.policy in mapping:
            model=models[mapping[row.policy]];recipe=predict_recipe(model,hand);trace=learned_trace(model,hand)
        elif row.policy=='mc':
            trace='Full legal-layout search; select highest estimated row wins on shared simulated tables. Rejected-candidate scores and original sampled tables were not saved.'
        elif row.policy=='random':trace='Uniform random legal layout; no strategic selection.'
        else:recipe=row.policy;trace='Deterministic '+row.policy+' allocation recipe.'
        records.append({**row._asdict(),**test_profiles[row.deal_id],
                        **{name+'_category':category(rank(cards,rules)) for name,cards in zip(('front','middle','back'),layout)},
                        **{name+'_cards':' '.join(label(c) for c in cards) for name,cards in zip(('front','middle','back'),layout)},
                        'selected_recipe':recipe,'decision_mechanism':trace,
                        'selected_layout_estimated_wins':row.optimizer_estimate if row.policy=='mc' else None})
    detailed=pd.DataFrame(records)
    detailed[detailed.rows_won>=5].to_csv(results/'dealer_winning_hand_profiles.csv',index=False)
    input_ranking=aggregate(detailed,['policy','input_pattern'])
    input_ranking.to_csv(results/'dealer_input_pattern_ranking.csv',index=False)
    layout_ranking=aggregate(detailed,['policy','front_category','middle_category','back_category'])
    layout_ranking[layout_ranking.wins>0].to_csv(results/'dealer_all_winning_layout_rankings.csv',index=False)
    links=aggregate(detailed,['policy','input_pattern','front_category','middle_category','back_category'])
    links.to_csv(results/'dealer_start_to_finish.csv',index=False)
    five=training[training.hand.map(lambda h:profile(json.loads(h))['input_pattern']=='5 pairs + 3 singletons')].copy()
    for name in ('front','middle','back'):five[name+'_category']='';five[name+'_cards']=''
    for index,row in five.iterrows():
        rules=Rules(**json.loads(row.rules))
        for name,cards in zip(('front','middle','back'),json.loads(row.optimizer_layout)):
            five.loc[index,name+'_category']=category(rank(cards,rules));five.loc[index,name+'_cards']=' '.join(label(c) for c in cards)
    five[['deal_id','hand_labels','optimizer_layout','optimizer_rows_won']+[n+s for n in ('front','middle','back') for s in ('_category','_cards')]].to_csv(results/'training_five_pair_examples.csv',index=False)
    write_report(root,detailed,input_ranking,layout_ranking,five)
    return detailed,input_ranking,layout_ranking


def write_report(root,detail,inputs,layouts,five):
    expert=detail[detail.policy=='mc'];winning=expert[expert.rows_won>=5]
    lines=['# From the original 13 cards to the dealer’s winning arrangement','',
           'This is a retrospective analysis of the saved simulations, not a new strategy trial. Dealer wins below mean at least 5 of 9 comparisons. Mean rows won remains the primary objective.','',
           '## How the starting hand is described','',
           'A pair means a rank appearing exactly twice in the original 13 cards. Trips and groups of four/six are counted separately, not silently counted as extra pairs. Singletons are ranks appearing once. High cards mean J/Q/K/A; high singletons count only unpaired J/Q/K/A cards. The separate pair_capacity field counts pairs extractable from larger rank groups and is not used to name the structure. Suit counts and possible straight windows are separate features.', '',
           f'The held-out set has **{expert.deal_id.nunique()} different dealer hands**, each tested against six populations. It has **no five-pair + three-singleton hands**. There are **{len(five)}** such hands in training; their optimizer estimates are exported separately and are not held-out win evidence.','',
           '## 1. Rank the original hand structures','',
           'Expert MC policy only. Rank is by mean rows won across ALL uses, including losses. CIs cluster by dealer hand using a ratio-standard-error calculation for the reported table-use mean; for these structures, each hand supplies six population outcomes. A dash means only one independent hand: no reliable group CI can be estimated.','',
           '| Score rank | Original 13-card structure | Distinct hands | Majority wins / uses | Mean wins / 9 | 95% CI |',
           '| ---: | --- | ---: | ---: | ---: | --- |']
    for r in inputs[inputs.policy=='mc'].itertuples():
        ci='—' if pd.isna(r.ci95_low) else f'{r.ci95_low:.2f}–{r.ci95_high:.2f}'
        lines.append(f'| {r.score_rank} | {r.input_pattern} | {r.distinct_hands} | {r.wins}/{r.uses} | {r.mean_rows_won:.3f} | {ci} |')
    lines += ['', '### What happened to the five-pair training hands?', '',
              'These four rows are training examples only. The last column is the optimizer’s estimated rows won on its training scenarios, NOT an observed held-out result or win probability.', '',
              '| Training deal | Front / middle / back chosen by optimizer | Training estimate / 9 |',
              '| ---: | --- | ---: |']
    for row in five.itertuples():
        lines.append(f'| {row.deal_id} | {row.front_category} / {row.middle_category} / {row.back_category} | {row.optimizer_rows_won:.3f} |')
    lines += ['', 'Even five original pairs did not always lead to pair / two pair / two pair. One hand supplied two flushes, so the optimizer broke pairs to use that suit structure. Those examples suggest what to investigate next; they do not establish a five-pair winning rule.']
    lines+=['','## 2. Rank every final layout category with an Expert majority win','',
            'Ranked by mean rows won over ALL observed uses of that category combination, not just its winning uses. Frequency rank is reported separately so a rare strong hand is not confused with a common winning layout. These are observational, unadjusted rankings—not causal comparisons of interchangeable strategies.','',
            '| Score rank | Front / middle / back | Wins / uses | Distinct hands | Mean wins / 9 | Frequency rank |',
            '| ---: | --- | ---: | ---: | ---: | ---: |']
    for r in layouts[(layouts.policy=='mc')&(layouts.wins>0)].itertuples():
        lines.append(f'| {r.score_rank} | {r.front_category} / {r.middle_category} / {r.back_category} | {r.wins}/{r.uses} | {r.distinct_hands} | {r.mean_rows_won:.3f} | {r.frequency_rank} |')
    lines+=['','The complete rankings for every dealer policy are in `dealer_all_winning_layout_rankings.csv`. The combination with the most winning tables is not necessarily the one with the highest mean score. Group ranks are descriptive; small-support categories need more independent hands.','',
            '## 3. How the dealer chose: five actual winning examples','',
            'All examples below use the mixed population. Baseline scores are paired on the same actual dealt table. They show what happened after reveal; the Expert did NOT see those actual opponent layouts when choosing. Original rejected-candidate estimates were not logged, so we cannot reconstruct an exact original counterfactual utility gap.','']
    observations={
      22:'Four original pairs did not force a front pair. The Expert used kings/fours in middle and reserved suited cards for a back flush. Its high-card front lost all three comparisons, but middle and back each swept. Compare the exact cards below rather than apply “always put a pair in front.”',
      2:'The Expert kept the three twos in middle, put the two queens in front, and made a straight in back. Greedy back-first instead put a full house at back and a straight in middle. Expert gained three front wins while giving up one back win on this table: a net gain of two.',
      3:'The four original queens were not kept together. One queen supported the middle flush; the other three joined the pair of twos in a back full house. Greedy preserved four queens at back, but the split allocation gained one front win and one middle win while retaining all three back wins on this table. The flush contains both physical copies of five of spades, allowed by the current duplicate-face setting; forbidding identical faces within a row would remove this option.',
      4:'Two original trips plus two pairs supplied two full houses: nines full of threes in middle and jacks full of eights in back. The leftover high-card front was sufficient for two additional wins. Both five-card rows swept.',
      17:'Six fours in the original hand are physically possible with two decks. They were split into four fours at back and a pair of fours in middle; this does not create a forbidden five-of-a-kind row. The resulting layout narrowly reached five total wins. A rank-heavy starting hand is not automatically dominant.'}
    for deal_id in (22,2,3,4,17):
        case=expert[(expert.deal_id==deal_id)&(expert.population=='mixed')].iloc[0]
        lines += [f'### Deal {deal_id}: {case.input_pattern}','',
                  f'Original cards: `{case.hand_labels}`.','',
                  f'Rank groups: `{case.rank_groups}`. High singletons: **{case.high_singletons}**; largest suit: **{case.max_suit_count} cards**; straight windows: **{case.straight_windows or "none"}**.','',
                  '| Row | Chosen physical cards | Category | Observed wins |','| --- | --- | --- | ---: |']
        for name in ('front','middle','back'):
            lines.append(f'| {name.title()} | {case[name+"_cards"]} | {case[name+"_category"]} | {case[name+"_wins"]}/3 |')
        paired=detail[(detail.deal_id==deal_id)&(detail.population=='mixed')]
        baseline={r.policy:r.rows_won for r in paired.itertuples()}
        lines += ['',observations[deal_id],'',
                  f'Recorded Expert estimate before evaluation: **{case.optimizer_estimate:.3f}/9**. Actual revealed outcome: **{case.rows_won}/9**. Same-table greedy: **{baseline["greedy"]}/9**; fixed balanced: **{baseline["balanced"]}/9**; simple learned: **{baseline["simple"]}/9**.','']
    lines+=['## 4. What decision information is actually available?','',
            '- **Expert:** enumerates legal layouts and maximizes expected row wins against shared sampled tables. Its original chosen estimate is logged. Rejected candidate utilities and original scenarios are unavailable; after-reveal success is not proof of the reason it chose a layout.',
            '- **Learned policies:** their exact feature checks and selected recipe can be reconstructed from the saved JSON trees. `dealer_winning_hand_profiles.csv` includes that trace. They do not run Monte Carlo for each choice.',
            '- **Baselines:** greedy and balanced use their fixed numerical recipes; random has no strategic rationale. Policies are not pooled into one invented decision story.','',
            '## 5. Strategy observations worth testing next','',
            f'1. **Do not require a front pair.** {int((winning.front_category=="high card").sum())} of {len(winning)} Expert majority wins used a high-card front. The other wins used other front categories; this does not justify always weakening front.',
            f'2. **Two productive five-card rows often carried the outcome.** {int(((winning.middle_wins==3)&(winning.back_wins==3)).sum())} of {len(winning)} Expert majority wins swept both middle and back.',
            '3. **Original rank groups are resources, not locked poker hands.** Splitting quads into a flush plus full house can help; preserving trips in middle can free a front pair and back straight. Compare the entire allocation.',
            '4. **Count suit/straight structure alongside pairs.** The same “four pairs + five singletons” label can support very different straight/flush opportunities and outcomes. High singleton count alone is not an arrangement rule.',
            '5. **Do not infer a five-pair winning recipe from this test set.** It has zero held-out examples of that structure. The training examples show optimizer choices, not independently measured success.',
            '6. **Treat these as hypotheses, not guaranteed rules.** Support is small, observations share hands across populations, exact ranks and opponents matter, and policy choices were not randomized within each hand.','',
            '## Files and reproduction','',
            '- `dealer_starting_hands.csv`: exact training/test rank groups, high singleton counts, suits and runs.',
            '- `dealer_input_pattern_ranking.csv`: every policy’s original-hand ranking.',
            '- `dealer_all_winning_layout_rankings.csv`: every observed winning final category combination, ranked per policy.',
            '- `dealer_start_to_finish.csv`: original structure → final arrangement category → outcome.',
            '- `dealer_winning_hand_profiles.csv`: winning rounds with exact cards, features, selected recipes and available traces.',
            '- `training_five_pair_examples.csv`: training-only five-pair cases; not held-out results.','',
            'Reproduce with `python -m evaluation.starting_hand_analysis`. No new simulation is run by this command.']
    (root/'results/dealer_starting_hand_analysis.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',default='outputs')
    detailed,inputs,layouts=build(parser.parse_args().output)
    print(inputs[inputs.policy=='mc'][['score_rank','input_pattern','distinct_hands','wins','uses','mean_rows_won']].to_string(index=False))
    print(layouts[(layouts.policy=='mc')&(layouts.wins>0)][['score_rank','front_category','middle_category','back_category','wins','uses','mean_rows_won']].to_string(index=False))
