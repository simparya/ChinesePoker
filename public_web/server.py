"""Stateless public interface for the current two-deck competition engine."""
import json
import os
from pathlib import Path
import secrets
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, jsonify, request, send_file
from game.deck import deal
from game.cards import label
from game.hand_ranking import load_rules, rank, category
from game.layout import valid, enumerate_layouts
from game.scoring import score_table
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
    hands = deal(rng)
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
    layouts = [dealer, None, arrange(hands[2], 'balanced', rules, rng), arrange(hands[3], 'greedy', rules, rng)]
    initial = arrange(hands[1], 'random', rules, rng)
    state = {'hands': hands, 'layouts': layouts, 'rules': rules.metadata(), 'difficulty': difficulty}
    token = cipher().encrypt(json.dumps(state).encode()).decode()
    return jsonify(token=token, rows=cards(initial), difficulty=difficulty)

@app.post('/api/submit')
def submit():
    try:
        data = request.get_json()
        state = json.loads(cipher().decrypt(data['token'].encode(), ttl=7200))
        rules = load_rules(ROOT / 'config/rules.yaml')
        rows = data['rows']
        if state['rules'] != rules.metadata() or not valid(state['hands'][1], rows, rules):
            raise ValueError()
        state['layouts'][1] = rows
        result = score_table(state['hands'], state['layouts'], rules)
        return jsonify(score=result, players=[{'name': name, 'rows': cards(layout), 'categories': [category(rank(row, rules)) for row in layout]} for name, layout in zip(('AI dealer', 'You', 'Bot 2', 'Bot 3'), state['layouts'])])
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError):
        return jsonify(error='Use exactly 3 / 5 / 5 cards, with front ≤ middle ≤ back. If your round expired, deal again.'), 400
