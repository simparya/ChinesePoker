"""Agent 6 - Rule distillation: human-readable dealer rulesets that always return legal layouts.

Two ruleset forms are supported.

(1) RuleSet - an ordered decision list

    IF <conditions on simple hand features> THEN arrange with <template>
    ...
    OTHERWISE arrange with <default template>

A *template* is a deterministic lexicographic recipe over the legal layouts, e.g.
``Bc Fc Mc | F M B`` means:

    1. make the BACK hand type (category) as strong as possible,
    2. then the FRONT hand type, 3. then the MIDDLE hand type,
    4. then make the FRONT as strong as possible (pair rank, kickers),
    5. then the MIDDLE, 6. then the BACK.

Because a template only ever selects among layouts that passed the foul check
(Agent 1), every ruleset is legal by construction; remaining ties are broken by
the lowest layout index, which is deterministic. The JSON export is the exact
object that is executed, and the Markdown export is generated from it.

(2) ScoredRuleSet - build a candidate with each of a few recipes, score each
candidate with a small point table (one linear-in-rank line per row/hand type),
and play the highest-scoring one.
"""
from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from game.cards import RANK_NAMES, cards_str
from game.hand_ranking import CAT_SHIFT, CATEGORY_NAMES, category_values
from game.rules_config import RulesConfig
from .exhaustive_searcher import ExhaustiveSearcher, LayoutSet

RULES_DIR = Path(__file__).resolve().parent.parent / "outputs" / "rules"
ROW_WORD = {"F": "front", "M": "middle", "B": "back"}


# ----------------------------------------------------------------------------- templates
def _template_keys() -> dict[str, tuple[str, ...]]:
    out = {}
    for cp in itertools.permutations("FMB"):
        for fp in itertools.permutations("FMB"):
            out["".join(c + "c" for c in cp) + "|" + "".join(fp)] = tuple(c + "c" for c in cp) + fp
    for fp in itertools.permutations("FMB"):
        out["|" + "".join(fp)] = fp
    return out


TEMPLATES: dict[str, tuple[str, ...]] = _template_keys()


def template_layout(ls: LayoutSet, template: str) -> int:
    idx = ls.legal_idx
    if len(idx) == 0:
        raise RuntimeError("hand has no legal layout under the configured foul rule")
    for k in TEMPLATES[template]:
        row = {"F": ls.front, "M": ls.middle, "B": ls.back}[k[0]]
        v = (row[idx] >> CAT_SHIFT) if k.endswith("c") else row[idx]
        idx = idx[v == v.max()]
    return int(idx[0])


def describe_template(template: str) -> str:
    keys = TEMPLATES[template]
    steps = []
    for k in keys:
        if k.endswith("c"):
            steps.append(f"strongest **{ROW_WORD[k[0]]} hand type**")
        else:
            steps.append(f"strongest **{ROW_WORD[k[0]]}** (rank & kickers)")
    return "Among all legal arrangements, prefer in order: " + "; then ".join(
        f"({i + 1}) {s}" for i, s in enumerate(steps)) + "."


# ----------------------------------------------------------------------------- features
FEATURES = {
    "best5": "hand type of the best 5-card hand you can make",
    "mid_after": "hand type of the best 5 of the remaining 8 cards after taking the best 5",
    "front_after": "hand type of the 3 cards left after greedily building back then middle",
    "pairs": "number of ranks held exactly twice",
    "trips": "number of ranks held exactly three times",
    "quads_plus": "number of ranks held four or more times",
    "top_pair": "rank of your highest pair-or-better (-1 if none)",
    "second_pair": "rank of your second highest pair-or-better (-1 if none)",
    "high_card": "rank of your highest card",
    "aces": "number of aces",
    "max_suit": "most cards held in one suit",
    "flush_suits": "number of suits with 5+ cards",
    "straight": "1 if five consecutive ranks are available, else 0",
    "identical": "number of rank+suit cards held in both copies",
}
CATEGORY_FEATURES = {"best5", "mid_after", "front_after"}
RANK_FEATURES = {"top_pair", "second_pair", "high_card"}


