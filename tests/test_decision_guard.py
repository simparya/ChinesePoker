"""Hand-labeled legality cases and mutations of real optimizer output."""
from dataclasses import replace

import numpy as np
import pytest

from agents import orchestrator
from agents.decision_guard import DecisionRejected, HARD, MONITOR, SOFT, verified_layout
from game.cards import parse
from game.hand_ranking import Rules


def cards(text):
    return tuple(map(parse, text.split()))


FRONT = cards('2c-A 3d-A 5s-A')
PAIR = cards('6c-A 6c-B 7h-A 8d-A 9s-A')
BACK = cards('Ac-A Ad-A Ah-A Ks-A Kd-A')
ROWS = FRONT, PAIR, BACK
HAND = FRONT + PAIR + BACK


def test_guard_preserves_copies_and_detaches_rows():
    proposal = [list(row) for row in ROWS]
    checked = verified_layout(HAND[::-1], Rules(), proposal)
    proposal[1].clear()
    assert checked == ROWS


@pytest.mark.parametrize('proposal,reason', [
    (None, 'shape'), ((FRONT, PAIR), 'shape'), ((PAIR, FRONT, BACK), 'shape'),
    (((False, *FRONT[1:]), PAIR, BACK), 'card'),
    (((104, *FRONT[1:]), PAIR, BACK), 'card'),
    (((FRONT[1], *FRONT[1:]), PAIR, BACK), 'card'),
    (((PAIR[0], *FRONT[1:]), PAIR, BACK), 'ownership'),
    (((parse('2c-B'), *FRONT[1:]), PAIR, BACK), 'ownership'),
    ((FRONT, BACK, PAIR), 'legality'),
    ((BACK[:3], PAIR, BACK[3:] + FRONT), 'legality'),
])
def test_illegal_layout_is_rejected(proposal, reason):
    with pytest.raises(DecisionRejected) as error:
        verified_layout(HAND, Rules(), proposal)
    assert error.value.reason == reason


@pytest.mark.parametrize('rows,allowed,denied', [
    (ROWS, Rules(), Rules(duplicate_faces='forbid_within_row')),
    ((FRONT, PAIR, cards('6d-A 6d-B 7c-A 8s-A 9c-A')), Rules(), Rules(equal_rows_legal=False)),
    ((FRONT, cards('Tc-A Jc-A Qc-A Kc-A Ac-A'), cards('9d-A 9s-A 9c-A 9h-A 9d-B')),
     Rules(five_of_a_kind='highest'), Rules()),
])
def test_guard_obeys_active_rules(rows, allowed, denied):
    hand = sum(rows, ())
    assert verified_layout(hand, allowed, rows) == rows
    with pytest.raises(DecisionRejected) as error:
        verified_layout(hand, denied, rows)
    assert error.value.reason == 'legality'


SAMPLE = np.zeros((2, 3, 3), dtype=np.int64)


@pytest.fixture(scope='module')
def decision():
    return orchestrator.Orchestrator(Rules()).decide(HAND, sampled=SAMPLE)


@pytest.mark.parametrize('changes,reason', [
    ({'partition_id': True}, 'partition'), ({'partition_id': 1}, 'partition'),
    ({'candidate_count': 6}, 'candidates'), ({'scenarios': 3}, 'workload'),
    ({'expected_wins': float('nan')}, 'utility'), ({'per_row': [1, 1, 0]}, 'utility'),
    ({'per_row': [True, 1, 1]}, 'utility'), ({'standard_error': None}, 'diagnostics'),
    ({'ci95': (0, 8)}, 'diagnostics'), ({'seconds': float('inf')}, 'diagnostics'),
    ({'runners': []}, 'alternatives'),
])
def test_orchestrator_rejects_corrupted_decisions(monkeypatch, decision, changes, reason):
    monkeypatch.setattr(orchestrator, 'optimize', lambda *a, **kw: replace(decision, **changes))
    with pytest.raises(DecisionRejected) as error:
        orchestrator.Orchestrator(Rules()).decide(HAND, sampled=SAMPLE)
    assert error.value.reason == reason


