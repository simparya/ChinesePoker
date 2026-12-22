from copy import deepcopy
from math import inf, nextafter

import pytest

from automation.research_promotion import REGISTRATION_FIELDS, assess, validate_paired_evidence


@pytest.fixture
def evidence():
    champion, challenger = 'a' * 40, 'b' * 40
    report = dict(version=1, purpose='heldout', champion_sha=champion, challenger_sha=challenger,
                  rules={'duplicate_faces': 'allow', 'five_of_a_kind': 'forbidden', 'equal_rows_legal': True},
                  manifest_sha256='e' * 64,
                  seed=81, deals=40, budget=8, populations=['mixed'], referee_sha='c' * 40,
                  methods={'champion': 'full', 'challenger': 'pruned'}, opponent_mc_budget=4,
                  opponent_policies={'mixed': ['front', 'middle', 'greedy']},
                  hypothetical_mixture={'greedy': .5, 'balanced': .5},
                  environment={'python': '3.12', 'platform': 'test', 'dependencies': {'numpy': '2'}})
    interval = dict(mean=.3, low=.12, high=.48, n=40, confidence=.95)
    report.update(paired=interval, by_population={'mixed': dict(interval)},
                  policies={name: dict(lower_tail_rows_won=3, illegal_arrangements=0, p95_latency_seconds=.2)
                            for name in ('champion', 'challenger')})
    report['policies']['champion']['mean_rows_won'] = 5.0
    report['policies']['challenger']['mean_rows_won'] = 5.3
    registration = {key: deepcopy(report[key]) for key in REGISTRATION_FIELDS}
    registration.update(research_week='2026-48', promotion=dict(min_deals=40, min_effect=.1,
                        max_population_loss=.1, max_tail_loss=0, max_latency_ratio=1.2,
                        max_p95_latency_seconds=.3))
    qa = dict(challenger_sha=challenger, independent_review=True, checks_passed=True, no_hidden_information=True)
    return report, registration, qa


def test_passing_evidence_is_advisory_and_cannot_be_consumed_twice(evidence):
    decision = assess(*evidence)
    assert decision['status'] == 'eligible_for_human_review'
    assert assess(*evidence, consumed=[decision['evaluation']])['status'] == 'retain_champion'


def test_conflicting_population_mean_consumes_holdout(evidence):
    report, _, _ = evidence
    report['by_population']['mixed'].update(mean=-.05, low=-.09, high=-.01)
    decision = assess(*evidence)
    assert decision['status'] == 'retain_champion'
    assert 'population means' in decision['reasons'][0]
    assert decision['evaluation']['seed'] == report['seed']
    report['by_population']['mixed'] = dict(report['paired'])
    replay = assess(*evidence, consumed=[decision['evaluation']])
    assert replay['status'] == 'retain_champion'
    assert replay['evaluation'] is None


@pytest.mark.parametrize('overall,expected', [
    (.3, 'eligible_for_human_review'),  # (.2 + .4) / 2 differs by a rounding bit.
    (.3000000001, 'retain_champion'),
    (.4, 'retain_champion'),
])
def test_paired_mean_uses_equal_population_weights(evidence, overall, expected):
    report, registration, _ = evidence
    for record in (report, registration):
        record['populations'].append('focused')
        record['opponent_policies']['focused'] = ['middle', 'middle', 'middle']
    report['by_population'] = {
        'focused': dict(report['paired'], mean=.4, low=.25, high=.55),
        'mixed': dict(report['paired'], mean=.2, low=.05, high=.35),
    }
    report['paired']['mean'] = overall
    report['policies']['challenger']['mean_rows_won'] = 5.0 + overall
    assert assess(*evidence)['status'] == expected


@pytest.mark.parametrize('source', ['population', 'policy'])
@pytest.mark.parametrize('direction', [-1, 1], ids=['below', 'above'])
@pytest.mark.parametrize('gap,accepted', [
    pytest.param(1e-12, True, id='at-limit'),
    pytest.param(nextafter(1e-12, inf), False, id='just-outside'),
])
def test_paired_evidence_uses_inclusive_absolute_tolerance(evidence, source, direction, gap, accepted):
    report, _, _ = evidence
    # A zero reference keeps the boundary exact in binary floating point.
    report['paired'].update(mean=0, low=-.1)
    population = report['by_population']['mixed']
    population.update(mean=0, low=-.1)
    champion = report['policies']['champion']
    challenger = report['policies']['challenger']
    champion['mean_rows_won'] = challenger['mean_rows_won'] = 0
    if source == 'population':
        population['mean'] = direction * gap
    else:
        (challenger if direction > 0 else champion)['mean_rows_won'] = gap

    if accepted:
        mean, _, _ = validate_paired_evidence(report)
        assert mean == 0
    else:
        with pytest.raises(ValueError, match=f'{source} means'):
            validate_paired_evidence(report)


