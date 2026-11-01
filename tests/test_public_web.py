import json
import pytest
from cryptography.fernet import Fernet
from public_web.server import app

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('POKER_ROUND_KEY', Fernet.generate_key().decode())
    app.config['TESTING'] = True
    return app.test_client()

@pytest.mark.parametrize('difficulty', ['Easy', 'Medium', 'Hard', 'Expert'])
def test_public_round(client, difficulty):
    response = client.post('/api/new', json={'difficulty': difficulty})
    assert response.status_code == 200
    game = response.get_json()
    assert set(game) == {'token', 'rows', 'difficulty'}
    rows = [[c['id'] for c in row] for row in game['rows']]
    assert list(map(len, rows)) == [3, 5, 5]
    result = client.post('/api/submit', json={'token': game['token'], 'rows': rows})
    assert result.status_code == 200
    result = result.get_json()
    assert len(result['players']) == 4
    assert 0 <= result['score']['dealer_wins'] <= 9
    assert len(set(c['id'] for p in result['players'] for row in p['rows'] for c in row)) == 52
    assert client.post('/api/submit', json={'token': 'x' + game['token'][1:], 'rows': rows}).status_code == 400
    rows[0][0] = rows[0][1]
    assert client.post('/api/submit', json={'token': game['token'], 'rows': rows}).status_code == 400

def test_bad_inputs(client):
    assert client.get('/').status_code == 200
    assert client.get('/health').get_json() == {'ok': True}
    assert client.post('/api/new', json={'difficulty': 'Unknown'}).status_code == 400
    assert client.post('/api/submit', json={}).status_code == 400
