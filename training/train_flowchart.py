"""Learn the no-numbers dealer flowchart (Style 1 rules).

1. Pick a few placement methods by forward selection: each added method is the
   one that most lowers the regret of choosing the best of the selected methods
   per hand (training split).
2. Describe each hand by what those methods produce (kind of hand in every leg,
   the weakest leg's top card) plus simple facts about the 13 cards.
3. Fit a small cost-sensitive decision tree, relabel each leaf with the method of
   lowest total regret, and merge branches that end in the same method.
4. Choose the tree size on the validation split.

Held-out performance is measured separately with fresh tournament tables.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier

from agents.rule_distiller import TEMPLATES, FlowchartRuleSet, flow_feature_names, flow_features, hand_facts
from evaluation.experiments import RESULTS
from training.dataset_generator import load

NAMES = list(TEMPLATES)


def select_methods(R: np.ndarray, k: int) -> list[int]:
    sel: list[int] = []
    for _ in range(k):
        sel.append(min((j for j in range(R.shape[1]) if j not in sel), key=lambda j: R[:, sel + [j]].min(1).mean()))
    return sel


def feature_matrix(d: dict, methods: list[int]) -> np.ndarray:
    S = d["S"][:, methods]
    return np.array([flow_features(S[i], hand_facts(d["hands"][i])) for i in range(len(S))])


def tree_to_nodes(clf, cols: list[str], X: np.ndarray, R: np.ndarray) -> list[dict]:
    tr = clf.tree_
    leaf_of = clf.apply(X)
    nodes: list[dict] = []

    def build(i: int) -> int:
        if tr.children_left[i] == -1:
            m = leaf_of == i
            nodes.append({"play": int(np.argmin(R[m].sum(0))) if m.any() else 0})
            return len(nodes) - 1
        pos = len(nodes)
        nodes.append({})
        thr = int(np.floor(tr.threshold[i])) + 1           # x > thr_float  <=>  x >= floor(thr)+1
        no = build(tr.children_left[i])
        yes = build(tr.children_right[i])
        if "play" in nodes[yes] and nodes[yes] == nodes[no]:  # both branches play the same method
            nodes[pos] = dict(nodes[yes])
            del nodes[pos + 1:]
            return pos
        nodes[pos] = {"feature": cols[tr.feature[i]], "value": thr, "yes": yes, "no": no}
        return pos

    build(0)
    return nodes


def regret(rs: FlowchartRuleSet, X: np.ndarray, R: np.ndarray) -> float:
    cols = rs.feature_names
    plays = [rs.nodes[rs.leaf_for(dict(zip(cols, x)))]["play"] for x in X]
    return float(R[np.arange(len(R)), plays].mean())


def train_flowchart(cfg, method_counts=(3, 4), leaves=(4, 5, 6, 7, 8, 10, 12), min_leaf: int = 40,
                    max_questions: int = 10, tolerance: float = 0.003):
    """Sweep the number of methods and tree size; keep the smallest flowchart (fewest questions, then
    fewest methods) whose validation regret is within `tolerance` of the best one allowed."""
    tr, va = load(cfg, "train"), load(cfg, "val")
    Rtr_all = tr["best"][:, None] - tr["Q"]
    Rva_all = va["best"][:, None] - va["Q"]
    recs, models = [], {}
    for n_methods in method_counts:
        methods = select_methods(Rtr_all, n_methods)
        Rtr, Rva = Rtr_all[:, methods], Rva_all[:, methods]
        cols = flow_feature_names(n_methods)
        Xtr, Xva = feature_matrix(tr, methods), feature_matrix(va, methods)
        if n_methods == max(method_counts):
            for k, m in enumerate(methods):
                recs.append({"model": f"always {NAMES[m]}", "methods": 1, "questions": 0,
                             "train_regret": Rtr[:, k].mean(), "val_regret": Rva[:, k].mean()})
        recs.append({"model": f"best of {n_methods} methods per hand (oracle)", "methods": n_methods,
                     "questions": np.nan, "train_regret": Rtr.min(1).mean(), "val_regret": Rva.min(1).mean()})
        for n_leaves in leaves:
            clf = DecisionTreeClassifier(max_leaf_nodes=n_leaves, min_samples_leaf=min_leaf, random_state=0)
            clf.fit(Xtr, Rtr.argmin(1), sample_weight=Rtr.mean(1) - Rtr.min(1) + 1e-4)
            rs = FlowchartRuleSet("dealer", [NAMES[m] for m in methods], tree_to_nodes(clf, cols, Xtr, Rtr), cfg)
            key = (n_methods, rs.n_questions)
            if key in models:
                continue
            models[key] = (rs, float(Rva.min(1).mean()))
            recs.append({"model": "flowchart", "methods": n_methods, "questions": rs.n_questions,
                         "train_regret": regret(rs, Xtr, Rtr), "val_regret": regret(rs, Xva, Rva)})
    df = pd.DataFrame(recs)
    df.to_csv(RESULTS / "flowchart_sweep.csv", index=False)
    print(df.to_string(index=False))
    fc = df[(df.model == "flowchart") & (df.questions <= max_questions)]
    best = fc.val_regret.min()
    row = fc[fc.val_regret <= best + tolerance].sort_values(["questions", "methods"]).iloc[0]
    rs, oracle = models[(int(row.methods), int(row.questions))]
    rs.meta = {"learner": "cost-sensitive decision tree on method outcomes", "methods_selected_from": len(NAMES),
               "train_hands": len(Rtr), "val_hands": len(Rva), "questions": rs.n_questions,
               "train_regret": float(row.train_regret), "val_regret": float(row.val_regret),
               "oracle_val_regret": oracle}
    rs.save()
    (RESULTS / "flowchart_selection.json").write_text(json.dumps(rs.meta, indent=2))
    print(f"selected flowchart: {rs.n_questions} questions, val regret {row.val_regret:.4f}")
    return rs, df
