"""Policies, optimizer, profiler: legality, leakage-free interfaces, reproducibility."""
import numpy as np
import pytest

from agents.exhaustive_searcher import ExhaustiveSearcher
from agents.monte_carlo_optimizer import MonteCarloOptimizer, homogeneous_model
from agents.opponent_profiler import OpponentProfiler
from agents.opponent_simulator import HELDOUT_POLICIES, TRAIN_POLICIES, PolicyFactory
from agents.tradeoff_evaluator import TradeoffEvaluator
from game.cards import parse_cards
from game.deck import deal, identity_counts
from game.rules_config import load_rules

CFG = load_rules()


@pytest.fixture(scope="module")
def factory():
    return PolicyFactory(CFG, verbose=False)


def dup_heavy_hands(n, seed=0):
    """Hands built from few identities so duplicates are frequent (still physically valid)."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        idents = rng.choice(52, 7, replace=False)
        cards = np.concatenate([idents, idents + 52])[:14]
        out.append(np.sort(rng.choice(cards, 13, replace=False)))
    return out


@pytest.mark.parametrize("name", TRAIN_POLICIES + HELDOUT_POLICIES)
def test_policies_always_legal(factory, name):
    pol = factory.policy(name)
    s = ExhaustiveSearcher(CFG)
    rng = np.random.default_rng(1)
    hands = [deal(rng)[0] for _ in range(60)] + dup_heavy_hands(40)
    for h in hands:
        ls = s.search(h)
        assert ls.legal[pol.choose(ls, rng)]


def test_importance_weights():
    dealer = np.array(parse_cards("As As#2 Kd 2c 3c 4c 5c 6h 7h 8h 9s Td Jd"))
    opp = identity_counts(np.array([parse_cards("As Qd Qh 2d 3d 4d 5d 6d 7d 8d 9d Tc Jc"),
                                    parse_cards("Kd#2 Qd Qh 2d 3d 4d 5d 6d 7d 8d 9d Tc Jc"),
                                    parse_cards("Kd Kd#2 Qh 2d 3d 4d 5d 6d 7d 8d 9d Tc Jc"),
                                    parse_cards("Kd#2 2c#2 Qh 2d 3d 4d 5d 6d 7d 8d 9d Tc Jc"),
                                    parse_cards("Qd Qh Qs 2d 3d 4d 5d 6d 7d 8d 9d Tc Jc")]))
    w = MonteCarloOptimizer.importance_weights(dealer, opp)
    assert w.tolist() == [0.0, 0.5, 0.0, 0.25, 1.0]


def test_optimizer_reproducible_and_legal(factory):
    opt = MonteCarloOptimizer(CFG, factory, budget=4000)
    rng = np.random.default_rng(2)
    for h in [deal(rng)[0] for _ in range(5)] + dup_heavy_hands(5):
        a = opt.decide(h, np.random.default_rng(7))
        b = opt.decide(h, np.random.default_rng(7))
        assert a.best_idx == b.best_idx and a.expected_rows == b.expected_rows
        assert a.layout.is_legal(opt.searcher.ev)
        assert 0 <= a.expected_rows <= 9 and a.std_error > 0
        assert all(q <= a.expected_rows + 1e-9 for _, q, _ in a.runner_ups)


def test_optimizer_is_best_in_sample(factory):
    opt = MonteCarloOptimizer(CFG, factory, budget=4000, adaptive=False)
    h = deal(np.random.default_rng(3))[0]
    r = opt.decide(h, np.random.default_rng(1), keep_q=True)
    assert np.isclose(r.expected_rows, np.nanmax(r.q_all))


def test_pool_mode_matches_exact_dealing(factory):
    opt = MonteCarloOptimizer(CFG, factory, model=homogeneous_model("greedy"), budget=60000)
    h = deal(np.random.default_rng(4))[0]
    ls, q, _ = opt.evaluate(h, offset=0)
    idx = np.array([ls.lex_best(), ls.lex_best(("front", "middle", "back"))])
    exact = opt.exact_q(h, idx, 600, np.random.default_rng(5))
    assert np.allclose(q[idx], exact, atol=0.2)   # ~4 SE of the 600-table exact estimate


def test_shortlist_is_legal_and_diverse(factory):
    te = TradeoffEvaluator(factory.reference(("greedy",)))
    s = ExhaustiveSearcher(CFG)
    ls = s.search(deal(np.random.default_rng(6))[0])
    sl = te.shortlist(ls)
    assert ls.legal[sl].all() and len(sl) >= 5


def test_profiler_identifies_policy(factory):
    prof = OpponentProfiler(factory)
    s = ExhaustiveSearcher(CFG)
    rng = np.random.default_rng(8)
    pol = factory.policy("front")
    for _ in range(15):
        ls = s.search(deal(rng)[0])
        idx = pol.choose(ls, rng)
        prof.observe(ls.strengths(idx), ls.layout(idx).cards())
    post = prof.posterior()
    assert max(post, key=post.get) == "front"
    assert min(post.values()) >= 0.0199  # floor keeps every policy possible
