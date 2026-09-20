"""Phase 3 - Simpson's paradox detector.

A correlation that reverses sign inside every subgroup is the most dangerous thing
a dashboard can show, because the top-level chart is not merely weak - it points the
wrong way. Almost no auto-EDA tool checks for this.
"""
from __future__ import annotations
import numpy as np
import polars as pl
from scipy import stats


def _corr(x, y):
    if len(x) < 8 or np.std(x) == 0 or np.std(y) == 0:
        return None, None
    r, p = stats.pearsonr(x, y)
    return float(r), float(p)


def detect(df: pl.DataFrame, relations: dict, profile: dict, min_group=15, max_checks=60) -> list[dict]:
    cats = relations["categorical_columns"]
    out, checks = [], 0
    pairs = [f for f in relations["findings"]
             if f["kind"] == "numeric~numeric" and f["significant"] and abs(f["value"]) >= 0.15]

    for f in pairs:
        a, b = f["a"], f["b"]
        for g in cats:
            if checks >= max_checks:
                return out
            checks += 1
            sub = df.select([pl.col(a).cast(pl.Float64, strict=False),
                             pl.col(b).cast(pl.Float64, strict=False),
                             pl.col(g).cast(str)]).drop_nulls()
            if sub.height < min_group * 2:
                continue
            overall, _ = _corr(sub[a].to_numpy(), sub[b].to_numpy())
            if overall is None or abs(overall) < 0.1:
                continue
            within = []
            for key, grp in sub.group_by(g):
                if grp.height < min_group:
                    continue
                r, p = _corr(grp[a].to_numpy(), grp[b].to_numpy())
                if r is not None:
                    within.append((str(key[0]), r, p, grp.height))
            if len(within) < 2:
                continue
            flipped = [w for w in within if np.sign(w[1]) != np.sign(overall) and abs(w[1]) >= 0.1]
            if len(flipped) >= max(2, int(0.7 * len(within))):
                out.append({
                    "x": a, "y": b, "group_by": g,
                    "overall_r": round(overall, 3),
                    "within_groups": [{"group": w[0], "r": round(w[1], 3), "n": w[3]} for w in within],
                    "severity": "critical",
                    "explanation": (f"Across all rows, {a} and {b} move "
                                    f"{'together' if overall > 0 else 'in opposite directions'} (r={overall:.2f}). "
                                    f"Inside {len(flipped)} of {len(within)} '{g}' groups the relationship reverses. "
                                    f"The headline number is an artefact of group composition, not a real effect."),
                })
    return out
