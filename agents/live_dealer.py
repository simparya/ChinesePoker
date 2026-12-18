"""Single pre-commit boundary for both live applications."""
from concurrent.futures import CancelledError
from dataclasses import dataclass
from time import monotonic

from game.hand_ranking import Rules
from game.cards import validate_cards
from game.inputs import validate_difficulty
from game.layout import enumerate_layouts
from .decision_guard import DecisionRejected, verified_layout, verified_decision
from .opponent_simulator import arrange, bounded_count, scenarios, validate_workload, DEFAULT_MIXTURE
from .monte_carlo_optimizer import validate_sample
from .reward import FouledProposal, RewardMismatch, verify_estimate
from .tradeoff_evaluator import recipe_index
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


def _expert_sample(hand, rules, rng, budget, checkpoint):
    """Keep trusted input failures distinct from recoverable policy failures."""
    try:
        names, _ = validate_workload(DEFAULT_MIXTURE, budget, 4)
        if 'mc' in names:
            raise DecisionRejected('workload')
        generated = scenarios(tuple(sorted(hand)), rules, DEFAULT_MIXTURE, rng, budget,
                              checkpoint=checkpoint)
        sample = validate_sample(generated, rules)
        if len(sample) != budget:
            raise DecisionRejected('workload')
        return sample
    except DecisionRejected:
        raise
    except (ValueError, TypeError, ArithmeticError, LookupError, AttributeError):
        raise DecisionRejected('workload') from None


def dealer_layout(observation, rng, root, *, checkpoint=lambda: None):
    original, rules = observation.hand, observation.rules
    difficulty, budget = observation.difficulty, observation.budget
    model = load_policy(root, 'balanced', rules) if difficulty == 'Hard' else None
    try:
        checkpoint()
        if difficulty == 'Expert':
            # The referee retains the hypothetical ranks for an independent recount.
            sample = _expert_sample(original, rules, rng, budget, checkpoint)
            checkpoint()
            result = Orchestrator(rules).decide(original, sampled=sample.copy(), budget=budget)
            # Live Expert always searches every legal layout. Verify that count
            # even if the coordinator itself returns a malformed summary.
            checkpoint()
            count = len(enumerate_layouts(original, rules).ids)
            checked = verified_decision(original, rules, result, budget, legal_count=count)
            return verify_estimate(original, rules, checked, sample).layout
        if difficulty == 'Hard':
            layouts = enumerate_layouts(original, rules)
            checkpoint()
            proposal = choose(layouts, model)
        else:
            policy = 'random' if difficulty == 'Easy' else 'balanced'
            proposal = arrange(original, policy, rules, rng)
        return verified_layout(original, rules, proposal)
    except DecisionRejected:
        raise
    except FouledProposal:
        raise DecisionRejected('legality') from None
    except RewardMismatch:
        raise DecisionRejected('utility') from None
    except CancelledError:
        raise DecisionRejected('cancelled') from None
    except (ValueError, TypeError, ArithmeticError, LookupError, AttributeError, RuntimeError, OSError):
        raise DecisionRejected('policy_failure') from None


@dataclass(frozen=True, slots=True)
class LiveDecision:
    layout: tuple
    fallback_reason: str | None = None


def balanced_fallback(hand, rules):
    """Rebuild the legal pool without consulting the failed policy or its RNG."""
    pool = enumerate_layouts(hand, rules)
    return pool.layout(recipe_index(pool, 'balanced'))


# Live work is finite: one 72,072-partition pool per search, three seats
# per Expert table, no nested MC in DEFAULT_MIXTURE, one recovery pool.
# See docs/safety/ledger.md for the time measurements behind these limits.
PRIMARY_SECONDS = 2.0
SECONDS_PER_TABLE = 0.25
RECOVERY_SECONDS = 1.0
RECOVERABLE = frozenset({'policy_failure', 'primary_timeout', 'shape', 'schema',
                         'card', 'ownership', 'legality', 'partition'})


def play_dealer(observation, rng, root, *, cancel=None):
    """Bound both attempts by one monotonic deadline. Cancellation always wins."""
    if type(observation) is not DealerObservation:
        raise ValueError('Expected a validated dealer observation')
    tables = observation.budget if observation.difficulty == 'Expert' else 0
    cutoff = monotonic() + PRIMARY_SECONDS + SECONDS_PER_TABLE * tables
    deadline = cutoff + RECOVERY_SECONDS

    def check_cancelled():
        if cancel is not None and cancel.is_set():
            raise DecisionRejected('cancelled') from None

    def checkpoint(*, recovering=False):
        check_cancelled()
        now = monotonic()
        if now >= deadline:
            raise DecisionRejected('deadline')
        if not recovering and now >= cutoff:
            raise DecisionRejected('primary_timeout')

    hand, rules = observation.hand, observation.rules
    try:
        checkpoint()
        proposal = dealer_layout(observation, rng, root, checkpoint=checkpoint)
        rows = verified_layout(hand, rules, proposal)
        checkpoint()
        return LiveDecision(rows)
    except DecisionRejected as error:
        if error.reason not in RECOVERABLE:
            check_cancelled()
            raise
        reason = error.reason
    except Exception:
        check_cancelled()
        # Unexpected failures are terminal. Never display implementation details.
        raise DecisionRejected('internal_error') from None

    deadline = min(deadline, monotonic() + RECOVERY_SECONDS)
    checkpoint(recovering=True)
    try:
        rows = verified_layout(hand, rules, balanced_fallback(hand, rules))
    except CancelledError:
        raise DecisionRejected('cancelled') from None
    except Exception:
        check_cancelled()
        raise DecisionRejected('fallback_failed') from None
    checkpoint(recovering=True)
    return LiveDecision(rows, reason)
