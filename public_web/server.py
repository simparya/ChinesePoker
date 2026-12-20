"""Stateless public interface for the current two-deck competition engine."""
import json
import os
from pathlib import Path
import secrets
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, jsonify, request, send_file
from game.cards import label, validate_cards
from game.hand_ranking import BASE, load_rules, rank, category
from game.inputs import validate_deal, validate_difficulty, validate_state
from agents.live_dealer import DealerObservation, play_dealer
from game.objective import checked_result, normalized_score_inputs
from game.layout import valid, layout_feedback
from agents.opponent_simulator import arrange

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

def request_data():
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError('Duplicate request field')
        return fields

    if not request.is_json:
        return None
    try:
        data = json.loads(request.get_data(), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


@app.post('/api/new')
def new():
    data = request_data()
    if data is None or set(data) - {'difficulty'}:
        return jsonify(error='Expected a JSON object with an optional difficulty.'), 400
    difficulty = data.get('difficulty', 'Medium')
    try:
        validate_difficulty(difficulty)
    except ValueError:
        return jsonify(error='Choose a supported difficulty.'), 400
    try:
        return new_round(difficulty)
    except (ValueError, KeyError, TypeError, OSError):
        return jsonify(error='Cannot start a round. Check the game configuration.'), 503


def new_round(difficulty):
    key = cipher()
    rules = load_rules(ROOT / 'config/rules.yaml')
    rng = np.random.default_rng(secrets.randbits(64))
    dealt = rng.permutation(104)[:26].tolist()
    hands = [dealt[:13], dealt[13:]]
    validate_deal(hands, 2)
    observation = DealerObservation(hands[0], rules, difficulty, 4)
    decision = play_dealer(observation, np.random.default_rng(secrets.randbits(128)), ROOT)
    layouts = [decision.layout, None]
    initial = arrange(tuple(hands[1]), 'random', rules, np.random.default_rng())
    state = {'hands': hands, 'layouts': layouts, 'rules': rules.metadata(), 'difficulty': difficulty}
    if decision.fallback_reason:
        state['fallback_reason'] = decision.fallback_reason
    validate_state(state, rules, 2)
    token = key.encrypt(json.dumps(state).encode()).decode()
    response = dict(token=token, rows=cards(initial), difficulty=difficulty, rules=rules.metadata())
    if decision.fallback_reason:
        # Pages loaded before fallback support render only this display label.
        response['difficulty'] = 'Balanced fallback'
        response['fallback'] = True
    return jsonify(response)

def round_state(data):
    """Authenticate a round before checking the player's arrangement."""
    if not isinstance(data, dict) or set(data) != {'token', 'rows'} or not isinstance(data['token'], str):
        raise ValueError('Expected round data')
    state = json.loads(cipher().decrypt(data['token'].encode(), ttl=7200))
    rules = load_rules(ROOT / 'config/rules.yaml')
    # Guidance only needs the player's hand. Check the full table before scoring.
    if (not isinstance(state, dict) or not rules.matches(state.get('rules'))
            or not isinstance(state.get('hands'), list) or len(state['hands']) != 2
            or not isinstance(state['hands'][1], list)
            or not isinstance(state.get('layouts'), list) or len(state['layouts']) != 2
            or state['layouts'][1] is not None):
        raise ValueError('Round is no longer compatible')
    validate_cards(state['hands'][1], 13)
    if 'difficulty' in state:
        validate_difficulty(state['difficulty'])
    return state, rules


@app.post('/api/validate')
def validate_arrangement():
    try:
        data = request_data()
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
        data = request_data()
        state, rules = round_state(data)
        rows = data.get('rows')
        issues, order_rows = layout_feedback(state['hands'][1], rows, rules)
        if issues:
            result = {'error': ' '.join(issues), 'issues': issues}
            if order_rows:
                result['order_rows'] = order_rows
            return jsonify(result), 400
        validate_state(state, rules, 2)
        layouts = [state['layouts'][0], rows]
        result = checked_result(score_duel, state['hands'], layouts, rules)
        players = [
            {'name': name, 'rows': cards(layout), 'categories': [category(value) for value in strengths]}
            for name, layout, strengths in zip(('AI dealer', 'You'), layouts, result['strengths'])
        ]
        explanations = [explain_row_result(dealer, player) for dealer, player in zip(*result['strengths'])]
        return jsonify(score=result, players=players, row_explanations=explanations)
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError):
        return jsonify(error='This round expired or is no longer valid. Deal a new round.'), 400


def score_duel(hands, layouts, rules):
    """Three matching rows; ties belong to the dealer."""
    if len(hands) != 2 or len(layouts) != 2:
        raise ValueError('Dealer and one player required')
    hands, layouts = normalized_score_inputs(hands, layouts, 2)
    if not all(valid(hand, layout, rules) for hand, layout in zip(hands, layouts)):
        raise ValueError('Illegal layout')
    strengths = [[rank(row, rules) for row in layout] for layout in layouts]
    wins = [a >= b for a, b in zip(*strengths)]
    ties = [a == b for a, b in zip(*strengths)]
    return {'dealer_wins': sum(wins), 'player_wins': 3 - sum(wins),
            'comparisons': [wins], 'ties': [ties], 'strengths': strengths}



DECIDING_RANKS = {
    'pair': ('pair rank',),
    'two pair': ('higher pair rank', 'lower pair rank'),
    'trips': ('trip rank',),
    'straight': ('straight high card',),
    'full house': ('trip rank', 'pair rank'),
    'quads': ('four-of-a-kind rank',),
    'straight flush': ('straight flush high card',),
    'five of a kind': ('five-of-a-kind rank',),
}
RANK_NAMES = ('2', '3', '4', '5', '6', '7', '8', '9', '10', 'jack', 'queen', 'king', 'ace')
CARD_POSITIONS = ('highest', 'second-highest', 'third-highest', 'fourth-highest', 'fifth-highest')


def explain_row_result(dealer, player):
    """Explain two legal strengths from matching rows without reevaluating the cards."""
    if dealer == player:
        return 'Both hands have equal strength. The dealer wins ties.'

    dealer_wins = dealer > player
    winner, loser = (dealer, player) if dealer_wins else (player, dealer)
    winner_name = 'The dealer' if dealer_wins else 'You'
    winner_possessive, loser_possessive = ("The dealer's", 'your') if dealer_wins else ('Your', "the dealer's")
    winner_category, loser_category = category(winner), category(loser)
    if winner_category != loser_category:
        return f'{winner_possessive} hand ({winner_category}) beats {loser_possessive} hand ({loser_category}).'

    # The score packs rank values in base 15, from most to least significant.
    for index, place in enumerate((15**4, 15**3, 15**2, 15, 1)):
        winner_rank = winner % BASE // place % 15
        loser_rank = loser % BASE // place % 15
        if winner_rank == loser_rank:
            continue
        labels = DECIDING_RANKS.get(winner_category)
        if labels is None:  # Flush and high card compare the cards in descending rank order.
            detail = f'{CARD_POSITIONS[index]} card'
        elif index < len(labels):
            detail = labels[index]
        else:
            detail = 'kicker'
        winning_rank, losing_rank = RANK_NAMES[winner_rank - 2], RANK_NAMES[loser_rank - 2]
        verb = 'wins' if dealer_wins else 'win'
        return f'{winner_name} {verb} on {detail} ({winning_rank} vs. {losing_rank}).'

    raise ValueError('Unequal row strengths have no deciding rank')
