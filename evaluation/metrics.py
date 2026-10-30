"""Statistics with the dealt *table* as the sampling unit (never individual rows)."""
from __future__ import annotations

import numpy as np
from scipy import stats


def mean_ci(x: np.ndarray, level: float = 0.95) -> tuple[float, float, float]:
    x = np.asarray(x, dtype=float)
    m = x.mean()
    if len(x) < 2:
        return m, np.nan, np.nan
    se = x.std(ddof=1) / np.sqrt(len(x))
    h = stats.t.ppf(0.5 + level / 2, len(x) - 1) * se
    return float(m), float(m - h), float(m + h)


def paired_diff_ci(a: np.ndarray, b: np.ndarray, level: float = 0.95) -> tuple[float, float, float]:
    """CI of mean(a - b) where a[i], b[i] were scored on the same table."""
    return mean_ci(np.asarray(a, float) - np.asarray(b, float), level)


def bootstrap_ci(x: np.ndarray, n_boot: int = 2000, level: float = 0.95, seed: int = 0):
    rng = np.random.default_rng(seed)
    x = np.asarray(x, float)
    means = x[rng.integers(0, len(x), (n_boot, len(x)))].mean(axis=1)
    lo, hi = np.quantile(means, [(1 - level) / 2, (1 + level) / 2])
    return float(x.mean()), float(lo), float(hi)


def summarize(rows_won: np.ndarray, per_row: np.ndarray) -> dict:
    """rows_won: (n_tables,) in 0..9; per_row: (n_tables, 3) dealer row wins vs the 3 opponents."""
    m, lo, hi = mean_ci(rows_won)
    p5, p5lo, p5hi = mean_ci(rows_won >= 5)
    out = {"n_tables": len(rows_won), "mean_rows": m, "ci_lo": lo, "ci_hi": hi,
           "p_ge5": p5, "p_ge5_lo": p5lo, "p_ge5_hi": p5hi}
    for r, name in enumerate(("front", "middle", "back")):
        out[f"{name}_rate"] = float(per_row[:, r].mean() / 3.0)
    return out


def fmt_ci(m, lo, hi, digits=3) -> str:
    return f"{m:.{digits}f} [{lo:.{digits}f}, {hi:.{digits}f}]"
