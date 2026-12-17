"""Live game admission, round compatibility and private failure responses."""
from copy import deepcopy
import json
from pathlib import Path

from cryptography.fernet import Fernet
import pytest

from game.hand_ranking import Rules, load_rules
from agents import live_dealer
from game.inputs import validate_deal, validate_settings, validate_state
from public_web import server


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('POKER_ROUND_KEY', Fernet.generate_key().decode())
    return server.app.test_client()


@pytest.mark.parametrize('raw', ['{"difficulty":"Easy","difficulty":"Hard"}', 'null', '[]', 'false', '0', '""', '{', '{"budget": 4}',
                                 '{"difficulty": []}', '{"difficulty": NaN}'])
def test_invalid_deal_does_not_invoke_policy(client, monkeypatch, raw):
    monkeypatch.setattr(server, 'new_round', lambda *_: pytest.fail('unexpected deal'))
    response = client.post('/api/new', data=raw, content_type='application/json')
    assert response.status_code == 400 and set(response.json) == {'error'}


def test_difficulty_error_never_returns_validator_details(client, monkeypatch):
    def reject(_):
        raise ValueError('private validator details')

    monkeypatch.setattr(server, 'validate_difficulty', reject)
    response = client.post('/api/new', json={'difficulty': 'Unknown'})
    assert response.status_code == 400
    assert response.json == {'error': 'Choose a supported difficulty.'}


def test_failed_policy_load_is_private_and_precedes_search(client, monkeypatch):
    def unavailable(*args):
        raise ValueError('private details')

    monkeypatch.setattr(live_dealer, 'load_policy', unavailable)
    monkeypatch.setattr(live_dealer, 'enumerate_layouts', lambda *_: pytest.fail('unexpected search'))
    response = client.post('/api/new', json={'difficulty': 'Hard'})
    assert response.status_code == 503 and set(response.json) == {'error'}
    assert 'private details' not in response.json['error']


def test_deal_admission_distinguishes_faces_from_physical_cards():
    hands = [list(range(13)), list(range(52, 65))]
    validate_deal(hands, 2)
    for bad in (hands[:1], [hands[0], hands[0]], [hands[0][1:], hands[1] + [13]],
                [[True] + hands[0][1:], hands[1]], [[[]] + hands[0][1:], hands[1]]):
        with pytest.raises(ValueError):
            validate_deal(bad, 2)


def test_authentication_alone_does_not_admit_inconsistent_rounds(client, monkeypatch):
    game = client.post('/api/new', json={}).json
    assert game['difficulty'] == 'Medium'
    rows = [[c['id'] for c in row] for row in game['rows']]
    cipher = server.cipher()
    source = json.loads(cipher.decrypt(game['token'].encode()))
    monkeypatch.setattr(server, 'score_duel', lambda *_: pytest.fail('unexpected scoring'))
    for change in ('overlap', 'layout', 'rule_type', 'consumed', 'hand_size', 'difficulty'):
        state = deepcopy(source)
        if change == 'overlap':
            state['hands'][0][0] = state['hands'][1][0]
        elif change == 'layout':
            state['layouts'][0] = rows
        elif change == 'rule_type':
            state['rules']['equal_rows_legal'] = 1
        elif change == 'consumed':
            state['layouts'][1] = rows
        elif change == 'hand_size':
            state['hands'][1].pop()
        else:
            state['difficulty'] = 'unknown'
        token = cipher.encrypt(json.dumps(state).encode()).decode()
        result = client.post('/api/submit', json={'token': token, 'rows': rows})
        assert result.status_code == 400 and set(result.json) == {'error'}, change


@pytest.mark.parametrize('budget,seed', [(1, 0), (513, 0), (True, 0), (4, -1), (4, 2**53),
                                         (4, False), (float('nan'), 0), (2, float('inf'))])
def test_practice_rejects_bad_settings_before_deal(monkeypatch, budget, seed):
    import app
    import game.deck
    monkeypatch.setattr(game.deck, 'deal', lambda *_: pytest.fail('unexpected deal'))
    with pytest.raises(ValueError):
        app.start_round('Expert', budget, seed)


def test_practice_boundaries_and_invalid_saved_hand():
    import app
    validate_settings('Expert', 512, 2**53 - 1)
    game = app.start_round('Easy', 2, 0)
    validate_state(game, Rules(), 4)
    game['hands'][2] = game['hands'][0]
    with pytest.raises(ValueError):
        validate_state(game, Rules(), 4)


def test_rules_require_complete_typed_conventions(tmp_path):
    path = tmp_path / 'rules.yaml'
    rules = Rules('highest', 'forbid_within_row', False)
    path.write_text(json.dumps(rules.metadata()))
    assert load_rules(path) == rules
    for bad in [Path('config/rules.yaml').read_text() + '\nequal_rows_legal: false', '{}', '[]', 'bad: [', 'equal_rows_legal: true',
                json.dumps(dict(rules.metadata(), equal_rows_legal=0)),
                json.dumps(dict(rules.metadata(), typo=True))]:
        path.write_text(bad)
        with pytest.raises(ValueError):
            load_rules(path)
