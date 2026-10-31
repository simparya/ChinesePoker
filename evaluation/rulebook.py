"""Generate DEALER_RULES.md - the final dealer rules: four ways to set the cards plus a short
yes/no question list. No points or arithmetic.

Everything comes from outputs/rules/dealer_rules.json (the flowchart the code
runs and tests) and from the result CSVs in outputs/results/. Every worked
example is re-checked against ``FlowchartRuleSet.choose`` while the file is
written, so the printed rules and the tested rules cannot drift apart.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from agents.rule_distiller import (TEMPLATES, FlowchartRuleSet, flow_features, hand_facts, load_ruleset,
                                   template_layout)
from game.cards import cards_str
from game.deck import deal
from game.hand_ranking import CATEGORY_NAMES, category_values, describe
from game.rules_config import RulesConfig
from .experiments import RESULTS

ROOT = Path(__file__).resolve().parent.parent
LEG = {"F": "weakest leg", "M": "middle leg", "B": "strongest leg"}
LEG_OF = {"weak": "weakest leg", "middle": "middle leg", "strong": "strongest leg"}
RANK_NAME = {r: (str(r) if r <= 10 else {11: "Jack", 12: "Queen", 13: "King", 14: "Ace"}[r]) for r in range(2, 15)}
EXAMPLE_SEED = 9090   # independent of training (5001/5002), test (7001/8001/8002) and legality (6001) seeds
OPPONENT_TEXT = {
    "random": "Random (any legal setup)",
    "greedy": "Puts the best hand in the strongest leg first",
    "balanced": "Keeps all three legs evenly strong",
    "front": "Makes the weakest leg as strong as possible",
    "middle": "Makes the middle leg as strong as possible",
    "mc_opp": "Computer-optimised players",
    "mixed_strong": "Mixed table: three of the stronger styles",
    "mixed_weak": "Mixed table: three of the weaker styles",
    "heldout_noisy": "**New style:** sensible but sloppy",
    "heldout_pairfront": "**New style:** always a pair in the weakest leg",
    "heldout_mcshift": "**New style:** computer player with different beliefs",
    "heldout_mix": "**New style:** a mix of the three new styles",
}


# ----------------------------------------------------------------------------- wording
def kind_name(value: int, cfg: RulesConfig) -> str:
    """Comparable category value (strength >> CAT_SHIFT) -> plain name."""
    inv = np.argsort(category_values(cfg))
    name = CATEGORY_NAMES[int(inv[value])]
    return "No pair" if name == "High card" else name


def way_name(t: str) -> str:
    cats = [k[0] for k in TEMPLATES[t] if k.endswith("c")]
    if cats[0] == "F":
        return f"Weakest leg first, then {LEG[cats[1]].split()[0]}"
    return f"{LEG[cats[0]].split()[0].capitalize()} leg first"


def way_steps(t: str) -> list[str]:
    keys = TEMPLATES[t]
    kinds = [LEG[k[0]] for k in keys if k.endswith("c")]
    fill = [LEG[k[0]] for k in keys if not k.endswith("c")]
    hint = {"weakest leg": " (three of a kind if you can, otherwise a pair)"}
    return [
        f"Make the best kind of hand you can in the **{kinds[0]}**{hint.get(kinds[0], '')}.",
        f"Without making that worse, make the best kind of hand you can in the **{kinds[1]}**"
        f"{hint.get(kinds[1], '')}.",
        f"Without making either of those worse, make the best kind of hand you can in the **{kinds[2]}**"
        f"{hint.get(kinds[2], '')}.",
        f"Now swap cards around, keeping each leg's kind of hand the same, so the **{fill[0]}** gets the "
        f"highest pair and highest cards it can, then the **{fill[1]}**. The **{fill[2]}** gets what is left.",
    ]


def question_text(node: dict, cfg: RulesConfig) -> str:
    f, v = node["feature"], node["value"]
    if f.startswith("m"):
        way, leg, what = f.split(":")
        w = f"Way {int(way[1:]) + 1}"
        if what == "kind":
            return f"Set the cards **{w}**. Is its {LEG_OF[leg]} **{kind_name(v, cfg)} or better**?"
        return (f"Set the cards **{w}**. Is the key card of its weakest leg **{RANK_NAME[v]} or higher**? "
                f"(Key card = the pair's rank if it has a pair, otherwise its highest card.)")
    return {
        "pairs": f"Do you hold at least {v} pairs?",
        "trips": f"Do you hold at least {v} three of a kind?",
        "quads_plus": f"Do you hold four or more of the same rank at least {v} time(s)?",
        "top_pair": f"Is your highest pair {RANK_NAME[v]} or higher?",
        "aces": f"Do you hold at least {v} aces?",
        "flush_suits": f"Do you hold 5 or more cards in at least {v} suits?",
        "straight": "Can you make a straight?",
    }[f]


def short_question(node: dict, cfg: RulesConfig) -> str:
    f, v = node["feature"], node["value"]
    if f.startswith("m"):
        way, leg, what = f.split(":")
        if what == "kind":
            return f"Way {int(way[1:]) + 1}: {LEG_OF[leg]} {kind_name(v, cfg)} or better?"
        return f"Way {int(way[1:]) + 1}: weakest-leg key card {RANK_NAME[v]}+?"
    return question_text(node, cfg)


def _numbering(rs: FlowchartRuleSet) -> dict[int, int]:
    """Question numbers in reading order (depth-first, 'yes' branch first)."""
    order, stack = [], [0]
    while stack:
        i = stack.pop()
        n = rs.nodes[i]
        if "play" in n:
            continue
        order.append(i)
        stack += [n["no"], n["yes"]]
    return {node: q + 1 for q, node in enumerate(order)}


def _target(rs, i, num) -> str:
    n = rs.nodes[i]
    return f"**play Way {n['play'] + 1}**" if "play" in n else f"go to Q{num[i]}"


def _mermaid(rs: FlowchartRuleSet, num) -> list[str]:
    L = ["```mermaid", "flowchart TD"]
    for i, n in enumerate(rs.nodes):
        if "play" in n:
            L.append(f'  N{i}(["Play Way {n["play"] + 1}"])')
        else:
            L.append(f'  N{i}{{"Q{num[i]}: {short_question(n, rs.cfg)}"}}')
    for i, n in enumerate(rs.nodes):
        if "play" not in n:
            L += [f"  N{i} -->|Yes| N{n['yes']}", f"  N{i} -->|No| N{n['no']}"]
    return L + ["```"]


def _desc(strength: int, cfg: RulesConfig) -> str:
    return describe(int(strength), cfg).replace("High card", "No pair")


# ----------------------------------------------------------------------------- examples
def _trace(rs: FlowchartRuleSet, ls):
    idx = [template_layout(ls, t) for t in rs.methods]
    feats = dict(zip(rs.feature_names, flow_features(ls.strengths(np.array(idx)), hand_facts(ls.hand))))
    path, i = [], 0
    while "play" not in rs.nodes[i]:
        n = rs.nodes[i]
        ans = feats[n["feature"]] >= n["value"]
        path.append((i, ans))
        i = n["yes"] if ans else n["no"]
    return idx, path, rs.nodes[i]["play"]


def _examples(rs: FlowchartRuleSet, k: int = 4):
    """Hands that end at different answers, so each example shows a different path."""
    rng = np.random.default_rng(EXAMPLE_SEED)
    seen, out = set(), []
    for _ in range(4000):
        h = deal(rng, num_players=1)[0]
        ls = rs.searcher.search(h)
        idx, path, play = _trace(rs, ls)
        if play in seen or len(path) < 2:
            continue
        seen.add(play)
        out.append(h)
        if len(out) >= k:
            break
    return out


def _example_md(rs: FlowchartRuleSet, hand, num) -> list[str]:
    cfg = rs.cfg
    ls = rs.searcher.search(hand)
    idx, path, play = _trace(rs, ls)
    assert idx[play] == rs.choose(ls), "rulebook example disagrees with the executed rules"
    L = [f"Your cards: `{cards_str(ls.hand)}`", ""]
    for i, ans in path:
        n = rs.nodes[i]
        if n["feature"].startswith("m"):
            w = int(n["feature"].split(":")[0][1:])
            lay = ls.layout(idx[w])
            leg = n["feature"].split(":")[1]
            row = {"weak": lay.front, "middle": lay.middle, "strong": lay.back}[leg]
            seen = f" Way {w + 1} puts `{cards_str(row)}` ({_desc(rs.searcher.ev.eval_row(row), cfg)}) there."
        else:
            seen = ""
        L.append(f"- **Q{num[i]}** {short_question(n, cfg)}{seen} → **{'Yes' if ans else 'No'}**")
    lay = ls.layout(idx[play])
    ev = rs.searcher.ev
    L += ["", f"**Play Way {play + 1}:**", "",
          "| Leg | Cards | Kind of hand |", "|---|---|---|",
          f"| Strongest leg | {cards_str(lay.back)} | {_desc(ev.eval_row(lay.back), cfg)} |",
          f"| Middle leg | {cards_str(lay.middle)} | {_desc(ev.eval_row(lay.middle), cfg)} |",
          f"| Weakest leg | {cards_str(lay.front)} | {_desc(ev.eval_row(lay.front), cfg)} |", ""]
    return L


# ----------------------------------------------------------------------------- evidence
def _evidence(rs: FlowchartRuleSet) -> list[str]:
    ft = RESULTS / "dealer_tournament.csv"
    if not ft.exists():
        return ["*(Run `python main.py dealer-rules` to produce the test results.)*", ""]
    meta = json.loads((RESULTS / "dealer_tournament.meta.json").read_text())
    df = pd.read_csv(ft)
    p = df.pivot(index="dealer", columns="opponents", values="mean_rows")
    held = [c for c in p.columns if c.startswith("heldout")]
    allm, heldm = p.mean(axis=1), p[held].mean(axis=1)
    sel = json.loads((RESULTS / "flowchart_selection.json").read_text()) if (
        RESULTS / "flowchart_selection.json").exists() else {}
    leg = pd.read_csv(RESULTS / "dealer_legality.csv") if (RESULTS / "dealer_legality.csv").exists() else None
    L = ["## Why you can trust these rules", "",
         "### How they were made", "",
         "1. **A computer found the best possible setup for each hand.** For a dealer's 13 cards there are "
         "72,072 ways to split them into the three legs. The computer checked every one, threw out the ones that "
         "break the order rule, and dealt thousands of possible opponent hands to see which setup wins the most "
         "legs on average. This computer dealer is the benchmark.",
         f"2. **The rules were learned from {sel.get('train_hands', 12000):,} hands** that the computer had solved. "
         f"The learning was only allowed to use a few fixed ways of setting the cards and yes/no questions a "
         f"dealer can answer by looking at the cards, so the result stays easy to follow.",
         f"3. **The size of the rule list was chosen on {sel.get('val_hands', 4000):,} different hands.** More "
         "questions only help a little, so the list was kept short.",
         f"4. **The final rules were tested on {meta['n_tables']:,} brand-new deals** (4 players each) that were "
         "never used to make or choose them. They were tested against 12 different opponent styles. Four of those "
         "styles were **never seen while the rules were made**, to check that the rules still work against "
         "players who behave differently. (An earlier draft was compared on a separate set of deals; the final "
         "rules were then chosen on the practice hands only and tested here.)", "",
         "### Results: legs won by the dealer out of 9, on the new deals", "",
         "| Dealer strategy | All 12 opponent styles | The 4 never-seen styles |", "|---|---|---|"]
    rows = [("Computer checking every setup (benchmark)", "mc_optimizer"),
            ("**These rules**", "rules_dealer"),
            ("Points-chart version (needs adding up)", "rules_simple"),
            ("Older if-then rules (harder to read)", "rules_ifthen"),
            ("Keep all legs even (simple habit)", "balanced"),
            ("Always put the best hand in the strongest leg", "greedy"),
            ("Random legal setup", "random")]
    for label, key in rows:
        if key in allm:
            L.append(f"| {label} | {allm[key]:.2f} | {heldm[key]:.2f} |")
    gap_all = allm["mc_optimizer"] - allm["rules_dealer"]
    gain = allm["rules_dealer"] - allm["greedy"]
    L += ["", f"In plain terms: these rules win about **{allm['rules_dealer']:.1f} of the 9 legs** per deal. That is "
          f"only **{gap_all:.2f} legs per deal less than the computer** that checks every setup, and "
          f"**{gain:.1f} legs per deal more** than always putting your best hand in the strongest leg.", ""]
    if leg is not None:
        L += [f"**They never broke the order rule** in {int(leg.hands.iloc[0]):,} test hands, including 20,000 hands "
              "full of identical cards.", ""]
    r = df[df.dealer == "rules_dealer"].set_index("opponents")
    m = df[df.dealer == "mc_optimizer"].set_index("opponents")
    L += ["### Against each opponent style", "",
          "“Behind the computer” is how many fewer legs per deal these rules win than the benchmark, with the range "
          "it falls in 95 times out of 100 (both were played on exactly the same deals).", "",
          "| Opponents | These rules | Computer | Behind the computer |", "|---|---|---|---|"]
    for o in OPPONENT_TEXT:
        if o in r.index:
            L.append(f"| {OPPONENT_TEXT[o]} | {r.mean_rows[o]:.2f} | {m.mean_rows[o]:.2f} | "
                     f"{-r.diff_vs_ref[o]:.2f} (between {-r.diff_hi[o]:.2f} and {-r.diff_lo[o]:.2f}) |")
    worst = (-r.diff_vs_ref).idxmax()
    L += ["", f"The rules give up the most against **{OPPONENT_TEXT[worst].replace('**', '').lower()}** "
          f"({-r.diff_vs_ref[worst]:.2f} legs per deal) and the least against "
          f"**{OPPONENT_TEXT[(-r.diff_vs_ref).idxmin()].replace('**', '').lower()}**.", ""]

    L += ["### Other things the testing showed", ""]
    b = RESULTS / "experiment_b_budget.csv"
    if b.exists():
        b = pd.read_csv(b)
        bmc = b[b.dealer.str.match(r"mc_\d+$")]
        L.append(f"- **Thinking harder stops helping quickly.** The computer dealer did just as well looking at 500 "
                 f"possible opponent hands as at 20,000 (difference at most {bmc.diff_vs_ref.abs().max():.3f} legs). "
                 f"So the benchmark is not being held back by computer time.")
    c = RESULTS / "experiment_c_robustness.csv"
    if c.exists():
        c = pd.read_csv(c).pivot(index="dealer", columns="opponents", values="mean_rows")
        L.append(f"- **Don't assume everyone plays the same way.** A computer dealer that assumed all opponents play "
                 f"randomly won {c.loc['mc_assume_random', 'random']:.2f} legs against random players, but only "
                 f"{c.loc['mc_assume_random', 'mc_opp']:.2f} against strong players. One that assumed a mix of styles "
                 f"won {c.loc['mc_uniform_mix', 'mc_opp']:.2f} against strong players. These rules were built "
                 f"assuming a mix of styles.")
    d = RESULTS / "experiment_d_adaptation.csv"
    if d.exists():
        d = pd.read_csv(d)
        a = d[d.dealer == "adaptive_full_hand"]
        L.append(f"- **Watching your opponents can add more.** When the computer dealer learned each opponent's "
                 f"habits from the cards they showed, it won up to {a.diff_vs_fixed.max():.2f} "
                 f"more legs per deal. These rules are fixed and do not do this, so an experienced dealer who reads "
                 f"the table may do even better.")
    sw = RESULTS / "flowchart_sweep.csv"
    if sw.exists():
        sw = pd.read_csv(sw)
        one = sw[sw.model.str.startswith("always")].sort_values("val_regret").iloc[0]
        t = one.model.split()[-1]
        which = f"Way {rs.methods.index(t) + 1}" if t in rs.methods else "the best single way"
        L.append(f"- **The questions matter.** On the practice hands, always playing one single way "
                 f"(the best one, {which}) fell {one.val_regret:.2f} legs per deal short of the computer. The "
                 f"{rs.n_questions} questions cut that to {sel.get('val_regret', float('nan')):.2f}.")
    return L + [""]


# ----------------------------------------------------------------------------- the file
def write_rulebook(cfg: RulesConfig, name: str = "dealer", path: Path = ROOT / "DEALER_RULES.md") -> Path:
    rs = load_ruleset(cfg, name)
    if not isinstance(rs, FlowchartRuleSet):
        raise TypeError("the rulebook generator expects the flowchart ruleset")
    num = _numbering(rs)
    kinds = ", ".join(kind_name(v, cfg) for v in range(10))
    L = ["# Dealer Rules: How to Set Your 13 Cards", "",
         "These rules tell the dealer how to place 13 cards into three legs to **win as many legs as possible** "
         "against the other players. They need no counting or points: you set the cards one of four ways, and "
         f"{rs.n_questions} yes/no questions tell you which way to play. Evidence that they work is at the end.", "",
         "## The basics", "",
         "- You have three legs: the **strongest leg** (5 cards), the **middle leg** (5 cards) and the **weakest leg** "
         "(3 cards).",
         "- They must go strongest to weakest: the strongest leg must be at least as good as the middle leg, and the "
         "middle leg at least as good as the weakest leg. Equal is fine.",
         "- Each of your legs is compared with the same leg of each opponent. With three opponents that is 9 legs. "
         "**The dealer wins ties.** The aim is to win as many of the 9 as you can.",
         f"- Kinds of hands, weakest to strongest: {kinds}. The weakest leg has only 3 cards, so it can only be "
         "no pair, a pair or three of a kind.",
         "- With two decks you may hold two identical cards. Treat them as the same card. In the examples **T means "
         "10**, and the small ¹ or ² only shows which deck a card came from.", "",
         "## Step 1 — The four ways to set your cards", "",
         "Each way is a short recipe. Follow the steps in order, and always keep the legs strongest to weakest. "
         "You only need to set up a way when a question in Step 2 asks about it.", ""]
    for k, t in enumerate(rs.methods):
        L += [f"### Way {k + 1} — {way_name(t)}", ""] + [f"{i + 1}. {s}" for i, s in enumerate(way_steps(t))] + [""]
    L += ["Often two or more ways end up with the same cards. That is normal.", "",
          "Keeping the legs in order always comes first. That is why the weakest leg sometimes cannot take your "
          "highest pair: if the middle leg could not beat it, the hand would be out of order.", "",
          "## Step 2 — Answer the questions", "",
          "Start at **Q1** and follow the arrows until you reach **play Way …**. Then play that setup.", ""]
    for i in sorted(num, key=num.get):
        n = rs.nodes[i]
        L.append(f"**Q{num[i]}.** {question_text(n, cfg)}  ")
        L.append(f"  Yes → {_target(rs, n['yes'], num)}. No → {_target(rs, n['no'], num)}.")
        L.append("")
    L += ["The same questions as a diagram:", ""] + _mermaid(rs, num) + [""]
    L += ["## Examples", "", "Real hands, followed through the questions. Each one was checked against the program.", ""]
    for j, h in enumerate(_examples(rs)):
        L += [f"### Example {j + 1}", ""] + _example_md(rs, h, num)
    L += _evidence(rs)
    L += ["## Things to know", "",
          "- These rules assume: equal legs are allowed, five of a kind beats a straight flush, A-2-3-4-5 is a "
          "straight, and five cards of one suit count as a flush even if two are identical. If the competition says "
          "otherwise, the rules must be rebuilt.",
          "- The opponents in testing were computer players with many different styles, including four the rules "
          "never saw. Real people may still play differently.", "",
          "## For programmers", "",
          f"Generated by `python main.py dealer-rules` (learn, test, write) or `python main.py rulebook` (write only) "
          f"from `outputs/rules/{name}_rules.json`, the exact rules the code runs. Ways 1–4 are "
          f"`{'`, `'.join(rs.methods)}` in `agents/rule_distiller.py` (`template_layout`); the questions are "
          f"`FlowchartRuleSet` nodes. Test results: `outputs/results/dealer_tournament.csv`, "
          f"`dealer_legality.csv`, `flowchart_sweep.csv`. The points-chart and other versions are in `outputs/rules/`.",
          ""]
    path.write_text("\n".join(L))
    return path
