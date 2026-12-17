"""Single pre-commit boundary for both live applications."""
from game.cards import validate_cards
from game.inputs import validate_difficulty
from game.layout import enumerate_layouts
from .decision_guard import DecisionRejected, verified_layout, verified_decision
from .opponent_simulator import arrange, bounded_count
from .orchestrator import Orchestrator
from .policy_artifact import load_policy
from .rule_distiller import choose


def dealer_layout(hand, rules, difficulty, rng, budget, root):
    validate_difficulty(difficulty)
    budget = bounded_count(budget, 'Scenario budget')
    original = validate_cards(hand, 13)
    model = load_policy(root, 'balanced', rules) if difficulty == 'Hard' else None
    try:
        if difficulty == 'Expert':
            result = Orchestrator(rules).decide(original, rng=rng, budget=budget)
            # Live Expert always searches every legal layout. Verify that count
            # even if the coordinator itself returns a malformed summary.
            count = len(enumerate_layouts(original, rules).ids)
            return verified_decision(original, rules, result, budget, legal_count=count).layout
        if difficulty == 'Hard':
            proposal = choose(enumerate_layouts(original, rules), model)
        else:
            policy = 'random' if difficulty == 'Easy' else 'balanced'
            proposal = arrange(original, policy, rules, rng)
        return verified_layout(original, rules, proposal)
    except DecisionRejected:
        raise
    except (ValueError, TypeError, ArithmeticError, LookupError, AttributeError, RuntimeError):
        raise DecisionRejected('policy_failure') from None