def hand_features(ls: LayoutSet) -> dict[str, int]:
    h = ls.hand
    ranks = (h % 52) // 4
    rc = np.bincount(ranks, minlength=13)
    sc = np.bincount(h % 4, minlength=4)
    inv = np.argsort(category_values(ls.cfg))
    g = template_layout(ls, "|BMF")
    paired = np.flatnonzero(rc >= 2)[::-1]
    present = np.concatenate([[rc[12] > 0], rc > 0])  # ace-low for wheel
    run, straight = 0, 0
    for p in present:
        run = run + 1 if p else 0
        straight |= run >= 5
    return {
        "best5": int(inv[ls.s5.max() >> CAT_SHIFT]),
        "mid_after": int(inv[ls.middle[g] >> CAT_SHIFT]),
        "front_after": int(inv[ls.front[g] >> CAT_SHIFT]),
        "pairs": int((rc == 2).sum()),
        "trips": int((rc == 3).sum()),
        "quads_plus": int((rc >= 4).sum()),
        "top_pair": int(paired[0]) if len(paired) else -1,
        "second_pair": int(paired[1]) if len(paired) > 1 else -1,
        "high_card": int(ranks.max()),
        "aces": int(rc[12]),
        "max_suit": int(sc.max()),
        "flush_suits": int((sc >= 5).sum()),
        "straight": int(straight),
        "identical": int((np.bincount(h % 52, minlength=52) == 2).sum()),
    }


def _value_text(feat: str, v: float) -> str:
    v = int(v)
    if feat in CATEGORY_FEATURES:
        return CATEGORY_NAMES[v]
    if feat in RANK_FEATURES:
        return "none" if v < 0 else RANK_NAMES[v]
    return str(v)


@dataclass(frozen=True)
class Condition:
    feature: str
    op: str        # ">=", "<=", "=="
    value: int

    def holds(self, f: dict) -> bool:
        x = f[self.feature]
        return x >= self.value if self.op == ">=" else x <= self.value if self.op == "<=" else x == self.value

    def mask(self, X: np.ndarray, cols: list[str]) -> np.ndarray:
        x = X[:, cols.index(self.feature)]
        return x >= self.value if self.op == ">=" else x <= self.value if self.op == "<=" else x == self.value

    def text(self) -> str:
        word = {">=": "at least", "<=": "at most", "==": "exactly"}[self.op]
        if self.feature in CATEGORY_FEATURES or self.feature in RANK_FEATURES:
            word = {">=": "at least", "<=": "at most", "==": ""}[self.op]
        return f"{FEATURES[self.feature]} is {word} {_value_text(self.feature, self.value)}".replace("  ", " ")


@dataclass
class Rule:
    conditions: tuple[Condition, ...]
    template: str

    def matches(self, f: dict) -> bool:
        return all(c.holds(f) for c in self.conditions)


