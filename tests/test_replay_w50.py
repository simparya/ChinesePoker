import json
import sys
from unittest.mock import Mock

import pytest

from evaluation import replay_w50 as replay


def test_fingerprint_tracks_design_and_discrete_outcomes_only():
    report = replay.compare_stratified_sampling(seed=82001, deals=2, budget=2, stress=True)
    original = replay.fingerprint(report)
    row = report['comparisons'][0]
    report['elapsed_seconds'] += 1
    report['stress']['optimizer_latency_seconds'] = {}
    report['summary'] = {}
    row['iid']['optimizer_seconds'] += 1
    row['stratified']['sampled_expected_rows_won'] += 0.001
    assert replay.fingerprint(report) == original
    for obj, key in [(report, 'rules'), (report['stress'], 'deal_draws'), (row, 'policy_counts'),
                     (row['iid'], 'partition_id'), (row['stratified'], 'realized_wins_by_row')]:
        saved = obj[key]
        obj[key] = None
        assert replay.fingerprint(report) != original
        obj[key] = saved


@pytest.mark.parametrize('failed', [None, 0, 1])
def test_replay_checks_both_fixed_cohorts_and_fails_on_either_mismatch(monkeypatch, capsys, failed):
    monkeypatch.setattr(sys, 'argv', ['replay_w50'])
    run = Mock(return_value={'summary': {'realized_stratified_minus_iid': {'overall': {'mean': 0}}}})
    monkeypatch.setattr(replay, 'compare_stratified_sampling', run)
    digests = [cohort[-1] for cohort in replay.COHORTS]
    if failed is not None:
        digests[failed] = 'different'
    monkeypatch.setattr(replay, 'fingerprint', Mock(side_effect=digests))
    if failed is None:
        replay.main()
    else:
        with pytest.raises(SystemExit) as exc:
            replay.main()
        assert exc.value.code == 1
    assert [call.kwargs for call in run.call_args_list] == [
        dict(seed=82001, deals=12, budget=8, stress=True, duplicate_heavy=False),
        dict(seed=9182, deals=24, budget=8, stress=True, duplicate_heavy=True),
    ]
    results = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [item['matches_reference'] for item in results] == [failed != 0, failed != 1]


def test_replay_rejects_seed_override_before_sampling(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['replay_w50', '--seed', '123'])
    run = Mock()
    monkeypatch.setattr(replay, 'compare_stratified_sampling', run)
    with pytest.raises(SystemExit) as exc:
        replay.main()
    assert exc.value.code == 2
    run.assert_not_called()
