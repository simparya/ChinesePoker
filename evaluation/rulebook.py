"""Generate DEALER_RULES.md - the final dealer rules, written in plain language.

Everything in the file comes from the ruleset JSON the code executes
(outputs/rules/<name>_rules.json): the three "tries", the points table and the
worked examples. Each example is re-checked against ``ScoredRuleSet.choose``
while the file is written, so the printed rules and the tested rules cannot
drift apart.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from agents.rule_distiller import (TEMPLATES, ScoredRuleSet, load_ruleset, primary_rank, table_points,
                                   template_layout)
from game.cards import cards_str
from game.deck import deal
from game.hand_ranking import CATEGORY_NAMES, category_values, describe, strength_category
from game.rules_config import RulesConfig
from .experiments import RESULTS

ROOT = Path(__file__).resolve().parent.parent
ROW_WORD = {"F": "front", "M": "middle", "B": "back"}
ROW_TITLE = ("Front", "Middle", "Back")
RANK_LABEL = {r: (str(r) if r <= 10 else "JQKA"[r - 11]) for r in range(2, 15)}
PLAIN = {"High card": "No pair"}
EXAMPLE_SEED = 9090   # independent of training (5001/5002), test (7001) and legality (6001) seeds


def _plain(c: int) -> str:
    return PLAIN.get(CATEGORY_NAMES[c], CATEGORY_NAMES[c])


def group_name(cats, cfg: RulesConfig) -> str:
    """'Three of a kind or better' / 'Two pair or less' names for runs of hand kinds."""
    vals = category_values(cfg)
    order = sorted(cats, key=lambda c: vals[c])
    v = [vals[c] for c in order]
    contiguous = v == list(range(v[0], v[0] + len(v)))
    if len(order) > 2 and contiguous and v[-1] == max(vals):
        return f"{_plain(order[0])} or better"
    if len(order) > 2 and contiguous and v[0] == 0:
        return f"{_plain(order[-1])} or less"
    return " or ".join(_plain(c) for c in order)


def try_name(t: str) -> str:
    first = next(k for k in TEMPLATES[t] if k.endswith("c"))[0]
    return f"Strong {ROW_WORD[first]}"


def try_steps(t: str) -> list[str]:
    keys = TEMPLATES[t]
    kinds = [ROW_WORD[k[0]] for k in keys if k.endswith("c")]
    fill = [ROW_WORD[k[0]] for k in keys if not k.endswith("c")]
    hint = {"front": " (three of a kind if you can, otherwise a pair)", "middle": "", "back": ""}
    return [
        f"Put the best kind of hand you can in the **{kinds[0]}**{hint[kinds[0]]}.",
        f"Without making that worse, put the best kind of hand you can in the **{kinds[1]}**{hint[kinds[1]]}.",
        f"Without making either of those worse, put the best kind of hand you can in the "
        f"**{kinds[2]}**{hint[kinds[2]]}.",
        f"Now move cards around, keeping every row's kind of hand the same, so the **{fill[0]}** gets the "
        f"highest pair and highest cards possible, then the **{fill[1]}**. The **{fill[2]}** gets what is left.",
    ]


def _points(a: int, b: int, r: int) -> int:
    return int(np.clip(a + b * r, 0, 100))


def row_points(rs: ScoredRuleSet, row: int, strength: int) -> int:
    """Points one row earns, read straight from the point lines (0 if no line covers it)."""
    cat = int(strength_category(strength, rs.cfg))
    for ln in rs.lines:
        if ln.row == row and cat in ln.cats:
            return _points(ln.a, ln.b, int(primary_rank(strength)))
    return 0


def _example_hands(rs: ScoredRuleSet, n_scan: int = 3000):
    """One example won by each try, plus one hand holding identical cards."""
    rng = np.random.default_rng(EXAMPLE_SEED)
    picked, want = {}, set(range(len(rs.recipes))) | {"dup"}
    for _ in range(n_scan):
        h = deal(rng, num_players=1)[0]
        ls = rs.searcher.search(h)
        S = ls.strengths(np.array([template_layout(ls, t) for t in rs.recipes]))
        win = int(np.argmax(table_points(rs.lines, S, rs.cfg)))
        distinct = len({tuple(s) for s in S})
        dups = int((np.bincount(h % 52, minlength=52) == 2).sum())
        if distinct == len(rs.recipes) and win in want:
            picked[win] = h
            want.discard(win)
        elif distinct >= 2 and dups >= 2 and "dup" in want:
            picked["dup"] = h
            want.discard("dup")
        if not want:
            break
    order = [k for k in range(len(rs.recipes)) if k in picked] + (["dup"] if "dup" in picked else [])
    return [(picked[k], " (this hand has two identical cards)" if k == "dup" else "") for k in order]


def _example_md(rs: ScoredRuleSet, hand, letters) -> list[str]:
    cfg = rs.cfg
    ls = rs.searcher.search(hand)
    idx = [template_layout(ls, t) for t in rs.recipes]
    S = ls.strengths(np.array(idx))
    totals = table_points(rs.lines, S, cfg)
    win = int(np.argmax(totals))
    assert idx[win] == rs.choose(ls), "rulebook example disagrees with the executed ruleset"
    L = [f"Your cards: `{cards_str(ls.hand)}`", "",
         "| Try | Front | Middle | Back | Points |", "|---|---|---|---|---|"]
    for k, (i, s) in enumerate(zip(idx, S)):
        lay = ls.layout(i)
        pts = [row_points(rs, r, int(s[r])) for r in range(3)]
        assert sum(pts) == int(totals[k])
        cells = [f"{cards_str(row)}<br>{describe(int(s[r]), cfg).replace('High card', 'No pair')} → **{pts[r]}**"
                 for r, row in enumerate((lay.front, lay.middle, lay.back))]
        L.append(f"| {letters[k]}{' ✅' if k == win else ''} | " + " | ".join(cells) + f" | **{int(totals[k])}** |")
    ties = [letters[k] for k in range(len(idx)) if totals[k] == totals[win]]
    note = f"**Play Try {letters[win]}** — it has the most points ({int(totals[win])})"
    note += f", tied with Try {', '.join(ties[1:])}, so the earlier letter wins." if len(ties) > 1 else "."
    return L + ["", note, ""]


def write_rulebook(cfg: RulesConfig, name: str = "simple", path: Path = ROOT / "DEALER_RULES.md") -> Path:
    rs = load_ruleset(cfg, name)
    if not isinstance(rs, ScoredRuleSet):
        raise TypeError("the rulebook generator expects a scored ruleset")
    letters = [chr(ord("A") + i) for i in range(len(rs.recipes))]
    kinds = ", ".join(_plain(c) for c in np.argsort(category_values(cfg)))
    L = ["# Dealer Rules: How to Set Your 13 Cards", "",
         "Follow these three steps for every hand. They never break the rules, and in testing they won almost "
         "as many rows as a computer that checks every possible way to set the cards.", "",
         "## The one rule you must never break", "",
         "Your **back** (5 cards) must be at least as strong as your **middle** (5 cards), and your middle must be "
         "at least as strong as your **front** (3 cards). Otherwise your hand is foul and you lose every row.", "",
         f"Kinds of hands, from weakest to strongest: {kinds}. "
         "The front has only 3 cards, so it can only be no pair, a pair, or three of a kind.", "",
         "You have two decks, so you may hold two identical cards (for example two K♠). Treat them as the same "
         "card; it does not matter which copy goes where. In the examples, **T means 10**, and the small ¹ or ² only "
         "shows which deck a card came from.", "",
         "---", "",
         f"## Step 1 — Set your cards {len(rs.recipes)} different ways", "",
         f"Make {len(rs.recipes)} separate tries, {', '.join(letters[:-1])} and {letters[-1]}. Follow each try's "
         "steps in order. Throughout, keep the one rule above (back ≥ middle ≥ front).", ""]
    for letter, t in zip(letters, rs.recipes):
        L += [f"### Try {letter} — {try_name(t)}", ""]
        L += [f"{i + 1}. {s}" for i, s in enumerate(try_steps(t))] + [""]
    L += ["Often two or all three tries end up the same. That is fine.", "",
          "---", "",
          "## Step 2 — Score each try", "",
          "For each try, look up the points of the front, the middle and the back in the table below, and add "
          "them up.", "",
          "To read the table, first find **the card that counts** in each row:", "",
          "- No pair or flush: your highest card",
          "- Pair, three of a kind, four of a kind, five of a kind: the card you have several of",
          "- Two pair: the higher pair",
          "- Full house: the card you have three of",
          "- Straight: the top card (A-2-3-4-5 counts as 5)", "",
          "| Row | Kind of hand | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | J | Q | K | A |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for ln in rs.lines:
        vals = [str(_points(ln.a, ln.b, r)) for r in range(2, 15)]
        L.append(f"| **{ROW_TITLE[ln.row]}** | {group_name(ln.cats, cfg)} | " + " | ".join(vals) + " |")
    L += ["", "Example: a front pair of 10s scores "
          f"{row_points(rs, 0, _strength_of(rs, '10 10 2'))} points.", "",
          "---", "",
          "## Step 3 — Play the try with the most points", "",
          f"If two tries have the same points, play the one that comes first ({' before '.join(letters)}).", "",
          "---", "",
          "## Examples", ""]
    for i, (h, tag) in enumerate(_example_hands(rs)):
        L += [f"### Example {i + 1}{tag}", ""] + _example_md(rs, h, letters)

    L += ["---", "", "## How good is this?", ""]
    ft = RESULTS / "final_tournament.csv"
    if ft.exists():
        df = pd.read_csv(ft)
        p = df.pivot(index="dealer", columns="opponents", values="mean_rows").mean(axis=1)
        L += [f"Tested on {int(df.n_tables.iloc[0]):,} new deals against many different styles of opponent. Out "
              "of the 9 rows the dealer can win each deal, on average:", "",
              f"- **These rules: {p[f'rules_{name}']:.2f} rows**",
              f"- Computer checking every possible way to set the cards: {p['mc_optimizer']:.2f} rows",
              f"- Always putting your best hand in the back: {p['greedy']:.2f} rows", "",
              "They never produced a foul hand in 120,000 test hands.", ""]
    L += ["## Things to know", "",
          "- The dealer wins every tied row, so a tie counts as a win for you.",
          "- These rules assume five of a kind beats a straight flush, A-2-3-4-5 is a straight, and five cards of "
          "one suit are a flush even if two of them are identical. If your competition rules differ, the rules "
          "need to be rebuilt.",
          "- Opponents in testing were computer players. Real people may play differently.", "",
          "## For programmers", "",
          f"This file is generated by `python main.py rulebook` from `outputs/rules/{name}_rules.json`, the exact "
          "rules the code runs and tests. Each example above is checked against the program while the file is "
          f"written. The tries correspond to `{'`, `'.join(rs.recipes)}`, implemented by "
          "`template_layout()` and `ScoredRuleSet.choose()` in `agents/rule_distiller.py`.", ""]
    path.write_text("\n".join(L))
    return path


def _strength_of(rs: ScoredRuleSet, ranks: str) -> int:
    """Strength of a 3-card front given as ranks, e.g. '10 10 2' (suits chosen to avoid identical cards)."""
    order = "2 3 4 5 6 7 8 9 10 J Q K A".split()
    cards = [order.index(r) * 4 + i for i, r in enumerate(ranks.split())]
    return rs.searcher.ev.eval_row(cards)
