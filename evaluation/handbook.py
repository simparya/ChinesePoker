"""Generate DEALER_HANDBOOK.md - the step-by-step combination handbook for a human dealer.

Content comes from outputs/rules/playbook_rules.json (the playbook the code runs
and tests) and from the result CSVs. Every worked example is checked against
``PlaybookRuleSet.choose_explained`` while the file is written.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from agents.playbook import load_playbook, situation_key
from agents.rule_distiller import TEMPLATES
from game.cards import cards_str
from game.deck import deal
from game.hand_ranking import CATEGORY_NAMES, category_values, describe
from game.rules_config import RulesConfig
from .experiments import RESULTS
from .rulebook import OPPONENT_TEXT

ROOT = Path(__file__).resolve().parent.parent
LEG = {"F": "weakest leg", "M": "middle leg", "B": "strongest leg"}
EXAMPLE_SEED = 9191
GROUP_WORD = {5: "five of a kind", 4: "four of a kind", 3: "three of a kind"}
ORD = ["highest", "2nd", "3rd", "4th", "5th", "6th"]


# ----------------------------------------------------------------------------- wording
def kind(v: int, cfg: RulesConfig) -> str:
    name = CATEGORY_NAMES[int(np.argsort(category_values(cfg))[v])]
    return "No pair" if name == "High card" else name


def group_labels(sizes: list[int]) -> list[str]:
    """Names for the hand's groups, in playbook order (bigger groups first, higher rank first)."""
    labels = []
    n_pairs = sizes.count(2)
    pair_i = 0
    by_size = defaultdict(int)
    for s in sizes:
        if s >= 3:
            same = sizes.count(s)
            word = GROUP_WORD.get(s, f"{s} of a kind")
            labels.append(f"your {word}" if same == 1 else
                          f"your {'higher' if by_size[s] == 0 else 'lower'} {word}" if same == 2 else
                          f"your {ORD[by_size[s]]} {word}")
            by_size[s] += 1
        else:
            if n_pairs == 1:
                labels.append("your pair")
            elif n_pairs == 2:
                labels.append("your higher pair" if pair_i == 0 else "your lower pair")
            else:
                labels.append("your lowest pair" if pair_i == n_pairs - 1 else f"your {ORD[pair_i]} pair")
            pair_i += 1
    return labels


def situation_text(key: str) -> str:
    shape, f, s = key.split("|")
    sizes = [] if shape == "0" else [int(x) for x in shape.split("-")]
    parts = []
    for size in sorted(set(sizes), reverse=True):
        n = sizes.count(size)
        if size >= 3:
            w = GROUP_WORD.get(size, f"{size} of a kind")
            parts.append(w if n == 1 else f"{n} × {w}")
        else:
            parts.append("1 pair" if n == 1 else f"{n} pairs")
    text = " + ".join(parts) if parts else "No pairs at all"
    extra = []
    if f == "f1":
        extra.append("you can make a flush")
    elif f == "f2":
        extra.append("you can make two flushes")
    elif f == "f0":
        extra.append("no flush")
    if s == "s1":
        extra.append("you can make a straight")
    elif s == "s0":
        extra.append("no straight")
    return text + (" — " + ", ".join(extra) if extra else "")


def plan_text(pattern: list[int], key: str, cfg: RulesConfig) -> list[str]:
    shape = key.split("|")[0]
    sizes = [] if shape == "0" else [int(x) for x in shape.split("-")]
    labels = group_labels(sizes)
    G = len(sizes)
    kinds = pattern[:3]
    kept = [pattern[3 + leg * G: 3 + (leg + 1) * G] for leg in range(3)]
    used = set()
    lines = []
    for leg_i, leg in ((2, "Strongest leg"), (1, "Middle leg"), (0, "Weakest leg")):
        k = kind(kinds[leg_i], cfg)
        groups = [g for g in range(G) if kept[leg_i][g]]
        used.update(groups)
        bits = []
        for n_in_leg, g in enumerate(groups):
            need = {"Three of a kind": 3, "Four of a kind": 4, "Five of a kind": 5,
                    "Full house": 3 if n_in_leg == 0 else 2}.get(k, 2)
            lab = labels[g] if sizes[g] <= need else f"{need} cards of {labels[g]}"
            bits.append(lab)
        lines.append(f"**{leg}: {k}**" + (f" — {' + '.join(bits)}" if bits else ""))
    broken = [labels[g] for g in range(G) if g not in used]
    if broken:
        lines.append("Break up " + " and ".join(broken) + " (use those cards as single cards).")
    return lines