def test_policy_mean_discrepancy_cannot_use_relative_tolerance(evidence):
    report, _, _ = evidence
    # This gap exceeds the absolute limit but fits a 1e-9 relative tolerance at .3.
    report['policies']['challenger']['mean_rows_won'] = 5.3000000001

    with pytest.raises(ValueError, match='policy means'):
        validate_paired_evidence(report)


@pytest.mark.parametrize('defect', ['empty', 'unexpected', 'substituted'])
def test_paired_evidence_requires_exact_frozen_population_keys(evidence, defect):
    report, _, _ = evidence
    intervals = report['by_population']
    if defect != 'empty':
        intervals['unregistered'] = dict(intervals['mixed'])
    if defect != 'unexpected':
        del intervals['mixed']

    with pytest.raises(ValueError, match='Missing or unexpected frozen population evidence'):
        validate_paired_evidence(report)


@pytest.mark.parametrize('paired_low,mixed_low,focused_low,reason', [
    pytest.param(.12, -.1, .25, None, id='population-at-loss-limit'),
    pytest.param(.12, -.11, .25, 'Loss guardrail not met for mixed', id='first-population-exceeds-loss-limit'),
    pytest.param(.12, .25, -.11, 'Loss guardrail not met for focused', id='second-population-exceeds-loss-limit'),
    pytest.param(0, .12, .25, 'Primary paired improvement is inconclusive or too small', id='overall-inconclusive'),
])
def test_promotion_checks_confidence_bounds_independently(evidence, paired_low, mixed_low, focused_low, reason):
    report, registration, _ = evidence
    for record in (report, registration):
        record['populations'].append('focused')
        record['opponent_policies']['focused'] = ['middle', 'middle', 'middle']
    report['by_population']['focused'] = dict(report['by_population']['mixed'], low=focused_low)
    report['paired']['low'] = paired_low
    report['by_population']['mixed']['low'] = mixed_low

    decision = assess(*evidence)

    assert decision['status'] == ('eligible_for_human_review' if reason is None else 'retain_champion')
    assert decision['reasons'] == ([] if reason is None else [reason])


@pytest.mark.parametrize('field,value', [('n', 39), ('mean', True), ('mean', float('nan'))])
def test_population_evidence_requires_valid_deal_summary(evidence, field, value):
    evidence[0]['by_population']['mixed'][field] = value
    assert assess(*evidence)['status'] == 'retain_champion'


@pytest.mark.parametrize('missing', [True, False])
def test_paired_evidence_requires_policy_mapping(evidence, missing):
    report = evidence[0]
    if missing:
        del report['policies']
    else:
        report['policies'] = []
    with pytest.raises(ValueError):
        validate_paired_evidence(report)


@pytest.mark.parametrize('policy', ['champion', 'challenger'])
@pytest.mark.parametrize('defect', ['missing_record', 'null_record', 'missing_mean'])
def test_paired_evidence_requires_policy_mean(evidence, policy, defect):
    report = evidence[0]
    scores = report['policies']
    if defect == 'missing_record':
        del scores[policy]
    elif defect == 'null_record':
        scores[policy] = None
    else:
        del scores[policy]['mean_rows_won']
    with pytest.raises(ValueError):
        validate_paired_evidence(report)


@pytest.mark.parametrize('score', [5.0, None, False, 10, float('nan')])
def test_policy_scores_must_support_paired_gain(evidence, score):
    report = evidence[0]
    report['policies']['champion']['mean_rows_won'] = 6.0
    challenger = report['policies']['challenger']
    if score is None:
        del challenger['mean_rows_won']
    else:
        challenger['mean_rows_won'] = score
    decision = assess(*evidence)
    assert decision['status'] == 'retain_champion'
    assert decision['evaluation']['seed'] == report['seed']


