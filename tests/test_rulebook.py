"""DEALER_RULES.md is generated from the executed ruleset and its examples match the code."""
import pytest

from agents.rule_distiller import RULES_DIR, load_ruleset
from evaluation.rulebook import _points, write_rulebook
from game.rules_config import load_rules

CFG = load_rules()


@pytest.mark.skipif(not (RULES_DIR / "simple_rules.json").exists(), reason="train rules first")
def test_rulebook_matches_ruleset(tmp_path):
    path = write_rulebook(CFG, path=tmp_path / "rules.md")   # asserts every example against the code
    text = path.read_text()
    rs = load_ruleset(CFG, "simple")
    for ln in rs.lines:   # every points-table row is printed with the values the code uses
        assert " | ".join(str(_points(ln.a, ln.b, r)) for r in range(2, 15)) in text
    assert text.count("### Try") == len(rs.recipes)
    assert text.count("### Example") >= 3
