"""Combination playbook: for each hand *situation* (what poker combinations the 13
cards contain), which combination goes in each leg, and which pair goes where.

Situation key   : multiplicity shape (e.g. 3-2-2 = trips + two pairs), number of
                  suits with 5+ cards, and whether a straight is available.
Pattern         : for each leg (weakest/front, middle, strongest/back) its kind of
                  hand plus which of the hand's groups it keeps together (2+ cards of
                  that rank in the leg). Loose single cards are left to the kicker rule.
                  Groups are ordered: bigger groups first (quads, trips, pairs),
                  higher rank first within a size ("pair #1" = highest pair).
Kicker rule     : among layouts that match a pattern, give the weakest leg the
                  highest leftover cards, then the middle, then the strongest leg.

Every pattern is matched only against legal layouts, so the playbook can never
foul; if no listed pattern can be made, a fixed fallback recipe is used.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from game.hand_ranking import CAT_SHIFT
from game.layout import partition_tables
from game.rules_config import RulesConfig
from .exhaustive_searcher import ExhaustiveSearcher, LayoutSet
from .rule_distiller import RULES_DIR, template_layout

FALLBACK = "McBcFc|FMB"   # "middle first" recipe, used if a ruleset has no "*" line


def hand_groups(hand) -> tuple[list[int], np.ndarray]:
    """Ranks held 2+ times, ordered by (size desc, rank desc), and rank counts."""
    ranks = (np.asarray(hand) % 52) // 4
    rc = np.bincount(ranks, minlength=13)
    groups = sorted((r for r in range(13) if rc[r] >= 2), key=lambda r: (-rc[r], -r))
    return groups, rc


def situation_key(hand) -> str:
    groups, rc = hand_groups(hand)
    shape = "-".join(str(rc[g]) for g in groups) or "0"
    sc = np.bincount(np.asarray(hand) % 4, minlength=4)
    flushes = int(min(2, (sc >= 5).sum()))
    present = np.concatenate([[rc[12] > 0], rc > 0])
    run, straight = 0, 0
    for p in present:
        run = run + 1 if p else 0
        straight |= run >= 5
    return f"{shape}|f{flushes}|s{int(straight)}"


def coarser_keys(key: str) -> list[str]:
    shape, f, s = key.split("|")
    return [key, f"{shape}|{f}|s*", f"{shape}|f*|s*"]


def layout_patterns(ls: LayoutSet) -> tuple[np.ndarray, np.ndarray]:
    """For every legal layout: (layout indices, pattern matrix (n, 3 + 3G) int16).

    Columns: kind value of front, middle, back; then, for the front, middle and back in turn,
    1 if that leg keeps a group together (holds 2+ of its cards) else 0."""
    t = partition_tables()
    groups, _ = hand_groups(ls.hand)
    hr = (ls.hand % 52) // 4
    li = ls.legal_idx
    cats = np.stack([ls.front[li], ls.middle[li], ls.back[li]], axis=1) >> CAT_SHIFT
    if groups:
        c3 = np.stack([(hr[t.comb3] == g).sum(1) for g in groups], 1)
        c5 = np.stack([(hr[t.comb5] == g).sum(1) for g in groups], 1)
        use = (np.hstack([c3[t.front[li]], c5[t.middle[li]], c5[t.back[li]]]) >= 2).astype(int)
    else:
        use = np.zeros((len(li), 0), dtype=int)
    return li, np.hstack([cats, use]).astype(np.int16)


def best_layout_per_pattern(ls: LayoutSet):
    """Unique patterns and, for each, the kicker-rule layout (max front, then middle, then back)."""
    li, P = layout_patterns(ls)
    uniq, inv = np.unique(P, axis=0, return_inverse=True)
    inv = inv.ravel()
    order = np.lexsort((ls.back[li], ls.middle[li], ls.front[li], inv))
    last = np.flatnonzero(np.r_[inv[order][1:] != inv[order][:-1], True])
    return uniq, li[order[last]]


@dataclass
class PlaybookRuleSet:
    name: str
    entries: dict[str, dict]   # situation key -> {"plans": [pattern, ...], "otherwise": recipe}; "*" = any other
    cfg: RulesConfig
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.searcher = ExhaustiveSearcher(self.cfg)

    @property
    def n_rules(self) -> int:
        return len(self.entries)

    def lookup(self, key: str) -> tuple[str, dict]:
        for k in coarser_keys(key):
            if k in self.entries:
                return k, self.entries[k]
        return "*", self.entries.get("*", {"plans": [], "otherwise": FALLBACK})

    def choose_explained(self, ls: LayoutSet) -> tuple[int, str, int]:
        """(layout index, situation line used, plan number used; -1 = the line's 'otherwise' build order)."""
        key, entry = self.lookup(situation_key(ls.hand))
        if entry["plans"]:
            uniq, lay = best_layout_per_pattern(ls)
            for j, p in enumerate(entry["plans"]):
                if len(p) != uniq.shape[1]:
                    continue
                hit = np.flatnonzero((uniq == np.asarray(p)).all(axis=1))
                if len(hit):
                    return int(lay[hit[0]]), key, j
        return template_layout(ls, entry["otherwise"]), key, -1

    def choose(self, ls: LayoutSet, rng=None) -> int:
        return self.choose_explained(ls)[0]

    def to_json(self) -> dict:
        return {"kind": "playbook", "name": self.name, "entries": self.entries, "fallback": FALLBACK,
                "rules_hash": self.cfg.short_hash(), "rules_config": self.cfg.to_dict(), "meta": self.meta}

    def save(self, directory: Path = RULES_DIR) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        p = directory / f"{self.name}_rules.json"
        p.write_text(json.dumps(self.to_json(), indent=1))
        return p


def load_playbook(cfg: RulesConfig, name: str = "playbook", directory: Path = RULES_DIR) -> PlaybookRuleSet:
    d = json.loads((directory / f"{name}_rules.json").read_text())
    if d.get("rules_hash") and d["rules_hash"] != cfg.short_hash():
        raise ValueError(f"playbook was built under rules hash {d['rules_hash']}, current is {cfg.short_hash()}")
    return PlaybookRuleSet(d["name"], d["entries"], cfg, d.get("meta", {}))
