import json
import pandas as pd
from game.cards import label
from game.hand_ranking import Rules,rank,category


def test_all_and_only_majority_winners_are_exported():
    source=pd.read_csv('outputs/results/tournament.csv')
    winners=pd.read_csv('outputs/results/dealer_winning_rounds.csv')
    keys=['deal_id','population','policy']
    expected=source[source.rows_won>=5]
    assert set(expected[keys].itertuples(index=False,name=None))==set(winners[keys].itertuples(index=False,name=None))
    assert len(winners)==len(expected)
    for row in winners.itertuples():
        rules=Rules(**json.loads(row.rules))
        for name,cards in zip(('front','middle','back'),json.loads(row.layout)):
            assert getattr(row,name+'_category')==category(rank(cards,rules))
            assert getattr(row,name+'_cards')==' '.join(label(c) for c in cards)


def test_combination_summary_uses_all_outcomes_and_unique_hand_support():
    source=pd.read_csv('outputs/results/tournament.csv')
    summary=pd.read_csv('outputs/results/dealer_combination_summary.csv')
    assert summary.uses.sum()==len(source)
    assert summary.wins.sum()==(source.rows_won>=5).sum()
    assert ((summary.observed_win_rate-summary.wins/summary.uses).abs()<1e-12).all()
    for policy,group in summary.groupby('policy'):
        assert group.wins.sum()==((source.policy==policy)&(source.rows_won>=5)).sum()
        assert abs(group.share_of_policy_wins.sum()-1)<1e-12
    top=summary[(summary.policy=='mc')&(summary.front_category=='high card')&(summary.middle_category=='flush')&(summary.back_category=='full house')].iloc[0]
    assert top.wins==9 and top.uses==9 and top.distinct_winning_dealer_hands==2
