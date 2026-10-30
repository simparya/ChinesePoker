"""Distilled rulesets: legality, determinism, JSON round-trip, readable exports."""
import json

import numpy as np
import pytest

from agents.exhaustive_searcher import ExhaustiveSearcher
from agents.rule_distiller import (RULES_DIR, TEMPLATES, Condition, Rule, RuleSet, hand_features,
                                   load_ruleset, ruleset_from_json, template_layout)
from game.deck import deal
from game.rules_config import load_rules

CFG = load_rules()
NAMES = ["simple", "balanced", "advanced", "ifthen", "hand_engineered"]
have_rules = all((RULES_DIR / f"{n}_rules.json").exists() for n in NAMES)


def hands(n=150, seed=0):
    rng = np.random.default_rng(seed)
    out = [deal(rng)[0] for _ in range(n)]
    for _ in range(n // 2):  # duplicate-heavy
        idents = rng.choice(52, 7, replace=False)
        out.append(np.sort(rng.choice(np.concatenate([idents, idents + 52]), 13, replace=False)))
    return out


def test_every_template_is_legal_and_deterministic():
    s = ExhaustiveSearcher(CFG)
    for h in hands(40):
        ls = s.search(h)
        for t in TEMPLATES:
            i = template_layout(ls, t)
            assert ls.legal[i] and i == template_layout(ls, t)


def test_features_are_well_formed():
    s = ExhaustiveSearcher(CFG)
    for h in hands(30):
        f = hand_features(s.search(h))
        assert f["pairs"] * 2 + f["trips"] * 3 <= 13 and 0 <= f["best5"] <= 9


def test_decision_list_order():
    rs = RuleSet("t", [Rule((Condition("pairs", ">=", 2),), "|FMB"), Rule((), "|MFB")], "|BMF", CFG)
    assert rs.which_rule({"pairs": 3}) == 0 and rs.which_rule({"pairs": 0}) == 1


@pytest.mark.skipif(not have_rules, reason="run `python main.py train-rules` first")
@pytest.mark.parametrize("name", NAMES)
def test_saved_rulesets_legal_and_roundtrip(name):
    rs = load_ruleset(CFG, name)
    rs2 = ruleset_from_json(json.loads(json.dumps(rs.to_json())), CFG)
    s = ExhaustiveSearcher(CFG)
    for h in hands():
        ls = s.search(h)
        i = rs.choose(ls)
        assert ls.legal[i]
        assert i == rs2.choose(ls)
    md = (RULES_DIR / f"{name}_rules.md").read_text()
    assert "## How to use" in md and "legal" in md


@pytest.mark.skipif(not have_rules, reason="run `python main.py train-rules` first")
def test_ruleset_rejects_other_rule_config():
    d = load_ruleset(CFG, "simple").to_json()
    with pytest.raises(ValueError):
        ruleset_from_json(d, CFG.with_(foul_on_equal=True))