@pytest.mark.parametrize('prior_field', ['seed', 'manifest_sha256', 'research_week'])
def test_reuse_fails_even_with_an_otherwise_distinct_registration(evidence, prior_field):
    previous = dict(seed=999, manifest_sha256='d'*64, research_week='2026-46')
    previous[prior_field] = assess(*evidence)['evaluation'][prior_field]
    assert assess(*evidence, consumed=[previous])['evaluation'] is None


@pytest.mark.parametrize('field,value', [('purpose', 'smoke'), ('champion_sha', 'c'*40), ('seed', 0),
                                        ('methods', {'champion': 'full', 'challenger': 'full'})])
def test_unregistered_and_diagnostic_results_cannot_qualify(evidence, field, value):
    report, registration, qa = evidence
    report[field] = value
    assert assess(report, registration, qa)['evaluation'] is None
    assert assess(report, registration, qa)['status'] == 'retain_champion'


@pytest.mark.parametrize('target,field,value', [
    ('paired', 'low', 0),
    ('paired', 'n', 120),
    ('mixed', 'low', -.11),
    ('challenger', 'lower_tail_rows_won', 2),
    ('challenger', 'p95_latency_seconds', .25),
    ('challenger', 'illegal_arrangements', 1),
    ('champion', 'p95_latency_seconds', float('nan')),
    ('qa', 'no_hidden_information', False),
])
def test_completed_but_rejected_evaluation_is_still_consumed(evidence, target, field, value):
    report, registration, qa = evidence
    selectors = {'qa': qa, 'paired': report['paired'], **report['policies'], **report['by_population']}
    selectors[target][field] = value
    decision = assess(report, registration, qa)
    assert decision['status'] == 'retain_champion'
    assert decision['evaluation']['seed'] == report['seed']


@pytest.mark.parametrize('week', ['２０２６-48', '2026-٤٨'])
def test_research_week_rejects_unicode_digit_aliases(evidence, week):
    report, registration, qa = evidence
    registration['research_week'] = week
    decision = assess(report, registration, qa)
    assert decision['status'] == 'retain_champion'
    assert decision['evaluation'] is None
    assert decision['reasons'] == ['Research week must use YYYY-WW']


@pytest.mark.parametrize('rejection', ['inconclusive', 'conflicting'])
def test_cli_records_a_completed_rejection_and_blocks_a_replay(evidence, tmp_path, monkeypatch, capsys, rejection):
    import json
    import sys
    from automation.research_promotion import main

    report, registration, qa = evidence
    if rejection == 'conflicting':
        report['by_population']['mixed']['mean'] = .2
    else:
        report['paired']['low'] = 0
    arguments = ['research_promotion']
    for name, data in zip(('report', 'registration', 'qa'), (report, registration, qa)):
        path = tmp_path / name
        path.write_text(json.dumps(data))
        arguments.extend(['--' + name, str(path)])
    state = tmp_path / 'shared' / 'promotion' / 'state.json'
    arguments.extend(['--state', str(state)])
    monkeypatch.setattr(sys, 'argv', arguments)
    with pytest.raises(SystemExit, match='1'):
        main()
    assert not state.parent.exists()
    capsys.readouterr()
    monkeypatch.setattr(sys, 'argv', [*arguments, '--new-state'])
    with pytest.raises(SystemExit, match='1'):
        main()
    assert json.loads(capsys.readouterr().out)['status'] == 'retain_champion'
    assert len(json.loads(state.read_text())['heldout_evaluations']) == 1
    assert not state.with_suffix('.json.lock').exists()
    monkeypatch.setattr(sys, 'argv', arguments)
    with pytest.raises(SystemExit, match='1'):
        main()
    assert 'already been consumed' in capsys.readouterr().out


def test_cli_reports_existing_lock_and_leaves_it_intact(tmp_path, monkeypatch, capsys):
    import sys
    from automation.research_promotion import main

    state = tmp_path / 'state.json'
    lock = state.with_suffix('.json.lock')
    lock.write_text('another run owns this lock')
    monkeypatch.setattr(sys, 'argv', ['research_promotion', '--report', 'unused.json',
                                     '--registration', 'unused.json', '--qa', 'unused.json',
                                     '--state', str(state), '--new-state'])
    with pytest.raises(SystemExit, match='1'):
        main()
    error = capsys.readouterr().err
    assert str(lock) in error
    assert 'only after confirming no other run is active' in error
    assert lock.read_text() == 'another run owns this lock'
    assert not state.exists()
