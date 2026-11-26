"""Validation authenticates the round, reports fouls, and never scores/reveals it."""
import json
import time
import pytest
from cryptography.fernet import Fernet
from game.cards import parse
from game.hand_ranking import load_rules
from public_web import server


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('POKER_ROUND_KEY', Fernet.generate_key().decode())
    server.app.config['TESTING'] = True
    return server.app.test_client()


def proposal():
    return [[parse(face) for face in row.split()] for row in
            ('2c-A 3d-A 4h-A', '5c-A 5d-A 2h-A 3s-A 6c-A', '7c-A 7d-A 8h-A 9s-A Tc-A')]


def token_for(rows, expired=False):
    # The dealer layout is deliberately absent: checking must not inspect it.
    state = {'hands': [[], [card for row in rows for card in row]], 'layouts': [None, None],
             'rules': load_rules(server.ROOT/'config/rules.yaml').metadata()}
    cipher = server.cipher()
    payload = json.dumps(state).encode()
    return (cipher.encrypt_at_time(payload, int(time.time())-7201) if expired else cipher.encrypt(payload)).decode()


def test_check_is_private_repeatable_and_does_not_score(client, monkeypatch):
    def forbidden_score(*args):
        raise AssertionError('Checking must never score or reveal dealer cards')
    monkeypatch.setattr(server, 'score_duel', forbidden_score)
    rows = proposal(); token = token_for(rows)
    for _ in range(2):
        response = client.post('/api/validate', json={'token': token, 'rows': rows})
        assert response.status_code == 200
        assert response.get_json() == {'valid': True, 'issues': []}
        assert response.headers['Cache-Control'] == 'no-store'


def test_check_and_submit_report_the_same_specific_foul_without_revealing(client):
    rows = proposal(); token = token_for(rows)
    rows[1], rows[2] = rows[2], rows[1]
    checked = client.post('/api/validate', json={'token': token, 'rows': rows})
    assert checked.status_code == 200
    data = checked.get_json()
    assert set(data) == {'valid', 'issues', 'order_rows'} and data['valid'] is False
    assert data['order_rows'] == [1, 2]
    assert 'Back (pair) is weaker than Middle (pair)' in data['issues'][0]
    submitted = client.post('/api/submit', json={'token': token, 'rows': rows})
    assert submitted.status_code == 400
    assert submitted.get_json()['issues'] == data['issues']
    assert submitted.get_json()['order_rows'] == [1, 2]
    assert set(submitted.get_json()) == {'error', 'issues', 'order_rows'}


@pytest.mark.parametrize('payload', [{}, [], None, {'token': 'invalid', 'rows': []}])
def test_invalid_rounds_get_actionable_safe_errors(client, payload):
    response = client.post('/api/validate', json=payload)
    assert response.status_code == 400
    assert set(response.get_json()) == {'error'}
    assert 'Deal a new round' in response.get_json()['error']


def test_expired_or_changed_rule_rounds_are_rejected(client, monkeypatch):
    rows = proposal()
    assert client.post('/api/validate', json={'token': token_for(rows, expired=True), 'rows': rows}).status_code == 400
    token = token_for(rows)
    rules = load_rules(server.ROOT/'config/rules.yaml')
    from dataclasses import replace
    monkeypatch.setattr(server, 'load_rules', lambda *args: replace(rules, equal_rows_legal=not rules.equal_rows_legal))
    assert client.post('/api/validate', json={'token': token, 'rows': rows}).status_code == 400


def test_bad_rows_report_issues_and_can_be_corrected_with_same_round(client):
    rows = proposal(); token = token_for(rows)
    response = client.post('/api/validate', json={'token': token, 'rows': []})
    assert response.status_code == 200 and response.get_json()['valid'] is False
    assert 'order_rows' not in response.get_json()
    assert client.post('/api/validate', json={'token': token, 'rows': rows}).get_json()['valid'] is True


def test_only_accepted_reveal_explains_all_rows_in_order(client):
    dealer = [[parse(face) for face in row.split()] for row in (
        '2c-A 2d-A Ah-A',
        '7c-A 7d-A Kc-A 9d-A 3s-A',
        '4c-A 5d-A 6h-A 7s-A 8c-A',
    )]
    player = [[parse(face) for face in row.split()] for row in (
        '2c-B 2d-B Ah-B',
        '7c-B 7d-B Qc-B 9d-B 3s-B',
        '3h-B 5h-B 8h-B Th-B Kh-B',
    )]
    state = {
        'hands': [sum(layout, []) for layout in (dealer, player)],
        'layouts': [dealer, None],
        'rules': load_rules(server.ROOT / 'config/rules.yaml').metadata(),
    }
    token = server.cipher().encrypt(json.dumps(state).encode()).decode()

    checked = client.post('/api/validate', json={'token': token, 'rows': player})
    assert checked.status_code == 200
    assert checked.get_json() == {'valid': True, 'issues': []}

    fouled = [player[0], player[2], player[1]]
    rejected = client.post('/api/submit', json={'token': token, 'rows': fouled})
    assert rejected.status_code == 400
    assert set(rejected.get_json()) == {'error', 'issues', 'order_rows'}

    revealed = client.post('/api/submit', json={'token': token, 'rows': player})
    assert revealed.status_code == 200
    result = revealed.get_json()
    assert result['row_explanations'] == [
        'Both hands have equal strength. The dealer wins ties.',
        'The dealer wins on kicker (king vs. queen).',
        "Your hand (flush) beats the dealer's hand (straight).",
    ]
    assert result['score']['comparisons'] == [[True, True, False]]
    assert result['score']['ties'] == [[True, False, False]]
    assert result['score']['dealer_wins'] == 2
    assert result['score']['player_wins'] == 1


@pytest.mark.parametrize('dealer,player,expected', [
    ('Ac-A 2d-A 3h-A 4s-A 5c-A', '2c-B 3d-B 4h-B 5s-B 6c-B',
     'You win on straight high card (6 vs. 5).'),
    ('Ac-A Qh-A 4s-A', 'Ac-B Kd-A 3h-A',
     'You win on second-highest card (king vs. queen).'),
    ('Ac-A Ad-A As-A Kc-A Kd-A', 'Ac-B Ad-B As-B Qc-A Qd-A',
     'The dealer wins on pair rank (king vs. queen).'),
])
def test_same_category_uses_the_first_deciding_rank(dealer, player, expected):
    from game.hand_ranking import rank

    dealer_rank = rank([parse(face) for face in dealer.split()])
    player_rank = rank([parse(face) for face in player.split()])
    assert server.explain_row_result(dealer_rank, player_rank) == expected
