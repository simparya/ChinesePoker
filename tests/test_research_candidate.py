import numpy as np
import pytest

from agents.monte_carlo_optimizer import optimize
from agents.opponent_simulator import DEFAULT_MIXTURE, scenarios
from agents.research_candidate import decide
from agents.tradeoff_evaluator import RECIPES, recipe_index, shortlist as select_shortlist
from evaluation import research_experiments
from game.hand_ranking import Rules
from game.layout import enumerate_layouts, valid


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


def test_size_sweep_reuses_the_full_search_layouts_and_sample(monkeypatch):
    baseline_inputs = []
    candidate_inputs = []

    def full(layouts, mixture, rng, *, sampled):
        baseline_inputs.append((layouts, mixture, rng.bit_generator.state, sampled))
        return optimize(layouts, mixture, rng, sampled=sampled)

    def shortlist(layouts, mixture, rng, sampled, *, shortlist_size, fallback):
        assert fallback is False
        candidate_inputs.append((shortlist_size, layouts, mixture, rng.bit_generator.state, sampled))
        return decide(layouts, mixture, rng, sampled, shortlist_size=shortlist_size, fallback=fallback)

    monkeypatch.setattr(research_experiments, 'optimize', full)
    monkeypatch.setattr(research_experiments, 'decide', shortlist)
    sizes = [8, 32, 96]
    report = research_experiments.compare_shortlist(deals=1, budget=2, seed=9182, shortlist_sizes=sizes)

    assert len(baseline_inputs) == 1
    assert [size for size, *_ in candidate_inputs] == sizes
    base_layouts, base_mixture, base_rng, base_sample = baseline_inputs[0]
    assert not base_sample.flags.writeable
    for _, layouts, mixture, rng, sample in candidate_inputs:
        assert layouts is base_layouts and sample is base_sample
        assert mixture == base_mixture and rng == base_rng

    assert report['shortlist_sizes'] == sizes
    comparison, = report['comparisons']
    full = comparison['full']
    assert report['summary']['full']['mean_candidates'] == full['candidates']
    for size in sizes:
        pair = comparison['shortlists'][str(size)]
        policy = pair['shortlist']
        summary = report['summary']['by_shortlist_size'][str(size)]
        assert 0 < policy['candidates'] <= size
        assert summary['mean_candidates'] == policy['candidates']
        assert summary['mean_optimizer_seconds'] == policy['optimizer_seconds']
        assert summary['mean_sampled_regret'] == pytest.approx(
            full['sampled_expected_rows_won'] - policy['sampled_expected_rows_won'])
        assert summary['mean_realized_delta_by_population'] == {
            population: wins - full['realized_rows_won'][population]
            for population, wins in policy['realized_rows_won'].items()
        }


@pytest.mark.parametrize('sizes', [[], [7], [513], [96, 96], list(range(8, 17))],
                         ids=['empty', 'below-recipe-minimum', 'above-budget', 'duplicate', 'too-many'])
def test_size_sweep_rejects_invalid_limits(sizes):
    with pytest.raises(ValueError, match='distinct shortlist sizes'):
        research_experiments.compare_shortlist(shortlist_sizes=sizes)



@pytest.mark.parametrize('rules', [Rules(), Rules(five_of_a_kind='highest',
                                                  duplicate_faces='forbid_within_row',
                                                  equal_rows_legal=False)], ids=['default', 'strict'])
def test_columnwise_shortlist_keeps_baseline_order_and_recipe_anchors(rules):
    hand = (0, 52, 3, 8, 14, 22, 25, 32, 38, 44, 46, 49, 51)
    layouts = enumerate_layouts(hand, rules)
    anchors = {recipe_index(layouts, name) for name in RECIPES}

    for limit in (len(RECIPES), 32, 96):
        baseline = select_shortlist(layouts, limit)
        experimental = select_shortlist(layouts, limit, columnwise_distances=True)

        assert np.array_equal(experimental, baseline)
        assert 0 < len(experimental) <= limit
        assert anchors <= set(experimental)
        assert np.all(np.diff(experimental) > 0)



