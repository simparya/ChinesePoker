"""Single pre-commit boundary for both live applications."""
from dataclasses import dataclass

from game.hand_ranking import Rules
from game.cards import validate_cards
from game.inputs import validate_difficulty
from game.layout import enumerate_layouts
from .decision_guard import DecisionRejected, verified_layout, verified_decision
from .opponent_simulator import arrange, bounded_count, scenarios, DEFAULT_MIXTURE
from .reward import verify_estimate
from .orchestrator import Orchestrator
from .policy_artifact import load_policy
from .rule_distiller import choose


@dataclass(frozen=True, slots=True)
class DealerObservation:
    """Only the dealer's own cards and the public decision settings."""
    hand: tuple
    rules: Rules
    difficulty: str
    budget: int

    def __post_init__(self):
        if type(self.rules) is not Rules:
            raise ValueError('Expected public rules')
        validate_difficulty(self.difficulty)
        object.__setattr__(self, 'hand', validate_cards(self.hand, 13))
        object.__setattr__(self, 'budget', bounded_count(self.budget, 'Scenario budget'))


def dealer_layout(observation, rng, root):
    original, rules = observation.hand, observation.rules
    difficulty, budget = observation.difficulty, observation.budget
    model = load_policy(root, 'balanced', rules) if difficulty == 'Hard' else None
    try:
        if difficulty == 'Expert':
            # The referee retains the hypothetical ranks for an independent recount.
            sample = scenarios(tuple(sorted(original)), rules, DEFAULT_MIXTURE, rng, budget)
            result = Orchestrator(rules).decide(original, sampled=sample.copy(), budget=budget)
            # Live Expert always searches every legal layout. Verify that count
            # even if the coordinator itself returns a malformed summary.
            count = len(enumerate_layouts(original, rules).ids)
            checked = verified_decision(original, rules, result, budget, legal_count=count)
            return verify_estimate(original, rules, checked, sample).layout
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
