"""DEALER_RULES.md is generated from the executed ruleset and its examples match the code."""
import pytest

from agents.rule_distiller import RULES_DIR, load_ruleset
from evaluation.rulebook import line_formula, write_rulebook
from game.rules_config import load_rules

CFG = load_rules()


@pytest.mark.skipif(not (RULES_DIR / "simple_rules.json").exists(), reason="train rules first")
def test_rulebook_matches_ruleset(tmp_path):
    path = write_rulebook(CFG, path=tmp_path / "rules.md")   # asserts every worked example vs the code
    text = path.read_text()
    rs = load_ruleset(CFG, "simple")
    for t in rs.recipes:
        assert f"`{t}`" in text
    for ln in rs.lines:
        assert line_formula(ln) in text
    assert text.count("### Example") >= 3
