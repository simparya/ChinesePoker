"""The Streamlit game supports complete rounds and never reveals hidden cards before submission."""
from pathlib import Path

import pytest

from agents.rule_distiller import RULES_DIR
from game.cards import card_str

st_testing = pytest.importorskip("streamlit.testing.v1")


def _click(at, label):
    [b for b in at.button if b.label == label][0].click().run()


@pytest.mark.skipif(not (RULES_DIR / "simple_rules.json").exists(), reason="train rules first")
def test_full_round(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_HUMAN_LOG", str(tmp_path / "games.jsonl"))
    at = st_testing.AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=180).run()
    assert not at.exception
    hands = at.session_state["hands"]
    page = " ".join(m.value for m in at.markdown)
    # other players' cards must not be rendered before submission (ignore cards shared with my hand)
    mine = {card_str(int(c)) for c in hands[1]}
    hidden = {card_str(int(c)) for c in hands[[0, 2, 3]].ravel()} - mine
    assert not any(h in page for h in hidden)
    assert [b for b in at.button if b.label == "Submit arrangement"][0].disabled
    _click(at, "Quick-fill (greedy back-first) to start from")
    _click(at, "Submit arrangement")
    assert not at.exception
    assert at.session_state["phase"] == "revealed"
    assert len(at.dataframe[0].value) == 9
    assert (tmp_path / "games.jsonl").exists()
    _click(at, "🂠 New round")
    assert at.session_state["phase"] == "arrange"
