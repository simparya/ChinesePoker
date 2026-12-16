"""Validation shared by the two live two-deck applications."""
from .cards import validate_cards
from .layout import valid
from .scoring import score_table

DIFFICULTIES = ('Easy', 'Medium', 'Hard', 'Expert')


def validate_difficulty(value):
    if type(value) is not str or value not in DIFFICULTIES:
        raise ValueError('Choose a supported difficulty.')


def validate_settings(difficulty, budget, seed):
    validate_difficulty(difficulty)
    if type(budget) is not int or not 2 <= budget <= 512:
        raise ValueError('Choose 2 to 512 scenario tables.')
    if type(seed) is not int or not 0 <= seed < 2**53:
        raise ValueError('Choose a nonnegative seed within the browser integer range.')


def validate_deal(hands, players):
    if not isinstance(hands, (list, tuple)) or len(hands) != players or players not in (2, 4):
        raise ValueError('Wrong number of hands.')
    for hand in hands:
        if not isinstance(hand, (list, tuple)):
            raise ValueError('Expected a sequence of physical cards.')
        validate_cards(hand, 13)
    validate_cards([card for hand in hands for card in hand], players * 13)


def validate_state(state, rules, players):
    """Check stored state before use. Player-only guidance has a narrower contract."""
    if not isinstance(state, dict) or not rules.matches(state.get('rules')):
        raise ValueError('Round rules changed.')
    validate_deal(state.get('hands'), players)
    layouts = state.get('layouts')
    if not isinstance(layouts, list) or len(layouts) != players:
        raise ValueError('Invalid layout count.')
    if players == 4:
        validate_settings(state.get('difficulty'), state.get('budget'), state.get('seed'))
        if type(state.get('revealed')) is not bool or not valid(state['hands'][1], state.get('initial'), rules):
            raise ValueError('Invalid practice round.')
    elif 'difficulty' in state:
        validate_difficulty(state['difficulty'])
    for seat, (hand, layout) in enumerate(zip(state['hands'], layouts, strict=True)):
        if seat == 1 and (players == 2 or not state['revealed']):
            if layout is not None:
                raise ValueError('Player layout already committed.')
        elif not valid(hand, layout, rules):
            raise ValueError('Invalid stored layout.')
    if players == 4:
        if 'comparison' not in state:
            raise ValueError('Missing comparison state.')
        if state['revealed'] and state.get('score') != score_table(state['hands'], layouts, rules):
            raise ValueError('Inconsistent practice result.')
