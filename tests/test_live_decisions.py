"""Reject invalid dealer output before either live app publishes a round."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, create_autospec

from cryptography.fernet import Fernet
import pytest
from streamlit.testing.v1 import AppTest

from agents import live_dealer
from agents.decision_guard import DecisionRejected
from public_web import server


@pytest.fixture(params=['Easy', 'Medium', 'Hard', 'Expert'])
def broken_dealer(request, monkeypatch):
    difficulty = request.param
    if difficulty == 'Expert':
        # Preserve a legal layout so downstream card validation alone cannot catch this.
        decide = live_dealer.Orchestrator.decide

        def corrupt_score(self, *args, **kwargs):
            decision = decide(self, *args, **kwargs)
            return replace(decision, expected_wins=float('nan'))

        policy = create_autospec(decide, side_effect=corrupt_score)
        monkeypatch.setattr(live_dealer.Orchestrator, 'decide', policy)
    else:
        # Correct row lengths, but the same physical card appears in every slot.
        policy = Mock(return_value=[[0] * size for size in (3, 5, 5)])
        monkeypatch.setattr(live_dealer, 'choose' if difficulty == 'Hard' else 'arrange', policy)
    # A failed recovery must preserve the original no-publication guarantee.
    monkeypatch.setattr(live_dealer, 'balanced_fallback', lambda *_: None)
    return difficulty, policy


def test_public_round_rejects_invalid_dealer_without_token(broken_dealer, monkeypatch):
    difficulty, policy = broken_dealer
    monkeypatch.setenv('POKER_ROUND_KEY', Fernet.generate_key().decode())
    response = server.app.test_client().post('/api/new', json={'difficulty': difficulty})
    policy.assert_called_once()
    assert response.status_code == 503
    assert set(response.get_json()) == {'error'}


def test_streamlit_rejects_invalid_dealer_at_decision_boundary(broken_dealer):
    from app import start_round

    difficulty, policy = broken_dealer
    with pytest.raises(DecisionRejected):
        start_round(difficulty, 2, 10413)
    policy.assert_called_once()


def test_streamlit_rejected_deal_preserves_previous_game(monkeypatch):
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=30).run()
    app.sidebar.button[0].click().run()
    assert not app.exception
    previous = deepcopy(app.session_state['game'])

    monkeypatch.setattr(live_dealer, 'arrange', lambda *args, **kwargs: None)
    monkeypatch.setattr(live_dealer, 'balanced_fallback', lambda *_: None)
    app.sidebar.number_input[1].set_value(previous['seed'] + 1)
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert app.error
    assert app.session_state['game'] == previous


def test_recovered_practice_log_retries_after_storage_returns(monkeypatch, tmp_path):
    import json

    log = tmp_path / 'games.jsonl'
    original_open = Path.open
    offline = True

    def storage(path, *args, **kwargs):
        if path.name == 'games.jsonl':
            if offline:
                raise OSError('private details')
            path = log
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', storage)
    monkeypatch.setattr(live_dealer, 'arrange', lambda *args: None)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=30).run()
    app.sidebar.button[0].click().run()
    next(b for b in app.button if b.label == 'Submit arrangement').click().run()
    assert app.session_state['game']['revealed']
    assert not app.exception
    assert any('log' in warning.value for warning in app.warning)
    offline = False
    app.run()
    app.run()
    assert not app.exception
    record = json.loads(log.read_text())
    assert record['fallback_reason'] == 'shape'
    assert record['score'] == app.session_state['game']['score']
