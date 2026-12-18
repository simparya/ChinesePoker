"""Exercise live deadlines with a controlled monotonic clock, never wall sleeps."""
from concurrent.futures import CancelledError
import json
from threading import Event
from unittest.mock import Mock

from cryptography.fernet import Fernet
import numpy as np
import pytest

from rank_samples import weak_sample

from agents import live_dealer as live, opponent_simulator
from agents.decision_guard import DecisionRejected
from game.hand_ranking import Rules
from game.layout import valid
from public_web import server


@pytest.fixture
def observation():
    return live.DealerObservation(tuple(range(13)), Rules(), 'Easy', 2)


def play(observation, cancel=None):
    return live.play_dealer(observation, np.random.default_rng(84), server.ROOT, cancel=cancel)


@pytest.mark.parametrize('level', ['Easy', 'Medium', 'Hard', 'Expert'])
def test_single_recovery_matches_independent_balanced_policy(monkeypatch, observation, level):
    expected = opponent_simulator.arrange(observation.hand, 'balanced', observation.rules, None)
    obs = live.DealerObservation(observation.hand, observation.rules, level, 2)
    broken = Mock(side_effect=RuntimeError('private details'))
    if level == 'Expert':
        monkeypatch.setattr(live.Orchestrator, 'decide', broken)
    else:
        monkeypatch.setattr(live, 'choose' if level == 'Hard' else 'arrange', broken)
    fallback = Mock(wraps=live.balanced_fallback)
    monkeypatch.setattr(live, 'balanced_fallback', fallback)
    decision = play(obs)
    broken.assert_called_once()
    fallback.assert_called_once_with(obs.hand, obs.rules)
    assert decision.fallback_reason == 'policy_failure'
    assert decision.layout == expected


def test_rejected_card_identity_cannot_reach_either_app(monkeypatch):
    import app

    def wrong_copy(hand, policy, rules, rng):
        rows = [list(row) for row in opponent_simulator.arrange(hand, policy, rules, rng)]
        rows[0][0] = (rows[0][0] + 52) % 104
        return rows

    monkeypatch.setattr(live, 'arrange', wrong_copy)
    key = Fernet.generate_key()
    monkeypatch.setenv('POKER_ROUND_KEY', key.decode())
    client = server.app.test_client()
    response = client.post('/api/new', json={'difficulty': 'Easy'})
    assert response.status_code == 200
    body = response.get_json()
    assert body['fallback'] is True and 'fallback_reason' not in body
    # Older pages display only the difficulty returned by the server.
    assert body['difficulty'] == 'Balanced fallback'
    state = json.loads(Fernet(key).decrypt(body['token'].encode()))
    practice = app.start_round('Easy', 2, 84)
    for game in (state, practice):
        assert game['fallback_reason'] in {'ownership', 'card'}
        assert valid(game['hands'][0], game['layouts'][0], Rules())
    rows = [[card['id'] for card in row] for row in body['rows']]
    assert client.post('/api/submit', json=dict(token=body['token'], rows=rows)).status_code == 200


@pytest.mark.parametrize('fault', [None, RuntimeError('private details')])
def test_fallback_cannot_retry_or_bypass_checks(observation, monkeypatch, fault):
    monkeypatch.setattr(live, 'arrange', Mock(return_value=None))
    fallback = Mock(return_value=[[0] * n for n in (3, 5, 5)], side_effect=fault)
    monkeypatch.setattr(live, 'balanced_fallback', fallback)
    with pytest.raises(DecisionRejected) as error:
        play(observation)
    assert error.value.reason == 'fallback_failed'
    assert 'private' not in str(error.value)
    fallback.assert_called_once()


@pytest.mark.parametrize('late', ['primary', 'both', 'fallback'])
def test_checked_deadlines_discard_late_results(observation, monkeypatch, late):
    now = [0.]
    monkeypatch.setattr(live, 'monotonic', lambda: now[0])
    cutoff = live.PRIMARY_SECONDS
    deadline = cutoff + live.RECOVERY_SECONDS
    good = live.balanced_fallback(observation.hand, observation.rules)

    def slow(*args):
        now[0] = deadline if late == 'both' else cutoff
        return good

    def recover(*args):
        if late == 'fallback':
            now[0] = deadline
        return good

    monkeypatch.setattr(live, 'arrange', slow)
    fallback = Mock(side_effect=recover)
    monkeypatch.setattr(live, 'balanced_fallback', fallback)
    if late == 'primary':
        assert play(observation).fallback_reason == 'primary_timeout'
    else:
        with pytest.raises(DecisionRejected) as error:
            play(observation)
        assert error.value.reason == 'deadline'
    assert fallback.call_count == int(late != 'both')


def test_expert_cancellation_stops_between_opponents(monkeypatch, observation):
    cancel = Event()
    obs = live.DealerObservation(observation.hand, observation.rules, 'Expert', 512)
    actual = opponent_simulator.arrange

    def stop(*args):
        cancel.set()
        return actual(*args)

    arrange = Mock(side_effect=stop)
    monkeypatch.setattr(opponent_simulator, 'arrange', arrange)
    monkeypatch.setattr(live, 'balanced_fallback', lambda *_: pytest.fail('unexpected fallback'))
    with pytest.raises(DecisionRejected) as error:
        play(obs, cancel)
    assert error.value.reason == 'cancelled'
    arrange.assert_called_once()