def test_advisory_quality_and_timing_do_not_veto_a_valid_layout(monkeypatch, decision):
    assert HARD.isdisjoint(SOFT | MONITOR)
    result = replace(decision, seconds=999, runners=[dict(r) for r in decision.runners],
                     per_row=decision.per_row.copy())
    monkeypatch.setattr(orchestrator, 'optimize', lambda *a, **kw: result)
    checked = orchestrator.Orchestrator(Rules()).decide(HAND, sampled=SAMPLE)
    result.runners[0].clear()
    result.per_row.clear()
    assert checked == replace(decision, seconds=999)


def test_single_table_and_adaptive_shortlist():
    agent = orchestrator.Orchestrator(Rules())
    assert agent.decide(HAND, sampled=SAMPLE[:1]).standard_error is None
    decision = agent.decide(HAND, budget=1, max_budget=3, prune=True, shortlist_size=8)
    assert decision.scenarios in (2, 3)
    assert 1 <= decision.candidate_count <= 8


@pytest.mark.parametrize('fault,reason', [
    ('count', 'candidates'), ('error', 'diagnostics'), ('interval', 'diagnostics'),
    ('row', 'utility'), ('runner', 'alternatives'),
])
def test_apps_recheck_expert_summary(monkeypatch, decision, fault, reason):
    from agents.live_dealer import DealerObservation, dealer_layout

    changes = {
        'count': dict(candidate_count=6),
        'error': dict(standard_error=9),
        'interval': dict(ci95=(0, 9)),
        'row': dict(expected_wins=8.97, per_row=[.99, 1, 1], ci95=(8, 9),
                    runners=[dict(r, expected_wins=8.5) for r in decision.runners]),
        'runner': dict(runners=[dict(r, expected_wins=8.99) for r in decision.runners]),
    }
    broken = replace(decision, **changes[fault])
    monkeypatch.setattr(orchestrator.Orchestrator, 'decide', lambda *a, **kw: broken)
    with pytest.raises(DecisionRejected) as error:
        dealer_layout(DealerObservation(HAND, Rules(), 'Expert', 2), np.random.default_rng(4), None)
    assert error.value.reason == reason


def test_pruning_keeps_at_least_eight_when_available(monkeypatch, decision):
    broken = replace(decision, candidate_count=1, runners=[])
    monkeypatch.setattr(orchestrator, 'optimize', lambda *a, **kw: broken)
    with pytest.raises(DecisionRejected) as error:
        orchestrator.Orchestrator(Rules()).decide(HAND, sampled=SAMPLE, prune=True, shortlist_size=8)
    assert error.value.reason == 'candidates'


def test_standard_error_must_match_table_scores(monkeypatch, decision):
    # With two integer table scores averaging two, SE can only be 0, 1 or 2.
    broken = replace(decision, expected_wins=2, per_row=[1 / 3, 1 / 3, 0],
                     standard_error=2 ** .5, ci95=(0, 9), table_wins=(1, 3),
                     runners=[dict(r, expected_wins=2) for r in decision.runners])
    monkeypatch.setattr(orchestrator, 'optimize', lambda *a, **kw: broken)
    with pytest.raises(DecisionRejected) as error:
        orchestrator.Orchestrator(Rules()).decide(HAND, sampled=SAMPLE)
    assert error.value.reason == 'diagnostics'


def test_row_totals_must_be_possible_across_tables(monkeypatch, decision):
    # A sweep and a shutout force every row to win exactly half its comparisons.
    from game.hand_ranking import BASE
    sample = SAMPLE.copy()
    sample[0] = [4 * BASE - 1, 9 * BASE - 1, 9 * BASE - 1]
    result = replace(decision, table_wins=(0, 9), per_row=[.5] * 3, expected_wins=4.5,
                     standard_error=4.5, ci95=(0, 9),
                     runners=[dict(r, expected_wins=4.5) for r in decision.runners])
    monkeypatch.setattr(orchestrator, 'optimize', lambda *a, **kw: result)
    agent = orchestrator.Orchestrator(Rules())
    assert agent.decide(HAND, sampled=sample) == result
    result.per_row = [1, .5, 0]
    with pytest.raises(DecisionRejected) as error:
        agent.decide(HAND, sampled=sample)
    assert error.value.reason == 'utility'
