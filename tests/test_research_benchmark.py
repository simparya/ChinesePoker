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


@pytest.fixture
def frozen_trial(monkeypatch):
    identities = {'champion_sha': 'a' * 40, 'challenger_sha': 'b' * 40, 'referee_sha': 'c' * 40}
    rules = Rules(five_of_a_kind='highest')
    environment = {'python': 'test', 'platform': 'test', 'dependencies': {}}
    def pins(root, champion, challenger, *, extra_referee_files):
        assert 'evaluation/research_registration.py' in extra_referee_files
        assert 'automation/research_promotion.py' in extra_referee_files
        return identities

    monkeypatch.setattr(research, 'pinned_revisions', pins)
    monkeypatch.setattr(research, 'export_revision', lambda *args: None)
    monkeypatch.setattr(research, 'load_rules', lambda path: rules)
    monkeypatch.setattr(research, 'experiment_environment', lambda: environment)
    return {
        'version': 1, 'research_week': '2026-49', **identities,
        **research.experiment_design(rules, 40, 16, 280491),
        'methods': {'champion': 'full', 'challenger': 'experimental'}, 'environment': environment,
        'promotion': {'min_deals': 40, 'min_effect': .1, 'max_population_loss': .25, 'max_tail_loss': 0,
                      'max_latency_ratio': 1.25, 'max_p95_latency_seconds': 2},
    }


def test_registered_benchmark_uses_frozen_settings(frozen_trial, monkeypatch):
    methods = []

    def cases(rules, deals, budget, seed, remaining):
        assert rules.five_of_a_kind == 'highest'
        assert (deals, budget, seed) == (40, 16, frozen_trial['seed'])
        return [], []

    def evaluate(snapshot, payload, remaining):
        methods.append(payload['method'])
        return {}

    monkeypatch.setattr(research, 'cases', cases)
    monkeypatch.setattr(research, '_evaluate', evaluate)
    monkeypatch.setattr(research, 'summarize', lambda *args: ({}, {}, {}))
    report = research.benchmark_registered(frozen_trial)

    assert report['purpose'] == 'heldout'
    assert methods == ['full', 'experimental']
    assert all(report[field] == frozen_trial[field] for field in research.REGISTRATION_FIELDS)


@pytest.mark.parametrize('field,change', [
    ('referee_sha', 'f' * 40),
    ('rules', {'five_of_a_kind': 'forbidden'}),
    ('environment', {}),
    ('opponent_mc_budget', 8),
], ids=['referee', 'rules', 'environment', 'opponent-budget'])
def test_registered_mismatch_stops_before_generating_cases(frozen_trial, field, change, monkeypatch):
    def unexpected(*args):
        pytest.fail('A mismatched registration must not generate any cases')

    monkeypatch.setattr(research, 'cases', unexpected)
    with pytest.raises(ValueError, match='registered design does not match'):
        research.benchmark_registered({**frozen_trial, field: change})


def test_registered_manifest_mismatch_stops_before_policy_execution(frozen_trial, monkeypatch):
    def unexpected(*args):
        pytest.fail('A mismatched manifest must not execute the policies')

    monkeypatch.setattr(research, 'cases', lambda *args: ([], []))
    monkeypatch.setattr(research, '_evaluate', unexpected)
    with pytest.raises(ValueError, match='do not match the registered manifest'):
        research.benchmark_registered({**frozen_trial, 'manifest_sha256': '0' * 64})


def test_registration_cli_disallows_overrides_and_writes_a_private_report(tmp_path, monkeypatch):
    import json
    import sys

    registration = tmp_path / 'registration.json'
    registration.write_text('{"seed": 280491}', encoding='utf-8')
    output = tmp_path / 'report.json'
    argv = ['research', '--registration', str(registration), '--output', str(output)]

    def run(frozen, *, max_seconds):
        assert frozen == {'seed': 280491} and max_seconds == 95
        return {'purpose': 'heldout'}

    monkeypatch.setattr(research, 'benchmark_registered', run)
    monkeypatch.setattr(sys, 'argv', [*argv, '--seed', '22'])
    with pytest.raises(SystemExit, match='2'):
        research.main()
    assert not output.exists()
    monkeypatch.setattr(sys, 'argv', [*argv, '--max-seconds', '95'])
    research.main()
    assert json.loads(output.read_text()) == {'purpose': 'heldout'}
    assert output.stat().st_mode & 0o077 == 0



def test_registration_cli_requires_an_existing_output_directory(tmp_path, monkeypatch):
    import sys

    def unexpected(*args, **kwargs):
        pytest.fail('An unavailable output directory must fail before scoring')

    registration = tmp_path / 'registration.json'
    registration.write_text('{}', encoding='utf-8')
    output = tmp_path / 'absent' / 'report.json'
    monkeypatch.setattr(research, 'benchmark_registered', unexpected)
    monkeypatch.setattr(sys, 'argv', ['research', '--registration', str(registration), '--output', str(output)])
    with pytest.raises(SystemExit, match='2'):
        research.main()
