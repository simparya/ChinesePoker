"""Interactive Chinese Poker: you + two simulated players vs the AI dealer.

    streamlit run app.py

Hidden information: all four hands are dealt into server-side session state, but
only your 13 cards are rendered. AI arrangements are computed *after* you submit.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import streamlit as st

from agents.exhaustive_searcher import ExhaustiveSearcher
from agents.monte_carlo_optimizer import MonteCarloOptimizer
from agents.opponent_simulator import PolicyFactory
from agents.rule_distiller import RULES_DIR, load_ruleset
from game.cards import card_str, rank_of, suit_of
from game.deck import deal, validate_physical
from game.hand_ranking import describe
from game.layout import Layout
from game.rules_config import load_rules
from game.scoring import ROW_NAMES

LOG = Path(os.environ.get("CP_HUMAN_LOG", Path(__file__).resolve().parent / "outputs" / "results" / "human_games.jsonl"))
ROWS = ["—", "Front", "Middle", "Back"]
SIZES = {"Front": 3, "Middle": 5, "Back": 5}
DIFFICULTY = {"Easy (random legal)": "random", "Medium (balanced heuristic)": "balanced",
              "Hard (distilled ruleset)": "rules", "Expert (exhaustive + Monte Carlo)": "mc"}
OPP_CHOICES = ["balanced", "mc_opp", "greedy", "random", "front", "middle", "noisy_balanced", "pair_front"]

st.set_page_config(page_title="Chinese Poker vs AI Dealer", layout="wide")


@st.cache_resource(show_spinner="Loading engine and opponent pools (first run builds them, ~1 min)…")
def engine():
    cfg = load_rules()
    factory = PolicyFactory(cfg, verbose=False)
    for p in ("random", "greedy", "balanced", "front", "middle", "mc_opp"):
        factory.pool(p)
    opt = MonteCarloOptimizer(cfg, factory, budget=8000)
    rulesets = {n: load_ruleset(cfg, n) for n in ("simple", "balanced", "advanced")
                if (RULES_DIR / f"{n}_rules.json").exists()}
    return cfg, factory, ExhaustiveSearcher(cfg), opt, rulesets


cfg, factory, searcher, optimizer, rulesets = engine()
ev = searcher.ev


# ------------------------------------------------------------------------------ helpers
def chip(c: int) -> str:
    red = suit_of(c) in (1, 2)
    return (f"<span style='display:inline-block;border:1px solid #888;border-radius:6px;padding:4px 7px;"
            f"margin:2px;background:#fff;font-size:1.25em;font-weight:600;color:{'#c62828' if red else '#111'}'>"
            f"{card_str(c)}</span>")


def chips(cards) -> str:
    return "".join(chip(int(c)) for c in cards)


def new_round():
    seed = int(time.time_ns() % (2 ** 32))
    rng = np.random.default_rng(seed)
    hands = deal(rng)
    validate_physical(hands)
    st.session_state.update(seed=seed, hands=hands, phase="arrange", result=None)
    # seat order: 0 dealer (AI), 1 you, 2-3 AI players
    for c in hands[1]:
        st.session_state[f"r_{c}"] = "—"


def my_cards():
    return [int(c) for c in st.session_state.hands[1]]


def current_rows():
    rows = {k: [] for k in SIZES}
    for c in my_cards():
        v = st.session_state.get(f"r_{c}", "—")
        if v in rows:
            rows[v].append(c)
    return rows


def swap_cb():
    a, b = st.session_state.get("swap_a"), st.session_state.get("swap_b")
    if a is not None and b is not None and a != b:
        ka, kb = f"r_{a}", f"r_{b}"
        st.session_state[ka], st.session_state[kb] = st.session_state[kb], st.session_state[ka]


def quickfill_cb():
    ls = searcher.search(np.array(my_cards()))
    lay = ls.layout(ls.lex_best())
    for name, row in zip(("Front", "Middle", "Back"), (lay.front, lay.middle, lay.back)):
        for c in row:
            st.session_state[f"r_{c}"] = name


def clear_cb():
    for c in my_cards():
        st.session_state[f"r_{c}"] = "—"


def dealer_policy(mode: str, ruleset_name: str):
    if mode == "random":
        return factory.policy("random")
    if mode == "balanced":
        return factory.policy("balanced")
    if mode == "rules":
        return rulesets[ruleset_name]
    return optimizer


def submit(mode, ruleset_name, opp_names):
    rows = current_rows()
    human = Layout.from_rows(rows["Front"], rows["Middle"], rows["Back"])
    hands, seed = st.session_state.hands, st.session_state.seed
    rng = np.random.default_rng(seed + 1)
    t0 = time.perf_counter()
    d_ls = searcher.search(hands[0])
    d_idx = dealer_policy(mode, ruleset_name).choose(d_ls, rng)
    d_time = time.perf_counter() - t0
    layouts = [d_ls.layout(d_idx), human]
    for name, h in zip(opp_names, hands[2:]):
        ls = searcher.search(h)
        layouts.append(ls.layout(factory.policy(name).choose(ls, rng)))
    strengths = np.array([lay.strengths(ev) for lay in layouts])
    wins = strengths[0][None, :] >= strengths[1:]          # dealer won-or-tied, (3 opps, 3 rows)
    st.session_state.result = dict(layouts=layouts, strengths=strengths, wins=wins, d_time=d_time,
                                   mode=mode, ruleset=ruleset_name, opp_names=opp_names)
    st.session_state.phase = "revealed"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(json.dumps({
            "time": datetime.now(timezone.utc).isoformat(), "seed": seed, "rules_hash": cfg.short_hash(),
            "dealer_mode": mode, "ruleset": ruleset_name if mode == "rules" else None, "opponents": opp_names,
            "layouts": [[list(l.front), list(l.middle), list(l.back)] for l in layouts],
            "dealer_rows_won": int(wins.sum()), "human_rows_won": int(3 - wins[0].sum())}) + "\n")


def compare_block(hand, rs_name, opp_cards_layouts=None):
    """Distilled ruleset vs full optimizer on one dealer hand, same Monte Carlo scenarios."""
    rs = rulesets[rs_name]
    ls, q, scen = optimizer.evaluate(np.asarray(hand), offset=12345)
    r_idx = rs.choose(ls)
    o_idx = int(np.nanargmax(q))
    gf, gm, gb = optimizer.row_cdfs(ls, scen)
    from game.layout import partition_tables
    t = partition_tables()
    cols = st.columns(2)
    for col, (title, idx) in zip(cols, ((f"Distilled `{rs_name}` rules", r_idx), ("Monte Carlo optimizer", o_idx))):
        with col:
            st.markdown(f"**{title}**")
            lay = ls.layout(idx)
            for nm, row in (("Front", lay.front), ("Middle", lay.middle), ("Back", lay.back)):
                st.markdown(f"{nm}: {chips(row)} &nbsp; *{describe(ev.eval_row(row), cfg)}*", unsafe_allow_html=True)
            probs = np.array([gf[t.front[idx]], gm[t.middle[idx]], gb[t.back[idx]]]) / 3
            st.markdown(f"Expected rows won (optimizer model, same scenarios): **{q[idx]:.3f} / 9**  \n"
                        f"Win-or-tie prob. front / middle / back: {probs[0]:.2f} / {probs[1]:.2f} / {probs[2]:.2f}")
            if opp_cards_layouts is not None:
                s = np.array(lay.strengths(ev))
                st.markdown(f"On this table it would have won **{int((s >= opp_cards_layouts).sum())} / 9** rows.")
    st.caption(f"Regret of the ruleset on this hand: {q[o_idx] - q[r_idx]:.3f} rows (estimated).")


# ------------------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("Settings")
    diff_label = st.selectbox("Dealer difficulty", list(DIFFICULTY), index=2 if rulesets else 3)
    mode = DIFFICULTY[diff_label]
    ruleset_name = "simple"
    if mode == "rules":
        if not rulesets:
            st.error("No distilled rulesets yet — run `python main.py train-rules`. Using Expert.")
            mode = "mc"
        else:
            ruleset_name = st.selectbox("Ruleset", list(rulesets))
    opp1 = st.selectbox("AI player 2 strategy", OPP_CHOICES, index=0)
    opp2 = st.selectbox("AI player 3 strategy", OPP_CHOICES, index=1)
    compare = st.checkbox("Comparison mode (after reveal)", value=True, disabled=not rulesets)
    st.caption(f"Rules hash `{cfg.short_hash()}` — five-of-a-kind: {cfg.five_of_a_kind}; "
               f"dealer wins ties; equal rows {'foul' if cfg.foul_on_equal else 'are legal'}.")

tab_play, tab_analyze = st.tabs(["Play", "Analyze a dealer hand"])

# ------------------------------------------------------------------------------ play tab
with tab_play:
    st.title("Chinese Poker vs AI Dealer")
    st.caption("Two decks (104 cards). ¹/² mark which deck a card came from. Rows: front 3, middle 5, back 5; "
               "back ≥ middle ≥ front or the hand fouls. The dealer wins ties.")
    if "hands" not in st.session_state:
        new_round()
    if st.button("🂠 New round", type="primary"):
        new_round()
        st.rerun()

    if st.session_state.phase == "arrange":
        st.subheader("Your 13 cards")
        st.markdown(chips(sorted(my_cards(), key=lambda c: (rank_of(c), suit_of(c)))), unsafe_allow_html=True)
        st.markdown("**Assign every card to a row:**")
        cards = sorted(my_cards(), key=lambda c: (-rank_of(c), suit_of(c)))
        grid = st.columns(4)
        for i, c in enumerate(cards):
            with grid[i % 4]:
                st.radio(card_str(c), ROWS, key=f"r_{c}", horizontal=True)
        b1, b2, b3, b4 = st.columns([2, 2, 1, 1])
        b1.selectbox("Swap card", cards, format_func=card_str, key="swap_a")
        b2.selectbox("with card", cards, format_func=card_str, key="swap_b", index=1)
        b3.button("Swap rows", on_click=swap_cb)
        b4.button("Clear", on_click=clear_cb)
        st.button("Quick-fill (greedy back-first) to start from", on_click=quickfill_cb)

        rows = current_rows()
        complete = all(len(rows[k]) == n for k, n in SIZES.items())
        st.markdown("---")
        for name in ("Back", "Middle", "Front"):
            cs = rows[name]
            label = describe(ev.eval_row(cs), cfg) if len(cs) == SIZES[name] else f"{len(cs)}/{SIZES[name]} cards"
            st.markdown(f"**{name}**: {chips(cs) or '—'} &nbsp; *{label}*", unsafe_allow_html=True)
        legal = False
        if complete:
            lay = Layout.from_rows(rows["Front"], rows["Middle"], rows["Back"])
            f, m, b = lay.strengths(ev)
            legal = lay.is_legal(ev)
            if not legal:
                why = []
                if not b >= m:
                    why.append("the back must be at least as strong as the middle")
                if not m >= f:
                    why.append("the middle must be at least as strong as the front")
                if cfg.foul_on_equal and (b == m or m == f):
                    why.append("equal-strength rows foul under the current rules")
                st.error("❌ Fouled: " + "; ".join(why) + ".")
            else:
                st.success("✅ Legal arrangement.")
        else:
            st.info("Fill front (3), middle (5) and back (5).")
        if st.button("Submit arrangement", disabled=not (complete and legal)):
            with st.spinner("AI players arranging…"):
                submit(mode, ruleset_name, [opp1, opp2])
            st.rerun()

    else:
        res = st.session_state.result
        names = ["Dealer (AI)", "You", f"AI 2 ({res['opp_names'][0]})", f"AI 3 ({res['opp_names'][1]})"]
        st.subheader("Showdown")
        cols = st.columns(4)
        for col, nm, lay in zip(cols, names, res["layouts"]):
            with col:
                st.markdown(f"**{nm}**")
                for rn, row in (("Front", lay.front), ("Middle", lay.middle), ("Back", lay.back)):
                    st.markdown(f"{rn}<br>{chips(row)}<br><i>{describe(ev.eval_row(row), cfg)}</i>",
                                unsafe_allow_html=True)
        st.subheader("Row comparisons (dealer vs each player)")
        s, wins = res["strengths"], res["wins"]
        table = []
        for j, nm in enumerate(names[1:]):
            for r, rn in enumerate(ROW_NAMES):
                d, o = s[0][r], s[j + 1][r]
                outcome = "Dealer (tie)" if d == o else ("Dealer" if d > o else nm)
                table.append({"Player": nm, "Row": rn, "Dealer": describe(int(d), cfg),
                              "Player hand": describe(int(o), cfg), "Winner": outcome})
        st.dataframe(table, hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        c1.metric("Dealer rows won", f"{int(wins.sum())} / 9")
        c2.metric("Your rows won vs dealer", f"{int(3 - wins[0].sum())} / 3")
        st.caption(f"Dealer mode: {res['mode']}{' / ' + res['ruleset'] if res['mode'] == 'rules' else ''}; "
                   f"decision time {1000 * res['d_time']:.1f} ms. Logged to outputs/results/human_games.jsonl.")
        if compare and rulesets:
            st.subheader("Comparison mode: distilled rules vs full optimizer on this dealer hand")
            rs_name = res["ruleset"] if res["mode"] == "rules" else "simple"
            compare_block(st.session_state.hands[0], rs_name, s[1:])

# ------------------------------------------------------------------------------ analysis tab
with tab_analyze:
    st.subheader("Distilled rules vs optimizer on a fresh random dealer hand")
    st.caption("Uses an independent random hand — never the hidden hands of the current round.")
    if not rulesets:
        st.info("Train rulesets first: `python main.py train-rules`.")
    else:
        rs_name = st.selectbox("Ruleset to compare", list(rulesets), key="an_rs")
        if st.button("Deal analysis hand"):
            st.session_state.an_hand = deal(np.random.default_rng(time.time_ns() % 2 ** 32), num_players=1)[0]
        if "an_hand" in st.session_state:
            st.markdown(chips(st.session_state.an_hand), unsafe_allow_html=True)
            compare_block(st.session_state.an_hand, rs_name)
