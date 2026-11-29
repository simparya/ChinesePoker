from pathlib import Path

import numpy as np
import pytest

from agents.opponent_simulator import arrange
from evaluation import research
from game.deck import deal
from game.hand_ranking import Rules


def fixture():
    rng = np.random.default_rng(135)
    tables, decisions = [], []
    for _ in range(2):
        hands = deal(rng)
        rows = [arrange(hand, 'balanced', Rules(), rng) for hand in hands]
        tables.append((hands, {name: rows[1:] for name in research.POPULATIONS}))
        decisions.append({'layout': rows[0], 'seconds': .003, 'candidates': 2500})
    return tables, {'decisions': decisions, 'peak_rss_bytes': 100}


def test_equal_policies_use_deal_clusters_and_score_nine_comparisons():
    tables, run = fixture()
    metrics, paired, populations = research.summarize(tables, {'champion': run, 'challenger': run}, Rules())
    assert paired == {'mean': 0.0, 'low': 0.0, 'high': 0.0, 'n': 2, 'confidence': .95}
    assert set(populations) == set(research.POPULATIONS)
    assert all(value == paired for value in populations.values())
    assert metrics['champion'] == metrics['challenger']
    dealer = metrics['champion']
    assert 0 <= dealer['mean_rows_won'] <= 9
    assert sum(dealer['per_row_mean_wins']) == pytest.approx(dealer['mean_rows_won'])
    assert dealer['overall_tie_probability'] == 0
    assert dealer['peak_rss_bytes'] == 100


def test_a_fouled_challenger_blocks_inference():
    tables, run = fixture()
    bad = dict(run, decisions=[dict(item, layout=[[], [], []]) for item in run['decisions']])
    with pytest.raises(ValueError, match='Fouled'):
        research.summarize(tables, {'champion': run, 'challenger': bad}, Rules())


def test_peek_is_structurally_absent_from_repeatable_policy_observations(monkeypatch):
    def make_sample(dealer, rules, mixture, rng, budget):
        assert len(set(dealer)) == 13
        return np.zeros((budget, 3, 3), dtype=int)

    monkeypatch.setattr(research, 'scenarios', make_sample)
    options = (Rules(), 2, 2, 1337, lambda: 10)
    observations, tables = research.cases(*options)
    assert (observations, tables) == research.cases(*options)
    for (dealer, ranks, seed), (hands, opponents) in zip(observations, tables):
        assert dealer == hands[0] and type(seed) is int
        assert np.asarray(ranks).shape == (2, 3, 3)
        assert len(set(card for hand in hands for card in hand)) == 52
        assert not set(dealer).intersection(card for group in opponents.values()
                                            for layout in group for row in layout for card in row)


def test_unsupported_experiment_and_short_revision_stop_without_git():
    with pytest.raises(ValueError, match='bounds'):
        research.benchmark('a'*40, 'b'*40, deals=1000)
    with pytest.raises(ValueError, match='Held-out'):
        research.benchmark('a'*40, 'b'*40, purpose='heldout')
    with pytest.raises(ValueError, match='exact 40-character'):
        research.resolve(Path('.'), 'main')
