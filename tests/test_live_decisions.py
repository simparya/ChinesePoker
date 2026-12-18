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


@pytest.mark.parametrize('failure', ['open', 'partial', 'close'])
def test_recovered_practice_log_retries_after_storage_returns(monkeypatch, tmp_path, failure):
    import json
    import shutil
    import app as practice

    shutil.copytree(practice.ROOT / 'config', tmp_path / 'config')
    monkeypatch.setattr(practice, 'ROOT', tmp_path)
    log = tmp_path / 'outputs/human_games/games.jsonl'
    log.parent.mkdir(parents=True)
    log.write_text('{"previous": true}\n')
    original_open = Path.open
    offline = True

    def storage(path, mode='r', *args, **kwargs):
        if not offline or path.name != 'games.jsonl' or mode != 'xb':
            return original_open(path, mode, *args, **kwargs)
        if failure == 'open':
            raise OSError('private details')
        stream = original_open(path, mode, *args, **kwargs)
        write, close = stream.write, stream.close

        def partial(data):
            write(data[:8])
            raise OSError('partial write')

        def failed_close():
            close()
            raise OSError('failed close')

        if failure == 'partial':
            stream.write = partial
        else:
            stream.close = failed_close
        return stream

    monkeypatch.setattr(Path, 'open', storage)
    monkeypatch.setattr(live_dealer, 'arrange', lambda *args: None)
    app = AppTest.from_string('import app; app.main()', default_timeout=30).run()
    app.sidebar.button[0].click().run()
    next(b for b in app.button if b.label == 'Submit arrangement').click().run()
    assert app.session_state['game']['revealed']
    assert not app.exception
    assert any('log' in warning.value for warning in app.warning)
    assert log.read_text() == '{"previous": true}\n'
    offline = False
    app.run()
    app.run()
    assert not app.exception
    previous, record = map(json.loads, log.read_text().splitlines())
    assert previous == {'previous': True}
    assert record['fallback_reason'] == 'shape'
    assert record['score'] == app.session_state['game']['score']


@pytest.mark.parametrize('end', [b'', b'\n', b'\r\n'])
def test_practice_log_separates_existing_record_from_next_batch(tmp_path, end):
    from app import flush_practice_logs

    log = tmp_path / 'games.jsonl'
    log.write_bytes(b'{"previous":true}' + end)
    pending = [b'{"new":1}\n', b'{"new":2}\n']
    flush_practice_logs(log, pending)
    assert log.read_bytes() == b'{"previous":true}' + (end or b'\n') + b'{"new":1}\n{"new":2}\n'
    assert not pending


def test_empty_practice_log_gets_no_leading_separator(tmp_path):
    from app import flush_practice_logs

    log = tmp_path / 'games.jsonl'
    log.touch()
    flush_practice_logs(log, [b'{"first":true}\n'])
    assert log.read_bytes() == b'{"first":true}\n'