def test_ambiguous_shortlist_recovers_an_omitted_optimum_on_the_same_scenarios(monkeypatch):
    from agents import research_candidate

    rules = Rules(five_of_a_kind='highest', duplicate_faces='forbid_within_row', equal_rows_legal=False)
    hand = (96, 39, 64, 84, 1, 15, 69, 16, 62, 71, 19, 7, 102)
    layouts = enumerate_layouts(hand, rules)
    _, hypothetical, policy_seed = np.random.SeedSequence(9182).spawn(3)[2].spawn(3)
    sampled = scenarios(hand, rules, DEFAULT_MIXTURE, np.random.default_rng(hypothetical), 3)
    observed = []

    def score(candidates, mixture, rng, *, sampled):
        observed.append((len(candidates.ids), sampled))
        return optimize(candidates, mixture, rng, sampled=sampled)

    monkeypatch.setattr(research_candidate, 'optimize', score)
    pruned = decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled, fallback=False)
    guarded = decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled)
    result = optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled=sampled)

    assert [count for count, _ in observed] == [96, 96, len(layouts.ids)]
    assert all(sample is sampled for _, sample in observed)
    assert guarded.partition_id == result.partition_id
    assert guarded.expected_wins - pruned.expected_wins == pytest.approx(1 / 3)
    assert valid(hand, guarded.layout, rules)


def test_clear_sampled_lead_keeps_the_legal_shortlist_choice(monkeypatch):
    from agents import research_candidate

    hand = (0, 52, 3, 8, 14, 22, 25, 32, 38, 44, 46, 49, 51)
    layouts = enumerate_layouts(hand, Rules())
    front = layouts.strengths[:, 0]
    leader, runner = int(np.argmax(front)), int(np.argmin(front))
    monkeypatch.setattr(research_candidate, 'shortlist', lambda *args, **kwargs: [leader, runner])
    threshold = int(layouts.strengths.max()) + 1
    sampled = np.tile([front[leader], threshold, threshold], (3, 3, 1))

    decision = decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(1), sampled)

    assert decision.candidate_count == 2
    assert decision.partition_id == layouts.ids[leader]
    assert decision.expected_wins == 3
    assert valid(hand, decision.layout, layouts.rules)


def test_downside_summary_counts_deals_and_preserves_opposing_population_effects():
    def measurement(first, second):
        rows = {'reference': first, 'focused': second}
        return {'realized_wins_by_row': rows,
                'realized_rows_won': {population: sum(wins) for population, wins in rows.items()}}

    unguarded = measurement([2, 1, 1], [1, 1, 1])
    guarded = measurement([0, 1, 1], [2, 2, 2])
    rows = [
        research_experiments.paired_outcome(1, 2, unguarded, guarded),
        research_experiments.paired_outcome(2, 1, unguarded, unguarded),
    ]
    report = research_experiments.summarize_downside(rows)

    assert report['overall']['n'] == 2
    assert report['overall']['mean'] == .25
    assert report['by_population']['reference']['mean'] == -1
    assert report['by_population']['focused']['mean'] == 1.5
    assert report['by_duplicate_group']['duplicate_heavy']['mean'] == .5
    assert report['by_duplicate_group']['other']['mean'] == 0
    assert report['by_duplicate_group']['duplicate_heavy']['low'] is None
    assert report['by_row']['front']['mean'] == -.25
    assert report['worst_example']['delta'] == {'total': -2, 'front': -2, 'middle': 0, 'back': 0}
    assert report['best_example']['delta']['total'] == 3
    empty_group = research_experiments.summarize_downside(rows[:1])['by_duplicate_group']['other']
    assert empty_group['n'] == 0
    assert empty_group['mean'] is empty_group['worst_delta'] is None


def test_downside_scores_actual_tables_after_both_policies_share_the_sample(monkeypatch):
    decisions = []
    actual_score = research_experiments.score_table

    def candidate(layouts, mixture, rng, sampled, *, shortlist_size, fallback):
        decisions.append((shortlist_size, fallback, layouts, sampled))
        return decide(layouts, mixture, rng, sampled, shortlist_size=shortlist_size, fallback=fallback)

    def score(*args):
        assert len(decisions) == 4
        return actual_score(*args)

    monkeypatch.setattr(research_experiments, 'decide', candidate)
    monkeypatch.setattr(research_experiments, 'score_table', score)
    report = research_experiments.compare_shortlist(deals=1, budget=2, seed=9182,
                                                    shortlist_sizes=[16, 96], fallback=True, downside=True)
    assert [entry[:2] for entry in decisions] == [(16, False), (16, True), (96, False), (96, True)]
    assert all(layouts is decisions[0][2] and sampled is decisions[0][3] for _, _, layouts, sampled in decisions)
    for size in ('16', '96'):
        result = report['downside']['by_shortlist_size'][size]
        assert result['overall']['n'] == 1
        comparison, = result['comparisons']
        for population, delta in comparison['by_population'].items():
            assert result['by_population'][population]['mean'] == delta['total']
            assert sum(delta[name] for name in ('front', 'middle', 'back')) == delta['total']
