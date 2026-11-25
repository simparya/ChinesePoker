"""Stateless public interface for the current two-deck competition engine."""
import json
import os
from pathlib import Path
import secrets
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, jsonify, request, send_file
from game.cards import label, validate_cards
from game.hand_ranking import load_rules, rank, category
from game.layout import valid, enumerate_layouts, layout_feedback
from agents.opponent_simulator import arrange
from agents.rule_distiller import choose

ROOT = Path(__file__).resolve().parent.parent
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16384

def cipher():
    return Fernet(os.environ['POKER_ROUND_KEY'].encode())

def cards(rows):
    return [[{'id': c, 'label': label(c)} for c in row] for row in rows]

@app.after_request
def headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return response

@app.get('/')
def home():
    return send_file(ROOT / 'public_web/index.html')

@app.get('/health')
def health():
    return jsonify(ok=True)

@app.post('/api/new')
def new():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify(error='Expected a JSON object.'), 400
    difficulty = data.get('difficulty', 'Medium')
    if difficulty not in ('Easy', 'Medium', 'Hard', 'Expert'):
        return jsonify(error='Choose a supported difficulty.'), 400
    rules = load_rules(ROOT / 'config/rules.yaml')
    rng = np.random.default_rng(secrets.randbits(64))
    dealt = rng.permutation(104)[:26].tolist()
    hands = [dealt[:13], dealt[13:]]
    if difficulty == 'Expert':
        from agents.orchestrator import Orchestrator
        dealer = Orchestrator(rules).decide(hands[0], rng=rng, budget=4).layout
    elif difficulty == 'Hard':
        payload = json.loads((ROOT / 'outputs/models/balanced.json').read_text())
        if payload['training']['rules'] != rules.metadata():
            raise ValueError('Saved model rules do not match.')
        dealer = choose(enumerate_layouts(hands[0], rules), payload['model'])
    else:
        dealer = arrange(hands[0], 'random' if difficulty == 'Easy' else 'balanced', rules, rng)
    layouts = [dealer, None]
    initial = arrange(hands[1], 'random', rules, rng)
    state = {'hands': hands, 'layouts': layouts, 'rules': rules.metadata(), 'difficulty': difficulty}
    token = cipher().encrypt(json.dumps(state).encode()).decode()
    return jsonify(token=token, rows=cards(initial), difficulty=difficulty, rules=rules.metadata())

def round_state(data):
    """Authenticate a round before checking the player's arrangement."""
    if not isinstance(data, dict):
        raise ValueError('Expected round data')
    state = json.loads(cipher().decrypt(data['token'].encode(), ttl=7200))
    rules = load_rules(ROOT / 'config/rules.yaml')
    if len(state['hands']) != 2 or len(state['layouts']) != 2 or state['rules'] != rules.metadata():
        raise ValueError('Round is no longer compatible')
    return state, rules


@app.post('/api/validate')
def validate_arrangement():
    try:
        data = request.get_json(silent=True)
        state, rules = round_state(data)
        issues, order_rows = layout_feedback(state['hands'][1], data.get('rows'), rules)
        result = {'valid': not issues, 'issues': issues}
        if order_rows:
            result['order_rows'] = order_rows
        return jsonify(result)
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError):
        return jsonify(error='This round expired or is no longer valid. Deal a new round.'), 400


@app.post('/api/submit')
def submit():
    try:
        data = request.get_json(silent=True)
        state, rules = round_state(data)
        rows = data.get('rows')
        issues, order_rows = layout_feedback(state['hands'][1], rows, rules)
        if issues:
            result = {'error': ' '.join(issues), 'issues': issues}
            if order_rows:
                result['order_rows'] = order_rows
            return jsonify(result), 400
        state['layouts'][1] = rows
        result = score_duel(state['hands'], state['layouts'], rules)
        return jsonify(score=result, players=[{'name': name, 'rows': cards(layout), 'categories': [category(rank(row, rules)) for row in layout]} for name, layout in zip(('AI dealer', 'You'), state['layouts'])])
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError):
        return jsonify(error='This round expired or is no longer valid. Deal a new round.'), 400


def score_duel(hands, layouts, rules):
    """Three matching rows; ties belong to the dealer."""
    if len(hands) != 2 or len(layouts) != 2:
        raise ValueError('Dealer and one player required')
    validate_cards([c for hand in hands for c in hand], 26)
    if not all(valid(hand, layout, rules) for hand, layout in zip(hands, layouts)):
        raise ValueError('Illegal layout')
    strengths = [[rank(row, rules) for row in layout] for layout in layouts]
    wins = [a >= b for a, b in zip(*strengths)]
    ties = [a == b for a, b in zip(*strengths)]
    return {'dealer_wins': sum(wins), 'player_wins': 3 - sum(wins),
            'comparisons': [wins], 'ties': [ties], 'strengths': strengths}