@dataclass
class RuleSet:
    name: str
    rules: list[Rule]
    default: str
    cfg: RulesConfig
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.searcher = ExhaustiveSearcher(self.cfg)

    @property
    def n_rules(self) -> int:
        return len(self.rules) + 1

    def which_rule(self, f: dict) -> int:
        for i, r in enumerate(self.rules):
            if r.matches(f):
                return i
        return len(self.rules)

    def template_for(self, ls: LayoutSet) -> str:
        i = self.which_rule(hand_features(ls))
        return self.rules[i].template if i < len(self.rules) else self.default

    def choose(self, ls: LayoutSet, rng=None) -> int:
        return template_layout(ls, self.template_for(ls))

    def arrange(self, hand) -> int:
        return self.choose(self.searcher.search(hand))

    # ------------------------------------------------------------------ serialisation
    def to_json(self) -> dict:
        return {"name": self.name, "default": self.default, "rules_hash": self.cfg.short_hash(),
                "rules_config": self.cfg.to_dict(), "meta": self.meta,
                "rules": [{"if": [[c.feature, c.op, c.value] for c in r.conditions], "then": r.template}
                          for r in self.rules]}

    @classmethod
    def from_json(cls, d: dict, cfg: RulesConfig) -> "RuleSet":
        if d.get("rules_hash") and d["rules_hash"] != cfg.short_hash():
            raise ValueError(f"ruleset was trained under rules hash {d['rules_hash']}, "
                             f"current config is {cfg.short_hash()}")
        rules = [Rule(tuple(Condition(*c) for c in r["if"]), r["then"]) for r in d["rules"]]
        return cls(d["name"], rules, d["default"], cfg, d.get("meta", {}))

    def save(self, directory: Path = RULES_DIR, examples: list | None = None) -> tuple[Path, Path]:
        directory.mkdir(parents=True, exist_ok=True)
        jp = directory / f"{self.name}_rules.json"
        jp.write_text(json.dumps(self.to_json(), indent=2))
        mp = directory / f"{self.name}_rules.md"
        mp.write_text(self.to_markdown(examples or []))
        return jp, mp

    def to_markdown(self, examples: list) -> str:
        ev = self.searcher.ev
        L = [f"# {self.name.capitalize()} dealer ruleset ({self.n_rules} rules)", ""]
        if self.meta.get("summary"):
            L += [self.meta["summary"], ""]
        L += ["Rules config: `" + json.dumps(self.cfg.to_dict()) + f"` (hash `{self.cfg.short_hash()}`)", "",
              "## How to use", "",
              "1. Compute the hand facts listed in the glossary below (all are visible from your 13 cards).",
              "2. Go down the rules **in order** and apply the first rule whose conditions all hold.",
              "3. Arrange with that rule's recipe. Only **legal** arrangements (back ≥ middle ≥ front) are ever "
              "considered, so the result can never foul.",
              "4. If two arrangements are still exactly tied after every step of the recipe, the rows have "
              "identical strength, so either choice scores the same; the program takes the first in its "
              "fixed enumeration order.", "",
              "## Rules", ""]
        for i, r in enumerate(self.rules):
            cond = " **and** ".join(c.text() for c in r.conditions)
            L.append(f"{i + 1}. **If** {cond} → use recipe **{r.template}**.")
        L.append(f"{len(self.rules) + 1}. **Otherwise** → use recipe **{self.default}**.")
        used = sorted({r.template for r in self.rules} | {self.default})
        L += ["", "## Recipes", ""]
        for t in used:
            L.append(f"- **{t}**: {describe_template(t)}")
        L += ["", "Hand types from weakest to strongest: " + ", ".join(
            CATEGORY_NAMES[c] for c in np.argsort(category_values(self.cfg))) + ".",
              "A 3-card front can only be high card, pair or three of a kind.", "",
              "## Glossary of hand facts", ""]
        for k, v in FEATURES.items():
            L.append(f"- `{k}`: {v}")
        if examples:
            L += ["", "## Worked examples", ""]
            for rule_no, hand in examples:
                ls = self.searcher.search(hand)
                idx = self.choose(ls)
                lay = ls.layout(idx)
                L += [f"**Rule {rule_no}** fires for `{cards_str(ls.hand)}`:", "", "```",
                      lay.pretty(ev), "```", ""]
        if self.meta.get("performance"):
            L += ["## Measured performance", "", self.meta["performance"], ""]
        return "\n".join(L) + "\n"


def load_ruleset(cfg: RulesConfig, name: str, directory: Path = RULES_DIR):
    return ruleset_from_json(json.loads((directory / f"{name}_rules.json").read_text()), cfg)


# ----------------------------------------------------------------------------- scored recipes
# Row-strength "primary rank": highest card / pair / top pair / trips rank / straight top, as 2..14.
def primary_rank(strength):
    return ((np.asarray(strength) >> 16) & 15) + 1


@dataclass(frozen=True)
class PointLine:
    """Points for a row whose hand type lies in `cats`: a + b * primary_rank (clipped to 0..100)."""
    row: int                 # 0 front, 1 middle, 2 back
    cats: tuple[int, ...]    # internal category ids
    a: int
    b: int

    def text(self) -> str:
        names = " / ".join(CATEGORY_NAMES[c] for c in self.cats)
        rowname = ("Front", "Middle", "Back")[self.row]
        if self.b == 0:
            return f"{rowname} — {names}: **{self.a}**"
        sign = "+" if self.b > 0 else "-"
        return f"{rowname} — {names}: **{self.a} {sign} {abs(self.b)} × rank**"


def table_points(lines: list, strengths: np.ndarray, cfg: RulesConfig) -> np.ndarray:
    """strengths (..., 3) -> total points (...)."""
    from game.hand_ranking import strength_category
    s = np.asarray(strengths)
    total = np.zeros(s.shape[:-1])
    for r in range(3):
        cat = strength_category(s[..., r], cfg)
        pr = primary_rank(s[..., r])
        pts = np.zeros(s.shape[:-1])
        for ln in lines:
            if ln.row == r:
                m = np.isin(cat, ln.cats)
                pts[m] = np.clip(ln.a + ln.b * pr[m], 0, 100)
        total += pts
    return total


