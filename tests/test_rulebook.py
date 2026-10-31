"""DEALER_RULES.md is generated from the executed flowchart and its examples match the code."""
import json

import numpy as np
import pytest

from agents.exhaustive_searcher import ExhaustiveSearcher
from agents.rule_distiller import RULES_DIR, load_ruleset, ruleset_from_json
from evaluation.rulebook import write_rulebook
from game.deck import deal
from game.rules_config import load_rules

CFG = load_rules()
HAVE = (RULES_DIR / "dealer_rules.json").exists()


@pytest.mark.skipif(not HAVE, reason="run `python main.py dealer-rules` first")
def test_rulebook_matches_flowchart(tmp_path):
    text = write_rulebook(CFG, path=tmp_path / "rules.md").read_text()   # asserts every example vs the code
    rs = load_ruleset(CFG, "dealer")
    assert text.count("### Way") == len(rs.methods)
    assert text.count("**Q") >= rs.n_questions
    assert text.count("### Example") >= 3


@pytest.mark.skipif(not HAVE, reason="run `python main.py dealer-rules` first")
def test_flowchart_legal_deterministic_roundtrip():
    rs = load_ruleset(CFG, "dealer")
    rs2 = ruleset_from_json(json.loads(json.dumps(rs.to_json())), CFG)
    s = ExhaustiveSearcher(CFG)
    rng = np.random.default_rng(3)
    for _ in range(200):
        ls = s.search(deal(rng)[0])
        i = rs.choose(ls)
        assert ls.legal[i] and i == rs2.choose(ls)
