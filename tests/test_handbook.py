"""The combination handbook policy is legal and its generated document matches the code."""
import numpy as np
import pytest

from agents.exhaustive_searcher import ExhaustiveSearcher
from agents.playbook import load_playbook, situation_key
from agents.rule_distiller import RULES_DIR
from evaluation.handbook import _example_md, _examples, plan_text, situation_text
from game.deck import deal
from game.rules_config import load_rules

CFG = load_rules()
HAVE = (RULES_DIR / "playbook_rules.json").exists()


@pytest.mark.skipif(not HAVE, reason="run the playbook training first")
def test_playbook_legal_and_deterministic():
    pb = load_playbook(CFG)
    s = ExhaustiveSearcher(CFG)
    rng = np.random.default_rng(11)
    for _ in range(150):
        ls = s.search(deal(rng)[0])
        i = pb.choose(ls)
        assert ls.legal[i] and i == pb.choose(ls)


@pytest.mark.skipif(not HAVE, reason="run the playbook training first")
def test_handbook_examples_match_code():
    pb = load_playbook(CFG)
    for h in _examples(pb, k=3):
        assert any("Strongest leg" in line for line in _example_md(pb, h, CFG))   # asserts vs the code inside


@pytest.mark.skipif(not HAVE, reason="run the playbook training first")
def test_every_plan_renders_one_line_per_leg():
    pb = load_playbook(CFG)
    for key, entry in pb.entries.items():
        if key == "*":
            continue
        assert situation_text(key)
        for p in entry["plans"]:
            lines = plan_text(p, key, CFG)
            assert sum(l.startswith("**") for l in lines) == 3
