"""Exercise the CSV boundary using legal tables from the recorded pilot."""

import json
from pathlib import Path

import pandas as pd
import pytest

from evaluation.audit import audit

PILOT = Path(__file__).resolve().parents[1] / "outputs"


@pytest.fixture
def exports(tmp_path):
    (tmp_path / "datasets").mkdir()
    (tmp_path / "results").mkdir()
    train = pd.read_csv(PILOT / "datasets/training.csv", nrows=1)
    tables = pd.read_csv(PILOT / "datasets/testing.csv", nrows=7)
    results = pd.read_csv(PILOT / "results/tournament.csv", nrows=63)

    def check():
        train.to_csv(tmp_path / "datasets/training.csv", index=False)
        tables.to_csv(tmp_path / "datasets/testing.csv", index=False)
        results.to_csv(tmp_path / "results/tournament.csv", index=False)
        return audit(tmp_path)

    return train, tables, results, check


@pytest.mark.parametrize("reverse", [False, True])
def test_split_overlap(exports, reverse):
    train, _, results, check = exports
    hand = json.loads(results.at[0, "hand"])
    train.at[0, "hand"] = json.dumps(hand[::-1] if reverse else hand)
    for field in ("layout", "optimizer_layout"):
        train.at[0, field] = results.at[0, "layout"]
    with pytest.raises(AssertionError, match="leakage"):
        check()


def test_legitimate_populations_and_policy_choices(exports):
    train, tables, results, check = exports
    train.loc[1] = train.loc[0]
    train.at[1, "hand"] = json.dumps(json.loads(train.at[0, "hand"])[::-1])
    tables.sort_index(ascending=False, inplace=True)
    assert results.layout.nunique() > 1
    assert {4, 5} <= set(results.rows_won)
    report = check()
    assert report["training_dealer_hands"] == 1
    assert report["test_dealer_hands"] == 2
    assert report["tournament_rows_checked"] == 63


def test_rescored_policy_on_another_population(exports):
    _, _, results, check = exports
    results.loc[1] = results.loc[10]
    results.at[1, "population"] = results.at[0, "population"]
    with pytest.raises(AssertionError, match="Testing inputs"):
        check()


@pytest.mark.parametrize(
    "column", ["seed", "hand", "opponent_hands", "opponent_layouts", "rules"]
)
def test_later_policy_must_match_manifest(exports, column):
    _, _, results, check = exports
    results.at[8, column] = 42 if column == "seed" else "[]"
    with pytest.raises(AssertionError, match="Testing inputs"):
        check()


@pytest.mark.parametrize(
    "error", ["missing", "extra", "duplicate", "column", "policy", "repeat"]
)
def test_incomplete_or_ambiguous_pairing(exports, error):
    _, tables, results, check = exports
    if error == "missing":
        tables.drop(index=0, inplace=True)
    elif error == "extra":
        results.drop(index=range(9), inplace=True)
    elif error == "duplicate":
        tables.loc[7] = tables.loc[0]
    elif error == "column":
        tables.drop(columns="seed", inplace=True)
    elif error == "policy":
        results.drop(index=1, inplace=True)
    else:
        results.at[1, "policy"] = results.at[0, "policy"]
    with pytest.raises(AssertionError):
        check()


@pytest.mark.parametrize("wins", [4, 5])
@pytest.mark.parametrize("field", ["at_least_five", "illegal"])
def test_invalid_score_flags(exports, wins, field):
    _, _, results, check = exports
    index = results.index[results.rows_won == wins][0]
    results.at[index, field] = 1 - results.at[index, field]
    with pytest.raises(AssertionError, match=field):
        check()


def test_physical_copy_identity():
    from game.cards import hand_identity

    hand = list(range(13))
    assert hand_identity(hand) == hand_identity(reversed(hand))
    assert hand_identity(hand) != hand_identity([52, *hand[1:]])
    assert hand_identity([0, 52, *hand[2:]])[:2] == (0, 2)
    for invalid in (False, 104, 1, 0.0):
        with pytest.raises(ValueError):
            hand_identity([invalid, *hand[1:]])