@dataclass
class ScoredRuleSet:
    """Build one arrangement per recipe, score each with the point table, keep the highest
    (ties -> the earlier recipe). Legal by construction: recipes only pick legal layouts."""
    name: str
    recipes: list[str]
    lines: list[PointLine]
    cfg: RulesConfig
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.searcher = ExhaustiveSearcher(self.cfg)

    @property
    def n_rules(self) -> int:
        return len(self.recipes) + len(self.lines)

    def choose(self, ls: LayoutSet, rng=None) -> int:
        idx = [template_layout(ls, t) for t in self.recipes]
        pts = table_points(self.lines, ls.strengths(np.array(idx)), self.cfg)
        return idx[int(np.argmax(pts))]

    def arrange(self, hand) -> int:
        return self.choose(self.searcher.search(hand))

    def to_json(self) -> dict:
        return {"kind": "scored", "name": self.name, "recipes": self.recipes,
                "lines": [[l.row, list(l.cats), l.a, l.b] for l in self.lines],
                "rules_hash": self.cfg.short_hash(), "rules_config": self.cfg.to_dict(), "meta": self.meta}

    def save(self, directory: Path = RULES_DIR, examples: list | None = None) -> tuple[Path, Path]:
        directory.mkdir(parents=True, exist_ok=True)
        jp = directory / f"{self.name}_rules.json"
        jp.write_text(json.dumps(self.to_json(), indent=2))
        mp = directory / f"{self.name}_rules.md"
        mp.write_text(self.to_markdown(examples or []))
        return jp, mp

    def to_markdown(self, examples: list) -> str:
        ev = self.searcher.ev
        L = [f"# {self.name.capitalize()} dealer ruleset ({self.n_rules} rules: "
             f"{len(self.recipes)} recipes + {len(self.lines)} point-table lines)", ""]
        if self.meta.get("summary"):
            L += [self.meta["summary"], ""]
        L += ["Rules config: `" + json.dumps(self.cfg.to_dict()) + f"` (hash `{self.cfg.short_hash()}`)", "",
              "## How to use", "",
              "1. Build one candidate arrangement with **each** recipe below. A recipe only ever considers "
              "**legal** arrangements (back ≥ middle ≥ front), so no candidate can foul.",
              "2. Score each candidate: add up the points of its front, middle and back rows from the point "
              "table (rank = 2…10, J=11, Q=12, K=13, A=14; for pairs/trips/full houses use the rank of the "
              "pair/trips; for two pair the higher pair; for straights the top card; otherwise the highest "
              "card). Points are clipped to 0…100.",
              "3. Play the candidate with the most points. If points tie, play the one from the recipe "
              "listed first.", "",
              "## Recipes (candidates)", ""]
        for i, t in enumerate(self.recipes):
            L.append(f"{i + 1}. **{t}** — {describe_template(t)}")
        L += ["", "## Point table", "", "Any hand type not listed scores 0 in that row.", ""]
        for ln in self.lines:
            L.append(f"- {ln.text()}")
        if examples:
            L += ["", "## Worked examples", ""]
            for hand in examples:
                ls = self.searcher.search(hand)
                idx = [template_layout(ls, t) for t in self.recipes]
                pts = table_points(self.lines, ls.strengths(np.array(idx)), self.cfg)
                pick = int(np.argmax(pts))
                L += [f"Hand `{cards_str(ls.hand)}` — candidate points: " +
                      ", ".join(f"{t}: {p:.0f}" for t, p in zip(self.recipes, pts)) +
                      f" → play **{self.recipes[pick]}**:", "", "```", ls.layout(idx[pick]).pretty(ev), "```", ""]
        if self.meta.get("performance"):
            L += ["## Measured performance", "", self.meta["performance"], ""]
        return "\n".join(L) + "\n"


