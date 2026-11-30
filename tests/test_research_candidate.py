import numpy as np
import pytest

from agents.monte_carlo_optimizer import optimize
from agents.opponent_simulator import DEFAULT_MIXTURE
from agents.research_candidate import decide
from evaluation import research_experiments
from game.hand_ranking import Rules
from game.layout import enumerate_layouts


def test_shortlist_resolves_ties_reproducibly_and_keeps_both_physical_copies():
    hand = (0, 52, 3, 8, 14, 22, 25, 32, 38, 44, 46, 49, 51)
    layouts = enumerate_layouts(hand, Rules())
    sampled = np.zeros((2, 3, 3), dtype=np.int64)
    sampled.setflags(write=False)

    full = optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(1), sampled=sampled)
    first = decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(1), sampled)
    second = decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(2), sampled)

    assert first.partition_id == second.partition_id
    assert first.expected_wins == second.expected_wins == full.expected_wins == 9
    assert first.candidate_count <= 96 < full.candidate_count
    assert tuple(map(len, first.layout)) == (3, 5, 5)
    assert sorted(card for row in first.layout for card in row) == sorted(hand)


def test_diagnostic_keeps_sampled_regret_separate_from_realized_delta():
    rules = Rules(five_of_a_kind='highest', duplicate_faces='forbid_within_row', equal_rows_legal=False)
    options = dict(deals=3, budget=3, seed=9182, rules=rules)
    report = research_experiments.compare_shortlist(**options)
    assert report['purpose'] == 'development'
    assert report['rules'] == rules.metadata()
    assert report['deals'] == len(report['comparisons']) == 3
    assert report['summary']['max_sampled_regret'] == pytest.approx(1 / 3)
    for row in report['comparisons']:
        full, shortlist = row['full'], row['shortlist']
        assert row['sampled_regret'] == pytest.approx(
            full['sampled_expected_rows_won'] - shortlist['sampled_expected_rows_won'])
        assert row['sampled_regret'] >= -1e-12
        assert row['same_partition'] == (full['partition_id'] == shortlist['partition_id'])
        assert full['candidates'] >= shortlist['candidates']
        assert set(full['realized_rows_won']) == set(shortlist['realized_rows_won'])
        assert all(0 <= wins <= 9 for wins in shortlist['realized_rows_won'].values())
    deltas = report['summary']['mean_realized_delta_by_population']
    assert deltas['reference'] == pytest.approx(-2 / 3)
    for population, delta in deltas.items():
        assert delta == sum(row['shortlist']['realized_rows_won'][population]
                            - row['full']['realized_rows_won'][population] for row in report['comparisons']) / report['deals']

    repeated = research_experiments.compare_shortlist(**options)
    for result in (report, repeated):
        for row in result['comparisons']:
            for policy in ('full', 'shortlist'):
                del row[policy]['optimizer_seconds']
    assert report == repeated
