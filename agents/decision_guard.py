"""Mandatory output checks. Policy scores cannot override a rejection."""
from dataclasses import replace
from math import isclose, isfinite
from sys import float_info

from game.cards import validate_cards
from game.layout import partitions, valid
from .monte_carlo_optimizer import Decision


# Only HARD conditions can reject a decision. Strategic quality and operational
# measurements must never override the checks below or change the chosen rows.
HARD = frozenset({'schema', 'shape', 'card', 'ownership', 'legality', 'partition',
                  'candidates', 'workload', 'utility', 'diagnostics', 'alternatives',
                  'policy_failure'})
SOFT = frozenset({'expected_wins', 'efficiency', 'diversity'})
MONITOR = frozenset({'outcome', 'reason', 'seconds', 'scenarios', 'candidate_count'})


class DecisionRejected(ValueError):
    """Keep the internal reason separate from the message shown to players."""

    def __init__(self, reason):
        self.reason = reason if type(reason) is str and reason in HARD else 'policy_failure'
        super().__init__('Dealer decision rejected. Please start another round.')


def verified_layout(hand, rules, proposal):
    """Copy only bounded rows and check ownership against the pre-decision hand."""
    if (type(proposal) not in (tuple, list) or len(proposal) != 3
            or any(type(row) not in (tuple, list) for row in proposal)
            or tuple(map(len, proposal)) != (3, 5, 5)):
        raise DecisionRejected('shape')
    try:
        rows = tuple(validate_cards(row) for row in proposal)
    except ValueError:
        raise DecisionRejected('card') from None
    if sorted(c for row in rows for c in row) != sorted(hand):
        raise DecisionRejected('ownership')
    if not valid(hand, rows, rules):
        raise DecisionRejected('legality')
    return rows


def _number(value, maximum):
    return ((type(value) is int or (type(value) is float and isfinite(value)))
            and 0 <= value <= maximum)


def _partition(hand, rules, proposal, index):
    rows = verified_layout(hand, rules, proposal)
    positions = partitions()[1]
    if type(index) is not int or not 0 <= index < len(positions):
        raise DecisionRejected('partition')
    # Partition IDs refer to positions in the sorted physical hand.
    expected = [hand[i] for i in positions[index]]
    if expected != [card for row in rows for card in sorted(row)]:
        raise DecisionRejected('partition')
    return rows


def verified_decision(hand, rules, decision, budget, *, max_budget=None, legal_count=None,
                      shortlist_size=None):
    """Validate the Expert result independently of policy-owned ranks and arrays."""
    if type(decision) is not Decision:
        raise DecisionRejected('schema')
    hand = tuple(sorted(hand))
    layout = _partition(hand, rules, decision.layout, decision.partition_id)
    count = decision.candidate_count
    if (type(count) is not int or not 1 <= count <= len(partitions()[1])
            or (legal_count is not None and count > legal_count)
            or (shortlist_size is None and legal_count is not None and count != legal_count)
            or (shortlist_size is not None and count > shortlist_size)):
        raise DecisionRejected('candidates')
    # The optimizer expands only by doubling or by the remaining allowance.
    limit = budget if max_budget is None else int(max_budget)
    reached = budget
    if budget < 1 or type(decision.scenarios) is not int:
        raise DecisionRejected('workload')
    while reached < decision.scenarios and reached < limit:
        reached = min(2 * reached, limit)
    if reached != decision.scenarios:
        raise DecisionRejected('workload')

    expected = decision.expected_wins
    rates = decision.per_row
    if (not _number(expected, 9) or type(rates) is not list or len(rates) != 3
            or not all(_number(value, 1) for value in rates)
            or not isclose(3 * sum(rates), expected, rel_tol=0, abs_tol=1e-12)):
        raise DecisionRejected('utility')
    ci = decision.ci95
    if (type(ci) is not tuple or len(ci) != 2 or not all(_number(v, 9) for v in ci)
            or not ci[0] <= expected <= ci[1]
            or (decision.standard_error is not None if reached == 1
                else not _number(decision.standard_error, 9))
            or not _number(decision.seconds, float_info.max)):
        raise DecisionRejected('diagnostics')

    if type(decision.runners) is not list or len(decision.runners) != min(5, count - 1):
        raise DecisionRejected('alternatives')
    seen = {decision.partition_id}
    runners = []
    for entry in decision.runners:
        if type(entry) is not dict or set(entry) != {'partition_id', 'layout', 'expected_wins'}:
            raise DecisionRejected('alternatives')
        index = entry['partition_id']
        rows = _partition(hand, rules, entry['layout'], index)
        if index in seen or not _number(entry['expected_wins'], expected):
            raise DecisionRejected('alternatives')
        seen.add(index)
        expected = entry['expected_wins']
        runners.append(dict(entry, layout=rows))
    return replace(decision, layout=layout, per_row=rates.copy(), runners=runners)
