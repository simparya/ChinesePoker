"""Generate DEALER_RULES.md - the final, human-followable dealer rulebook.

Everything in the rulebook is derived from the ruleset JSON that the code
executes (outputs/rules/<name>_rules.json): recipes, point formulas, the
pre-computed lookup grid and the worked examples. Each worked example is
re-checked against ``ScoredRuleSet.choose`` while the file is written, so the
printed rules and the tested rules cannot drift apart.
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
ROW_TITLE = ("Front", "Middle", "Back")
ROW_WORD = {"F": "front", "M": "middle", "B": "back"}
RANK_LABEL = {r: (str(r) if r <= 10 else "JQKA"[r - 11]) for r in range(2, 15)}
EXAMPLE_SEED = 9090   # independent of training (5001/5002), test (7001) and legality (6001) seeds


def recipe_nickname(t: str) -> str:
    cats = [ROW_WORD[k[0]] for k in TEMPLATES[t] if k.endswith("c")]
    return f"{cats[0].capitalize()} first, then {cats[1]}, then {cats[2]}"


def group_name(cats, cfg: RulesConfig) -> str:
    """'Three of a kind or better' style names for contiguous runs of hand types."""
    vals = category_values(cfg)
    order = sorted(cats, key=lambda c: vals[c])
    v = [vals[c] for c in order]
    contiguous = v == list(range(v[0], v[0] + len(v)))
    if len(order) > 2 and contiguous and v[-1] == max(vals):
        return f"{CATEGORY_NAMES[order[0]]} or better"
    if len(order) > 2 and contiguous and v[0] == 0:
        return f"{CATEGORY_NAMES[order[-1]]} or worse"
    return " / ".join(CATEGORY_NAMES[c] for c in order)


def line_formula(ln) -> str:
    return f"{ln.a}" if ln.b == 0 else f"{ln.a} {'+' if ln.b > 0 else '-'} {abs(ln.b)} × rank"


def recipe_steps(t: str) -> list[str]:
    keys = TEMPLATES[t]
    cats = [ROW_WORD[k[0]] for k in keys if k.endswith("c")]
    fine = [ROW_WORD[k[0]] for k in keys if not k.endswith("c")]
    return [
        f"Make the **{cats[0]}** the best *hand type* it can be in any legal arrangement.",
        f"Keeping that, make the **{cats[1]}** the best hand type it can be.",
        f"Keeping both, make the **{cats[2]}** the best hand type it can be.",
        f"With all three hand types now fixed, use your remaining choices to make the **{fine[0]}** as strong as "
        f"possible (higher pair/trips rank, then higher kickers), then the **{fine[1]}**, then the **{fine[2]}**.",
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
    """One example per winning recipe, one duplicate-heavy example, one where all candidates agree."""
    rng = np.random.default_rng(EXAMPLE_SEED)
    picked, want = {}, set(range(len(rs.recipes))) | {"dup", "same"}
    for _ in range(n_scan):
        h = deal(rng, num_players=1)[0]
        ls = rs.searcher.search(h)
        idx = [template_layout(ls, t) for t in rs.recipes]
        S = ls.strengths(np.array(idx))
        pts = table_points(rs.lines, S, rs.cfg)
        win = int(np.argmax(pts))
        distinct = len({tuple(s) for s in S})
        dups = int((np.bincount(h % 52, minlength=52) == 2).sum())
        if distinct == 3 and win in want:
            picked[win] = h
            want.discard(win)
        elif distinct >= 2 and dups >= 2 and "dup" in want:
            picked["dup"] = h
            want.discard("dup")
        elif distinct == 1 and "same" in want:
            picked["same"] = h
            want.discard("same")
        if not want:
            break
    order = [k for k in range(len(rs.recipes)) if k in picked] + [k for k in ("dup", "same") if k in picked]
    tags = {"dup": " — hand with identical cards", "same": " — all recipes agree"}
    return [(picked[k], tags.get(k, "")) for k in order]


def _example_md(rs: ScoredRuleSet, hand, letters) -> list[str]:
    cfg, ev = rs.cfg, rs.searcher.ev
    ls = rs.searcher.search(hand)
    idx = [template_layout(ls, t) for t in rs.recipes]
    S = ls.strengths(np.array(idx))
    pts_total = table_points(rs.lines, S, cfg)
    win = int(np.argmax(pts_total))
    assert idx[win] == rs.choose(ls), "rulebook example disagrees with the executed ruleset"
    L = [f"**Hand:** `{cards_str(ls.hand)}`", "",
         "| Candidate | Front | Middle | Back | Points (F + M + B) | Total |", "|---|---|---|---|---|---|"]
    for k, (i, s) in enumerate(zip(idx, S)):
        lay = ls.layout(i)
        row_pts = [row_points(rs, r, int(s[r])) for r in range(3)]
        assert sum(row_pts) == int(pts_total[k])
        cells = [f"{cards_str(row)}<br>*{describe(int(s[r]), cfg)}*"
                 for r, row in enumerate((lay.front, lay.middle, lay.back))]
        mark = " ✅" if k == win else ""
        L.append(f"| {letters[k]}{mark} | " + " | ".join(cells) +
                 f" | {row_pts[0]} + {row_pts[1]} + {row_pts[2]} | **{int(pts_total[k])}** |")
    if len({tuple(s) for s in S}) == 1:
        note = "All three recipes give the same arrangement, so there is nothing to compare: play it."
    else:
        ties = [letters[k] for k in range(len(idx)) if pts_total[k] == pts_total[win]]
        note = (f"Play **{letters[win]}** ({int(pts_total[win])} points)"
                + (f" — tied with {', '.join(ties[1:])}, so the earlier recipe wins." if len(ties) > 1 else "."))
    return L + ["", note, ""]


def write_rulebook(cfg: RulesConfig, name: str = "simple", path: Path = ROOT / "DEALER_RULES.md") -> Path:
    rs = load_ruleset(cfg, name)
    if not isinstance(rs, ScoredRuleSet):
        raise TypeError("the rulebook generator expects a scored ruleset")
    letters = [chr(ord("A") + i) for i in range(len(rs.recipes))]
    inv = np.argsort(category_values(cfg))
    type_order = ", ".join(CATEGORY_NAMES[c] for c in inv)

    perf = []
    ft = RESULTS / "final_tournament.csv"
    if ft.exists():
        df = pd.read_csv(ft)
        p = df.pivot(index="dealer", columns="opponents", values="mean_rows")
        held = [c for c in p.columns if c.startswith("heldout")]
        r = df[(df.dealer == f"rules_{name}")].set_index("opponents")
        perf = [f"| Average over all {p.shape[1]} opponent line-ups | {p.loc[f'rules_{name}'].mean():.3f} | "
                f"{p.loc['mc_optimizer'].mean():.3f} | {p.loc['greedy'].mean():.3f} |",
                f"| Average over the {len(held)} held-out line-ups (never used in training) | "
                f"{p.loc[f'rules_{name}', held].mean():.3f} | {p.loc['mc_optimizer', held].mean():.3f} | "
                f"{p.loc['greedy', held].mean():.3f} |"]
        regs = (-r.diff_vs_ref)
        perf_regret = (f"Paired regret vs the optimizer ranges from {regs.min():.3f} to {regs.max():.3f} rows per "
                       f"table across the 12 line-ups (95% CIs in `outputs/results/REPORT.md`).")
        n_tables = int(df.n_tables.iloc[0])

    L = [f"# Dealer Rulebook — Chinese Poker (two decks)", "",
         "This is the **final dealer strategy** produced by this project. It is the *Simple* ruleset: "
         f"**{len(rs.recipes)} recipes + {len(rs.lines)} point lines**, distilled from an exhaustive-search + Monte "
         "Carlo optimizer and validated on held-out tables against opponent styles it never trained on.", "",
         "*This file is generated by `python main.py rulebook` from "
         f"`outputs/rules/{name}_rules.json`, the exact ruleset the code runs and tests. Do not edit it by hand.*", ""]
    if perf:
        L += ["## How well it plays", "",
              f"Mean dealer rows won out of 9 on {n_tables:,} fresh test tables:", "",
              "| Opponents | These rules | Full optimizer | Greedy “best hand in back” |", "|---|---|---|---|",
              *perf, "", perf_regret + " These rules never produce a fouled hand.", ""]

    L += ["## 0. Game assumptions", "",
          "- Two standard decks (104 cards), four players (you deal against three opponents), 13 cards each.",
          "- Rows: **front 3 cards, middle 5, back 5**. Legal only if **back ≥ middle ≥ front** in strength "
          + ("(equal rows are allowed)." if not cfg.foul_on_equal else "(rows must be strictly increasing)."),
          "- Each of your 3 rows is compared with the same row of each opponent: 9 comparisons. "
          "**The dealer wins every tie.** Goal: win as many of the 9 as possible.",
          f"- Hand types, weakest → strongest: {type_order}.",
          "- A 3-card front can only be high card, pair or three of a kind (no straights or flushes).",
          "- Two copies of the same card are interchangeable: it never matters which copy goes where.",
          f"- Unconfirmed conventions assumed: five of a kind ranks "
          f"{'above straight flush' if cfg.five_of_a_kind == 'above_straight_flush' else cfg.five_of_a_kind.replace('_', ' ')}; "
          f"A-2-3-4-5 {'is' if cfg.wheel_straight else 'is not'} a straight (its rank is 5); five suited cards "
          f"containing an identical pair {'count as a flush' if cfg.duplicate_suit_flush else 'do not count as a flush'}. "
          "If the competition rules differ, change `config/rules.yaml` and regenerate.", "",
          "## 1. The procedure (every hand)", "",
          f"1. **Build {len(rs.recipes)} candidate arrangements**, one with each recipe {', '.join(letters)} "
          "(Section 2). Only consider legal arrangements, so a candidate can never foul.",
          "2. **Score each candidate** with the point table (Section 3): front points + middle points + back points.",
          "3. **Play the candidate with the most points.** If two are tied, play the one whose recipe letter comes "
          "first.", "",
          "If all candidates come out the same (about 1 hand in 10), just play it. If, inside a recipe, two "
          "different arrangements tie on every step, their rows are equally strong, so either one scores the same.", "",
          "## 2. The recipes", "",
          "“Hand type” means the category only (pair, flush, …). “As strong as possible” means hand type first, then "
          "the rank of the pair/trips, then kickers, exactly as in a normal showdown. Every step only considers "
          "arrangements that keep back ≥ middle ≥ front.", ""]
    for letter, t in zip(letters, rs.recipes):
        L += [f"### Recipe {letter} — {recipe_nickname(t)}  (`{t}`)", ""]
        L += [f"{i + 1}. {s}" for i, s in enumerate(recipe_steps(t))] + [""]
    L += ["In practice: note which hand type each row could reach, settle the rows in the order of steps 1–3, "
          "then place your leftover cards so the rows named in step 4 get the higher pairs and kickers, in that "
          "order.", "",
          "## 3. Point table", "",
          "**Row rank** (2 … 10, J = 11, Q = 12, K = 13, A = 14): for pair, three of a kind, four or five of a kind and "
          "full house, the rank of the pair/trips/quads; for two pair, the higher pair; for straights and straight "
          "flushes, the top card (A-2-3-4-5 = 5); for high card and flush, the highest card.", "",
          "Formulas (points are capped to 0 … 100):", ""]
    for ln in rs.lines:
        L.append(f"- {ROW_TITLE[ln.row]} — {group_name(ln.cats, cfg)}: **{line_formula(ln)}**")
    L += ["", "Ready-made lookup (only ranks that can actually occur for a hand type matter):", "",
          "| Row | Hand type | " + " | ".join(RANK_LABEL[r] for r in range(2, 15)) + " |",
          "|---|---|" + "---|" * 13]
    for ln in rs.lines:
        names = group_name(ln.cats, cfg)
        vals = [str(_points(ln.a, ln.b, r)) for r in range(2, 15)]
        L.append(f"| {ROW_TITLE[ln.row]} | {names} | " + " | ".join(vals) + " |")
    L += ["", "## 4. Worked examples", "",
          "Generated from random hands and checked against the program's own decision.", ""]
    for i, (h, tag) in enumerate(_example_hands(rs)):
        L += [f"### Example {i + 1}{tag}", ""] + _example_md(rs, h, letters)

    L += ["## 5. Cheat sheet", "", "```",
          "FOR EVERY HAND:",
          *[f"  {letter}: {recipe_nickname(t):<38} {t}" for letter, t in zip(letters, rs.recipes)],
          "  Build A, B, C (legal only)  ->  score F + M + B  ->  play highest (tie: earlier letter)",
          "",
          "POINTS  (rank: 2..10, J11 Q12 K13 A14; capped 0..100)"]
    for ln in rs.lines:
        L.append(f"  {ROW_TITLE[ln.row]:<6}  {group_name(ln.cats, cfg):<26}  {line_formula(ln)}")
    L += ["```", "",
          "## 6. Limits — read before relying on it", "",
          "- “Optimal” here means close to an optimizer that assumes a mix of six simulated opponent styles; real "
          "players can differ. It was tested against three styles it never trained on and stayed within about 0.1 "
          "row of the optimizer.",
          "- The point values are a fitted approximation of each row's chance of beating a typical opponent row; "
          "they are a scoring device, not probabilities you should quote.",
          "- If you can handle more bookkeeping, the *Balanced* (15 lines) and *Advanced* (25 lines) rulesets in "
          "`outputs/rules/` follow the same procedure with more recipes and a finer table, and lose less "
          "(see `outputs/results/REPORT.md`).", ""]
    path.write_text("\n".join(L))
    return path
