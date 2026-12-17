"""Check what reaches live dealer policies and what can leave the referee."""
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields, replace

from cryptography.fernet import Fernet
import numpy as np
import pytest

import app
from agents import live_dealer, orchestrator
from agents.live_dealer import DealerObservation
from game.deck import deal
from game.hand_ranking import Rules, load_rules
from public_web import server


def test_observation_copies_only_permitted_fields():
    hand = list(range(13))
    observation = DealerObservation(hand, Rules(), 'Easy', 4)
    hand.clear()
    assert observation.hand == tuple(range(13))
    assert {f.name for f in fields(observation)} == {'hand', 'rules', 'budget', 'difficulty'}
    with pytest.raises(FrozenInstanceError):
        observation.budget = 5


@pytest.mark.parametrize('level', ['Easy', 'Medium', 'Hard', 'Expert'])
def test_practice_decision_ignores_hidden_cards_and_shuffle_state(monkeypatch, level):
    import game.deck

    first = deal(np.random.default_rng(45))
    second = deal(np.random.default_rng(81), first[0])
    assert first[1:] != second[1:]
    deals = iter([first, second])
    monkeypatch.setattr(game.deck, 'deal', lambda rng: next(deals))
    seen = []

    def inspect(observation, rng, root):
        seen.append((observation, deepcopy(rng.bit_generator.state)))
        return actual(observation, rng, root)

    actual = live_dealer.dealer_layout
    monkeypatch.setattr(live_dealer, 'dealer_layout', inspect)
    a = app.start_round(level, 2, 45)
    b = app.start_round(level, 2, 81)
    assert seen[0] == seen[1]
    assert a['layouts'][0] == b['layouts'][0]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('POKER_ROUND_KEY', Fernet.generate_key().decode())
    return server.app.test_client()


def test_public_policy_cannot_advance_deal_stream(client, monkeypatch):
    actual = server.dealer_layout
    seeds = iter([84, 118, 84, 118])
    monkeypatch.setattr(server.secrets, 'randbits', lambda bits: next(seeds))
    first = client.post('/api/new', json={'difficulty': 'Easy'}).get_json()

    def consume(observation, rng, root):
        assert rng.bit_generator.state == np.random.default_rng(118).bit_generator.state
        result = actual(observation, rng, root)
        rng.random(777)
        return result

    monkeypatch.setattr(server, 'dealer_layout', consume)
    second = client.post('/api/new', json={'difficulty': 'Easy'}).get_json()
    assert first['rows'] == second['rows']


def test_duel_with_incorrect_score_never_reveals_cards(client, monkeypatch):
    game = client.post('/api/new', json={}).get_json()
    payload = dict(token=game['token'], rows=[[c['id'] for c in row] for row in game['rows']])
    actual = server.score_duel

    def corrupt(*args):
        score = actual(*args)
        score['ties'][0][0] = not score['ties'][0][0]
        return score

    monkeypatch.setattr(server, 'score_duel', corrupt)
    rejected = client.post('/api/submit', json=payload)
    assert rejected.status_code == 400
    assert set(rejected.get_json()) == {'error'}
    monkeypatch.setattr(server, 'score_duel', actual)
    assert client.post('/api/submit', json=payload).status_code == 200


def test_failed_practice_reveal_preserves_unsubmitted_round(monkeypatch):
    game = app.start_round('Medium', 2, 84)
    original = deepcopy(game)
    actual = app.score_table

    def corrupt(*args):
        score = actual(*args)
        score['dealer_wins'] += 1
        return score

    monkeypatch.setattr(app, 'score_table', corrupt)
    with pytest.raises(ValueError):
        app.submit_round(game, game['initial'], load_rules())
    assert game == original
    monkeypatch.setattr(app, 'score_table', actual)
    app.submit_round(game, game['initial'], load_rules())
    assert game['revealed']
    with pytest.raises(ValueError):
        app.submit_round(game, game['initial'], load_rules())


def test_live_estimate_checked_against_separate_sample(monkeypatch):
    # The optimizer's private copy gives a sweep. The retained sample gives a shutout.
    from game.hand_ranking import BASE
    sample = np.tile([4 * BASE - 1, 9 * BASE - 1, 9 * BASE - 1], (2, 3, 1))
    monkeypatch.setattr(live_dealer, 'scenarios', lambda *a: sample)
    actual = orchestrator.Orchestrator.decide

    def substitute(self, hand, **options):
        options['sampled'].fill(0)
        return actual(self, hand, **options)

    monkeypatch.setattr(orchestrator.Orchestrator, 'decide', substitute)
    with pytest.raises(live_dealer.DecisionRejected):
        app.start_round('Expert', 2, 123)
    assert sample.min() > 0


@pytest.mark.parametrize('source', ['fixed', 'adaptive'])
def test_reject_incorrect_runner_estimate(monkeypatch, source):
    actual = orchestrator.optimize

    def corrupt(*args, **kwargs):
        decision = actual(*args, **kwargs)
        runners = [dict(r) for r in decision.runners]
        runners[-1]['expected_wins'] = 0
        return replace(decision, runners=runners)

    monkeypatch.setattr(orchestrator, 'optimize', corrupt)
    options = (dict(sampled=np.zeros((2, 3, 3), dtype=int)) if source == 'fixed'
               else dict(budget=1, max_budget=3))
    with pytest.raises(ValueError, match='alternative reward'):
        orchestrator.Orchestrator(Rules()).decide(range(13), **options)