@pytest.mark.parametrize('reason', ['utility', 'workload', 'diagnostics', 'cancelled'])
def test_integrity_and_cancellation_fail_closed(monkeypatch, observation, reason):
    fault = CancelledError() if reason == 'cancelled' else DecisionRejected(reason)
    monkeypatch.setattr(live, 'arrange', Mock(side_effect=fault))
    monkeypatch.setattr(live, 'balanced_fallback', lambda *_: pytest.fail('unexpected fallback'))
    with pytest.raises(DecisionRejected) as error:
        play(observation)
    assert error.value.reason == reason


@pytest.mark.parametrize('invalid', ['mixture', 'count', 'ranks', 'recursive'])
def test_invalid_expert_inputs_cannot_trigger_fallback(observation, monkeypatch, invalid):
    obs = live.DealerObservation(observation.hand, observation.rules, 'Expert', 2)
    if invalid in ('mixture', 'recursive'):
        monkeypatch.setattr(live, 'DEFAULT_MIXTURE', {} if invalid == 'mixture' else {'mc': 1})
    else:
        sample = weak_sample(1) if invalid == 'count' else np.full((2, 3, 3), -1)
        monkeypatch.setattr(live, 'scenarios', Mock(return_value=sample))
    fallback = Mock(wraps=live.balanced_fallback)
    monkeypatch.setattr(live, 'balanced_fallback', fallback)
    with pytest.raises(DecisionRejected) as error:
        play(obs)
    assert error.value.reason == 'workload'
    fallback.assert_not_called()


@pytest.mark.parametrize('stage', ['policy', 'fallback'])
def test_unexpected_errors_stay_private(observation, monkeypatch, stage):
    target = 'arrange'
    if stage == 'fallback':
        monkeypatch.setattr(live, 'arrange', Mock(return_value=None))
        target = 'balanced_fallback'
    monkeypatch.setattr(live, target, Mock(side_effect=Exception('private details')))
    with pytest.raises(DecisionRejected) as error:
        play(observation)
    assert 'private' not in str(error.value)


def test_fouled_expert_proposal_during_estimation_is_recoverable(observation, monkeypatch):
    from agents import monte_carlo_optimizer as optimizer

    obs = live.DealerObservation(observation.hand, observation.rules, 'Expert', 2)
    decision = optimizer.Decision

    def foul(layout, *args):
        return decision([[0] * n for n in (3, 5, 5)], *args)

    monkeypatch.setattr(optimizer, 'Decision', foul)
    result = play(obs)
    assert result.fallback_reason == 'legality'
    assert valid(obs.hand, result.layout, obs.rules)


def test_missing_expert_score_during_estimation_stops_play(observation, monkeypatch):
    from dataclasses import replace
    from agents import monte_carlo_optimizer as optimizer

    obs = live.DealerObservation(observation.hand, observation.rules, 'Expert', 2)
    decision = optimizer.Decision
    monkeypatch.setattr(optimizer, 'Decision', lambda *args: replace(decision(*args), expected_wins=None))
    with pytest.raises(DecisionRejected) as error:
        play(obs)
    assert error.value.reason == 'utility'


@pytest.mark.parametrize('source,output', [
    ('table_scores', None),
    ('table_scores', np.array([9])),
    ('utilities', (np.array([None]), None)),
    ('utilities', None),
])
def test_unusable_scores_stop_before_optimizer_arithmetic(observation, monkeypatch, source, output):
    from agents import monte_carlo_optimizer as optimizer

    obs = live.DealerObservation(observation.hand, observation.rules, 'Expert', 2)
    monkeypatch.setattr(optimizer, source, Mock(return_value=output))
    monkeypatch.setattr(live, 'balanced_fallback', lambda *_: pytest.fail('unexpected fallback'))
    with pytest.raises(DecisionRejected) as error:
        play(obs)
    assert error.value.reason == 'utility'


@pytest.mark.parametrize('stage', ['terminal', 'unexpected', 'fallback'])
def test_cancellation_wins_when_an_attempt_fails(monkeypatch, observation, stage):
    cancel = Event()

    def fail(*args):
        cancel.set()
        if stage == 'terminal':
            raise DecisionRejected('utility')
        raise Exception('private details')

    if stage == 'fallback':
        monkeypatch.setattr(live, 'arrange', Mock(return_value=None))
        monkeypatch.setattr(live, 'balanced_fallback', fail)
    else:
        monkeypatch.setattr(live, 'arrange', fail)
        monkeypatch.setattr(live, 'balanced_fallback', lambda *_: pytest.fail('unexpected recovery'))
    with pytest.raises(DecisionRejected) as error:
        play(observation, cancel)
    assert error.value.reason == 'cancelled'


def test_terminal_score_error_after_primary_cutoff_never_recovers(monkeypatch, observation):
    now = [0.]
    monkeypatch.setattr(live, 'monotonic', lambda: now[0])

    def fail(*args):
        now[0] = live.PRIMARY_SECONDS
        raise DecisionRejected('utility')

    monkeypatch.setattr(live, 'arrange', fail)
    monkeypatch.setattr(live, 'balanced_fallback', lambda *_: pytest.fail('unexpected recovery'))
    with pytest.raises(DecisionRejected) as error:
        play(observation)
    assert error.value.reason == 'utility'