def build_order_name(t: str) -> str:
    cats = [k[0] for k in TEMPLATES[t] if k.endswith("c")]
    return " → ".join(LEG[c].split()[0].capitalize() for c in cats)


def build_order_steps(t: str) -> list[str]:
    keys = TEMPLATES[t]
    kinds = [LEG[k[0]] for k in keys if k.endswith("c")]
    fill = [LEG[k[0]] for k in keys if not k.endswith("c")]
    return [f"Make the best hand you can in the **{kinds[0]}**.",
            f"With what is left, make the best hand you can in the **{kinds[1]}** (without spoiling step 1).",
            f"Then make the best hand you can in the **{kinds[2]}** (without spoiling steps 1–2).",
            f"Swap cards so the **{fill[0]}** gets the highest pair and highest cards possible, then the "
            f"**{fill[1]}**. The **{fill[2]}** keeps what is left. Never change any leg's kind of hand."]


# ----------------------------------------------------------------------------- tables of situations
SECTIONS = [("A", "Four (or five) of a kind", lambda s: max(s, default=0) >= 4),
            ("B", "Three of a kind", lambda s: max(s, default=0) == 3),
            ("C", "Pairs only", lambda s: max(s, default=0) == 2),
            ("D", "No pairs", lambda s: not s)]


def _resolved_lines(pb, keys):
    """Every situation seen in the data, resolved to the playbook line that would be used."""
    out = {}
    for k in sorted(set(keys)):
        line, entry = pb.lookup(k)
        out[k] = (line, entry)
    return out


def _merge(resolved):
    """One row per situation; a shape whose flush/straight variants all use the same plans gets one row.
    Returns (row key, entry, representative situation key)."""
    by_shape = defaultdict(list)
    for k, (line, entry) in resolved.items():
        by_shape[k.split("|")[0]].append((k, entry))
    rows = []
    for shape, items in by_shape.items():
        sigs = {json.dumps(e["plans"]) + e["otherwise"] for _, e in items}
        if len(sigs) == 1:
            rows.append((f"{shape}|f*|s*", items[0][1], items[0][0]))
        else:
            rows += [(k, e, k) for k, e in items]
    return rows


def _shape_sort(key):
    if key == "*":
        return ([99] * 6, 9, key)
    shape = key.split("|")[0]
    sizes = [] if shape == "0" else [int(x) for x in shape.split("-")]
    return ([-s for s in sizes] + [0] * 6, key.count("*"), key)


# ----------------------------------------------------------------------------- typical results
def _typical_worker(args):
    cfg, hands = args
    from agents.playbook import best_layout_per_pattern, layout_patterns
    pb = load_playbook(cfg)
    out = []
    for h in hands:
        ls = pb.searcher.search(h)
        idx, line, j = pb.choose_explained(ls)
        li, P = layout_patterns(ls)
        out.append((line, j, tuple(P[np.flatnonzero(li == idx)[0]].tolist())))
    return out


def typical_results(cfg, n: int = 9000, workers: int = 9):
    """Most common combination pattern each situation line ends up with (counted on random hands)."""
    from multiprocessing import get_context
    rng = np.random.default_rng(EXAMPLE_SEED + 2)
    hands = np.stack([deal(rng, num_players=1)[0] for _ in range(n)])
    with get_context("fork").Pool(workers) as mp:
        res = [r for rr in mp.map(_typical_worker, [(cfg, c) for c in np.array_split(hands, workers * 2)]) for r in rr]
    out = defaultdict(lambda: defaultdict(int))
    for line, j, pat in res:
        if j == -1:
            out[line][pat] += 1
    return {k: (sorted(v.items(), key=lambda kv: -kv[1])[:2], sum(v.values())) for k, v in out.items() if k != "*"}


# ----------------------------------------------------------------------------- examples
def _examples(pb, k=4):
    rng = np.random.default_rng(EXAMPLE_SEED)
    want = {0: None, 1: None, -1: None}
    out = []
    for _ in range(5000):
        h = deal(rng, num_players=1)[0]
        ls = pb.searcher.search(h)
        idx, line, j = pb.choose_explained(ls)
        if j in want and want[j] is None:
            want[j] = h
            out.append(h)
        if all(v is not None for v in want.values()):
            break
    return out


