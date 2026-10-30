"""Loader for the configurable competition rules (config/rules.yaml)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import yaml

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "rules.yaml"

FIVE_KIND_OPTIONS = ("above_straight_flush", "below_straight_flush", "as_quads")


@dataclass(frozen=True)
class RulesConfig:
    num_decks: int = 2
    five_of_a_kind: str = "above_straight_flush"
    wheel_straight: bool = True
    duplicate_suit_flush: bool = True
    foul_on_equal: bool = False
    tie_winner: str = "dealer"
    fouled_hand: str = "loses_all_rows"
    reveal_opponent_hands_after_round: bool = True

    def __post_init__(self):
        if self.five_of_a_kind not in FIVE_KIND_OPTIONS:
            raise ValueError(f"five_of_a_kind must be one of {FIVE_KIND_OPTIONS}")
        if self.tie_winner != "dealer":
            raise ValueError("only tie_winner=dealer is supported (confirmed competition rule)")
        if self.fouled_hand != "loses_all_rows":
            raise ValueError("only fouled_hand=loses_all_rows is implemented")
        if self.num_decks != 2:
            raise ValueError("the engine is built for the confirmed two-deck game")

    def to_dict(self) -> dict:
        return asdict(self)

    def short_hash(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode()
        return hashlib.sha1(blob).hexdigest()[:8]

    def with_(self, **kw) -> "RulesConfig":
        return replace(self, **kw)


def load_rules(path: str | Path | None = None) -> RulesConfig:
    p = Path(path) if path else DEFAULT_RULES_PATH
    with open(p) as fh:
        data = yaml.safe_load(fh) or {}
    return RulesConfig(**data)
