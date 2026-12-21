"""Verify exported physical tables, held-out splits and independently rescore results."""

import json
from pathlib import Path
import pandas as pd
from game.cards import hand_identity
from evaluation.tournament import POLICIES, TABLE_FIELDS
from game.hand_ranking import Rules
from game.layout import valid
from game.scoring import score_table


def _verify_pairing(tables, results):
    """Match every policy to a unique recorded scenario regardless of CSV row order."""
    key = ["deal_id", "population"]
    fields = list(TABLE_FIELDS)
    for frame, required in ((tables, fields), (results, fields + ["policy"])):
        if (
            frame.empty
            or not set(required).issubset(frame)
            or frame[required].isna().any().any()
        ):
            raise AssertionError("Testing inputs missing or incomplete")
    if tables.duplicated(key).any():
        raise AssertionError("Duplicate testing scenario")
    if (
        results.duplicated(key + ["policy"]).any()
        or not results.policy.isin(POLICIES).all()
    ):
        raise AssertionError("Duplicate or unknown policy")

    expected = tables[fields].set_index(key)
    observed = results[fields].set_index(key)
    # Unique policy slots plus full cardinality preclude missing tables or policies.
    if len(observed) != len(expected) * len(POLICIES) or not observed.equals(
        expected.reindex(observed.index)
    ):
        raise AssertionError("Testing inputs differ from scored tables")


def audit(output="outputs"):
    root = Path(output)
    training = pd.read_csv(root / "datasets/training.csv")
    test = pd.read_csv(
        root / "results/tournament.csv", dtype={"illegal": str, "at_least_five": str}
    )
    table_inputs = pd.read_csv(root / "datasets/testing.csv")
    if training.empty:
        raise AssertionError("Missing training records")
    _verify_pairing(table_inputs, test)
    train_hands = {hand_identity(json.loads(h)) for h in training.hand.unique()}
    test_hands = {hand_identity(json.loads(h)) for h in test.hand.unique()}
    if train_hands & test_hands:
        raise AssertionError("Training/test dealer leakage")
    for row in training.itertuples():
        rules = Rules(**json.loads(row.rules))
        hand = json.loads(row.hand)
        if not valid(hand, json.loads(row.layout), rules):
            raise AssertionError("Invalid training layout")
        if not valid(hand, json.loads(row.optimizer_layout), rules):
            raise AssertionError("Invalid optimizer recommendation")
    for row in test.itertuples():
        rules = Rules(**json.loads(row.rules))
        hands = [json.loads(row.hand)] + json.loads(row.opponent_hands)
        layouts = [json.loads(row.layout)] + json.loads(row.opponent_layouts)
        actual = score_table(hands, layouts, rules)
        if actual["dealer_wins"] != row.rows_won:
            raise AssertionError("Score mismatch")
        if actual["per_row_wins"] != [row.front_wins, row.middle_wins, row.back_wins]:
            raise AssertionError("Row score mismatch")
        if row.at_least_five != str(int(actual["dealer_wins"] >= 5)):
            raise AssertionError("at_least_five mismatch")
        if row.illegal != "0":
            raise AssertionError("illegal mismatch for a legal table")
    result = {
        "training_dealer_hands": len(train_hands),
        "test_dealer_hands": len(test_hands),
        "training_rows_checked": len(training),
        "heldout_table_inputs_checked": len(table_inputs),
        "tournament_rows_checked": len(test),
        "all_layouts_legal": True,
        "all_physical_deals_valid": True,
        "no_train_test_overlap": True,
        "all_exported_scores_recomputed": True,
    }
    (root / "results/audit.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="outputs")
    print(json.dumps(audit(parser.parse_args().output), indent=2))