def _example_md(pb, hand, cfg):
    ls = pb.searcher.search(hand)
    idx, line, j = pb.choose_explained(ls)
    assert idx == pb.choose(ls)
    entry = pb.entries[line]
    key = situation_key(ls.hand)
    ev = pb.searcher.ev
    steps = [f"**Step 2:** this is *{situation_text(key)}*."]
    if entry["plans"]:
        if j == 0:
            steps.append("**Step 3:** Plan A can be made → play it, then place leftover cards (Step 6).")
        else:
            steps.append("**Step 3:** Plan A cannot be made with these cards.")
            if len(entry["plans"]) > 1:
                steps.append("**Step 4:** Plan B " + ("can be made → play it, then place leftover cards (Step 6)."
                                                     if j == 1 else "cannot be made either."))
    if j == -1:
        steps.append(f"**Step 5:** use build order **{build_order_name(entry['otherwise'])}**.")
    L = [f"Your cards: `{cards_str(ls.hand)}`", ""] + [f"{i + 1}. {t}" for i, t in enumerate(steps)]
    lay = ls.layout(idx)
    L += ["", "| Leg | Cards | Kind of hand |", "|---|---|---|"]
    for name, row in (("Strongest leg", lay.back), ("Middle leg", lay.middle), ("Weakest leg", lay.front)):
        L.append(f"| {name} | {cards_str(row)} | {describe(ev.eval_row(row), cfg).replace('High card', 'No pair')} |")
    return L + [""]


# ----------------------------------------------------------------------------- evidence
def _evidence(pb) -> list[str]:
    path = RESULTS / "handbook_tournament.csv"
    if not path.exists():
        return ["*(Run `python main.py handbook` to produce the test results.)*", ""]
    meta = json.loads((RESULTS / "handbook_tournament.meta.json").read_text())
    df = pd.read_csv(path)
    p = df.pivot(index="dealer", columns="opponents", values="mean_rows")
    held = [c for c in p.columns if c.startswith("heldout")]
    allm, heldm = p.mean(axis=1), p[held].mean(axis=1)
    sel = pb.meta
    L = ["## Why you can trust this handbook", "",
         "### How it was made", "",
         "1. **A computer found the best setup for every hand.** It checked all 72,072 ways to split 13 cards into "
         "the three legs, removed the ones that break the order rule, and played each against thousands of possible "
         "opponent hands to see which wins the most legs.",
         f"2. **It did this for {sel.get('train_hands', 40000):,} practice hands.** For each situation it then "
         "picked the combinations (Plan A, Plan B) and the build order that won the most legs on average. A plan "
         "is only listed if it beats simply using the build order.",
         f"3. **It was checked on {sel.get('val_hands', 10000):,} different hands** before being frozen.",
         f"4. **It was then tested on {meta['n_tables']:,} brand-new deals** against 12 opponent styles, four of "
         "which were never seen while the handbook was made.", "",
         "### Results: legs won by the dealer out of 9, on the brand-new deals", "",
         "| Dealer strategy | All 12 opponent styles | The 4 never-seen styles |", "|---|---|---|"]
    for label, key in [("Computer checking every setup (the benchmark)", "mc_optimizer"),
                       ("**This handbook**", "rules_handbook"),
                       ("Question-flowchart version (DEALER_RULES.md)", "rules_dealer"),
                       ("Points-chart version", "rules_simple"),
                       ("Keep all legs even", "balanced"),
                       ("Always put the best hand in the strongest leg", "greedy"),
                       ("Random legal setup", "random")]:
        if key in allm:
            L.append(f"| {label} | {allm[key]:.2f} | {heldm[key]:.2f} |")
    gap = allm["mc_optimizer"] - allm["rules_handbook"]
    L += ["", f"Following the handbook wins about **{allm['rules_handbook']:.1f} of 9 legs** per deal: "
          f"**{gap:.2f} legs less than the computer**, and **{allm['rules_handbook'] - allm['greedy']:.1f} legs more** "
          "than always putting your best hand in the strongest leg.", ""]
    leg = RESULTS / "handbook_legality.csv"
    if leg.exists():
        n = int(pd.read_csv(leg).hands.iloc[0])
        L += [f"**It never broke the order rule** in {n:,} test hands, including 20,000 hands full of identical "
              "cards.", ""]
    lines = RESULTS / "handbook_lines_test.csv"
    if lines.exists():
        t = pd.read_csv(lines)
        a, b, o = (t[c].mul(t.share).sum() for c in ("plan_A", "plan_B", "otherwise"))
        L += [f"On the test deals, Plan A was used for {a:.0%} of hands, Plan B for {b:.0%}, and the build order "
              f"for {o:.0%}.", ""]
    r = df[df.dealer == "rules_handbook"].set_index("opponents")
    m = df[df.dealer == "mc_optimizer"].set_index("opponents")
    L += ["### Against each opponent style", "",
          "“Behind” = how many fewer legs per deal than the computer, on exactly the same deals, with the range it "
          "falls in 95 times out of 100.", "",
          "| Opponents | Handbook | Computer | Behind |", "|---|---|---|---|"]
    for o in OPPONENT_TEXT:
        if o in r.index:
            L.append(f"| {OPPONENT_TEXT[o]} | {r.mean_rows[o]:.2f} | {m.mean_rows[o]:.2f} | "
                     f"{-r.diff_vs_ref[o]:.2f} ({-r.diff_hi[o]:.2f} to {-r.diff_lo[o]:.2f}) |")
    return L + [""]