def ruleset_from_json(d: dict, cfg: RulesConfig):
    if d.get("rules_hash") and d["rules_hash"] != cfg.short_hash():
        raise ValueError(f"ruleset was trained under rules hash {d['rules_hash']}, "
                         f"current config is {cfg.short_hash()}")
    if d.get("kind") == "playbook":
        from .playbook import PlaybookRuleSet
        return PlaybookRuleSet(d["name"], d["entries"], cfg, d.get("meta", {}))
    if d.get("kind") == "flowchart":
        return FlowchartRuleSet(d["name"], d["methods"], d["nodes"], cfg, d.get("meta", {}))
    if d.get("kind") == "scored":
        return ScoredRuleSet(d["name"], d["recipes"], [PointLine(r, tuple(c), a, b) for r, c, a, b in d["lines"]],
                             cfg, d.get("meta", {}))
    return RuleSet.from_json(d, cfg)


# ----------------------------------------------------------------------------- flowchart (no-numbers) rules
# A FlowchartRuleSet sets the cards a few fixed ways ("methods"), then answers yes/no questions
# about what those setups look like (kind of hand in each leg, card ranks, simple hand facts) to
# pick which setup to play. No points or arithmetic are involved.
FLOW_LEGS = (("weak", 0), ("middle", 1), ("strong", 2))


def hand_facts(hand) -> dict[str, int]:
    """Facts a dealer can see from the 13 cards alone. Ranks are 2..14 (A = 14), 0 = none."""
    h = np.asarray(hand)
    ranks = (h % 52) // 4
    rc = np.bincount(ranks, minlength=13)
    sc = np.bincount(h % 4, minlength=4)
    paired = np.flatnonzero(rc >= 2)[::-1]
    present = np.concatenate([[rc[12] > 0], rc > 0])
    run, straight = 0, 0
    for p in present:
        run = run + 1 if p else 0
        straight |= run >= 5
    return {"pairs": int((rc == 2).sum()), "trips": int((rc == 3).sum()), "quads_plus": int((rc >= 4).sum()),
            "top_pair": int(paired[0]) + 2 if len(paired) else 0, "aces": int(rc[12]),
            "flush_suits": int((sc >= 5).sum()), "straight": int(straight)}


HAND_FACTS = ("pairs", "trips", "quads_plus", "top_pair", "aces", "flush_suits", "straight")


def flow_feature_names(n_methods: int) -> list[str]:
    names = [f"m{k}:{leg}:kind" for k in range(n_methods) for leg, _ in FLOW_LEGS]
    names += [f"m{k}:weak:card" for k in range(n_methods)]
    return names + list(HAND_FACTS)


def flow_features(strengths: np.ndarray, facts: dict) -> list[int]:
    """strengths: (n_methods, 3) row strengths of each method's layout (front, middle, back)."""
    s = np.asarray(strengths)
    out = [int(s[k, r] >> CAT_SHIFT) for k in range(len(s)) for _, r in FLOW_LEGS]
    out += [int(primary_rank(s[k, 0])) for k in range(len(s))]
    return out + [facts[f] for f in HAND_FACTS]


@dataclass
class FlowchartRuleSet:
    """nodes[i] is {"feature", "value", "yes", "no"} (question: feature >= value?) or {"play": k}."""
    name: str
    methods: list[str]
    nodes: list[dict]
    cfg: RulesConfig
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.searcher = ExhaustiveSearcher(self.cfg)
        self.feature_names = flow_feature_names(len(self.methods))

    @property
    def n_questions(self) -> int:
        return sum("play" not in n for n in self.nodes)

    @property
    def n_rules(self) -> int:
        return self.n_questions + sum("play" in n for n in self.nodes)

    def leaf_for(self, feats: dict) -> int:
        i = 0
        while "play" not in self.nodes[i]:
            n = self.nodes[i]
            i = n["yes"] if feats[n["feature"]] >= n["value"] else n["no"]
        return i

    def choose(self, ls: LayoutSet, rng=None) -> int:
        idx = [template_layout(ls, t) for t in self.methods]
        feats = dict(zip(self.feature_names, flow_features(ls.strengths(np.array(idx)), hand_facts(ls.hand))))
        return idx[self.nodes[self.leaf_for(feats)]["play"]]

    def arrange(self, hand) -> int:
        return self.choose(self.searcher.search(hand))

    def to_json(self) -> dict:
        return {"kind": "flowchart", "name": self.name, "methods": self.methods, "nodes": self.nodes,
                "rules_hash": self.cfg.short_hash(), "rules_config": self.cfg.to_dict(), "meta": self.meta}

    def save(self, directory: Path = RULES_DIR) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        jp = directory / f"{self.name}_rules.json"
        jp.write_text(json.dumps(self.to_json(), indent=2))
        return jp