# ----------------------------------------------------------------------------- the file
def write_handbook(cfg: RulesConfig, path: Path = ROOT / "DEALER_HANDBOOK.md") -> Path:
    pb = load_playbook(cfg)
    rng = np.random.default_rng(EXAMPLE_SEED + 1)
    keys = [situation_key(deal(rng, num_players=1)[0]) for _ in range(30_000)]
    freq = pd.Series(keys).value_counts(normalize=True)
    resolved = _resolved_lines(pb, keys)
    by_line = defaultdict(list)
    for k, (line, _) in resolved.items():
        by_line[line].append(k)
    line_share = {line: float(sum(freq[k] for k in ks)) for line, ks in by_line.items()}
    specific = defaultdict(int)          # shapes that also have more specific lines
    for line in by_line:
        specific[line.split("|")[0]] += 1
    merged = sorted([(line, pb.entries[line], ks[0]) for line, ks in by_line.items()],
                    key=lambda r: _shape_sort(r[0]))
    share = lambda line: line_share.get(line, 0.0)
    orders = sorted({e["otherwise"] for e in pb.entries.values()}, key=list(TEMPLATES).index)
    typical = typical_results(cfg)
    kinds_order = ", ".join(kind(v, cfg) for v in range(10))

    L = ["# Dealer Handbook: Which Combinations to Make", "",
         "This handbook tells the dealer exactly which poker combinations to put in each leg, for every kind of "
         "hand. Follow the steps in order: each step leads to the next. Proof that it works is at the end.", "",
         "## Before you start", "",
         "- You have three legs: the **strongest leg** (5 cards), the **middle leg** (5 cards) and the **weakest "
         "leg** (3 cards).",
         "- The legs must go strongest to weakest. Equal is fine. If they are out of order you lose.",
         "- Each leg plays the same leg of each opponent, so 9 legs in total. **The dealer wins ties.**",
         f"- Combinations from weakest to strongest: {kinds_order}. The weakest leg can only be no pair, a pair or "
         "three of a kind.",
         "- With two decks you can hold two identical cards. Treat them as the same card. **T means 10**; the "
         "small ¹/² only shows which deck a card came from.", "",
         "---", "",
         "## Step 1 — Look at your cards", "",
         "Sort your 13 cards and write down:", "",
         "1. Any **four of a kind** or **three of a kind**.",
         "2. Your **pairs**, from highest to lowest: your *highest pair*, your *2nd pair*, your *3rd pair*… "
         "(with two pairs: your *higher* and *lower* pair).",
         "3. Whether you can make a **flush** (5 or more cards of one suit) or a **straight** (5 ranks in a row).", "",
         "Go to Step 2.", "",
         "## Step 2 — Find your situation", "",
         "- Do you have four (or five) of a kind? → look it up in **Table A**.",
         "- Otherwise, do you have three of a kind? → **Table B**.",
         "- Otherwise, do you have at least one pair? → **Table C**.",
         f"- Otherwise (no pair at all; this almost never happens with two decks) → use build order "
         f"**{build_order_name(pb.entries['*']['otherwise'])}** from Step 5.", "",
         "Find the row that matches your cards. Then go to Step 3.", "",
         "## Step 3 — Try Plan A", "",
         "Try to make exactly what Plan A lists: the named combination in each leg, using the named pairs. "
         "If you can (with the legs still strongest to weakest), play it and go to **Step 6**. "
         "If your cards cannot make it, go to Step 4. (If the row has no Plan A, go straight to Step 5.)", "",
         "## Step 4 — Try Plan B", "",
         "Same as Step 3 with Plan B. If you can make it, play it and go to **Step 6**. If not, go to Step 5.", "",
         "## Step 5 — Use the build order", "",
         "Each row names one build order. Follow its four steps (below), then go to **Step 7**.", ""]
    for t in orders:
        L += [f"**Build order {build_order_name(t)}**", ""] + [f"{i + 1}. {s}" for i, s in
                                                               enumerate(build_order_steps(t))] + [""]
    L += ["## Step 6 — Place your leftover cards", "",
          "After making Plan A or B, some single cards are left. Put your **highest leftover cards in the weakest "
          "leg** first, then the middle leg; the strongest leg gets the rest. Do not change any leg's combination.", "",
          "## Step 7 — Final check", "",
          "Strongest leg ≥ middle leg ≥ weakest leg? Then play. (Following the steps always passes this check.)", "",
          "---", ""]
    for code, title, test in SECTIONS:
        rows = [r for r in merged if r[0] != "*" and test([] if r[0].split("|")[0] == "0"
                                                          else [int(x) for x in r[0].split("|")[0].split("-")])]
        rows += [("*", pb.entries["*"], None)] if any(
            line == "*" and test([] if k.split("|")[0] == "0" else [int(x) for x in k.split("|")[0].split("-")])
            for k, (line, _) in resolved.items()) else []
        if not rows:
            continue
        L += [f"## Table {code} — {title}", ""]
        other = [r for r in rows if r[0] == "*"]
        rows = [r for r in rows if r[0] != "*"]
        for k, e, rep in rows:
            title_txt = situation_text(k)
            if "*" in k and specific[k.split("|")[0]] > 1:
                title_txt += " — any case not listed above"
            L += [f"### {title_txt}", f"*About {share(k):.1%} of hands.*", ""]
            for n, p in zip(("Plan A", "Plan B"), e["plans"]):
                L += [f"- **{n}:**"] + [f"  - {t}" for t in plan_text(p, k, cfg)]
            L.append(f"- **Otherwise:** build order **{build_order_name(e['otherwise'])}**.")
            t = typical.get(pb.lookup(rep)[0])
            if t and t[1] >= 8:
                (p1, c1), *rest = t[0]
                L += [f"  - This usually ends up as ({c1 / t[1]:.0%} of these hands):"] + [
                    f"    - {x}" for x in plan_text(list(p1), k, cfg)]
                if rest and c1 / t[1] < 0.6:
                    p2, c2 = rest[0]
                    L += [f"  - or else ({c2 / t[1]:.0%}):"] + [f"    - {x}" for x in plan_text(list(p2), k, cfg)]
            L.append("")
        if other:
            star = pb.entries.get("*", {"otherwise": "McBcFc|FMB"})
            rare = sum(freq[k] for k, (line, _) in resolved.items() if line == "*" and test(
                [] if k.split("|")[0] == "0" else [int(x) for x in k.split("|")[0].split("-")]))
            L += [f"### Any other hand in Table {code}",
                  f"*Rare: about {rare:.1%} of hands in total.*", "",
                  f"- Use build order **{build_order_name(star['otherwise'])}**.", ""]
    L += ["---", "", "## Examples", "", "Each one was checked against the program.", ""]
    for i, h in enumerate(_examples(pb)):
        L += [f"### Example {i + 1}", ""] + _example_md(pb, h, cfg)
    L += _evidence(pb)
    L += ["## Things to know", "",
          "- Assumed rules: equal legs are allowed, five of a kind beats a straight flush, A-2-3-4-5 is a straight, "
          "and five cards of one suit are a flush even if two are identical. If your competition differs, the "
          "handbook must be rebuilt.",
          "- The test opponents were computer players with 12 different styles. Real people may still differ.", "",
          "## For programmers", "",
          "Generated by `python main.py handbook` from `outputs/rules/playbook_rules.json` (the exact playbook the "
          "code runs; `agents/playbook.py`). Results: `outputs/results/handbook_tournament.csv`, "
          "`handbook_legality.csv`, `handbook_lines_test.csv`.", ""]
    path.write_text("\n".join(L))
    return path
