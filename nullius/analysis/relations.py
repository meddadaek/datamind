"""Phase 3 - Relationship discovery with statistical honesty.

Every pair is tested, then p-values are corrected for multiple comparisons with
Benjamini-Hochberg. Without that step a 20-column table yields ~190 tests and a
fistful of confident-looking noise. This is the difference between a real analysis
tool and an auto-EDA toy.
"""
from __future__ import annotations
import math
import numpy as np
import polars as pl
from scipy import stats


def _numeric_cols(df, profile):
    out = []
    for c in profile["columns"]:
        if c["name"] not in df.columns:
            continue
        s = df[c["name"]].cast(pl.Float64, strict=False)
        if s.null_count() < df.height and (c["inferred_type"] == "numeric" or s.null_count() / max(1, df.height) < 0.5):
            out.append(c["name"])
    return out


PII_LIKE = {"email", "phone", "phone_dz", "person_name", "address", "iban", "uuid", "identifier", "ip"}


def _cat_cols(df, profile, max_card=25):
    """Masked PII collapses to a handful of distinct strings; testing it would produce
    confident-looking findings about an artefact of masking, so exclude it."""
    return [c["name"] for c in profile["columns"]
            if c["name"] in df.columns and c["inferred_type"] != "numeric"
            and 1 < c["n_unique"] <= max_card and not c["is_candidate_key"]
            and c["semantic_type"] not in PII_LIKE and not c["is_pii"]]


def benjamini_hochberg(pvals, alpha=0.05):
    """Returns (rejected flags, adjusted q-values)."""
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    if n == 0:
        return np.array([], dtype=bool), np.array([])
    order = np.argsort(p)
    ranked = p[order]
    q = ranked * n / (np.arange(n) + 1)
    q = np.minimum.accumulate(q[::-1])[::-1]
    q = np.clip(q, 0, 1)
    out_q = np.empty(n)
    out_q[order] = q
    return out_q <= alpha, out_q


def cramers_v(x, y):
    tab = np.array([[np.sum((x == a) & (y == b)) for b in np.unique(y)] for a in np.unique(x)], dtype=float)
    if tab.shape[0] < 2 or tab.shape[1] < 2:
        return 0.0, 1.0
    chi2, p, _, _ = stats.chi2_contingency(tab + 1e-9)
    n = tab.sum()
    phi2 = chi2 / n
    r, k = tab.shape
    v = math.sqrt(max(0.0, phi2) / max(1e-9, min(r - 1, k - 1)))
    return float(v), float(p)


def eta_squared(groups):
    """Effect size for categorical -> numeric (share of variance explained)."""
    allv = np.concatenate(groups)
    gm = allv.mean()
    ss_b = sum(len(g) * (g.mean() - gm) ** 2 for g in groups)
    ss_t = ((allv - gm) ** 2).sum()
    return float(ss_b / ss_t) if ss_t > 0 else 0.0


def discover(df: pl.DataFrame, profile: dict, alpha=0.05, max_pairs=400) -> dict:
    nums = _numeric_cols(df, profile)
    cats = _cat_cols(df, profile)
    findings, pvals = [], []

    # numeric <-> numeric
    for i, a in enumerate(nums):
        for b in nums[i + 1:]:
            sub = df.select([pl.col(a).cast(pl.Float64, strict=False),
                             pl.col(b).cast(pl.Float64, strict=False)]).drop_nulls()
            if sub.height < 12:
                continue
            x, y = sub[a].to_numpy(), sub[b].to_numpy()
            if x.std() == 0 or y.std() == 0:
                continue
            r, p = stats.pearsonr(x, y)
            rho, _ = stats.spearmanr(x, y)
            findings.append({"kind": "numeric~numeric", "a": a, "b": b, "n": sub.height,
                             "stat": "pearson r", "value": round(float(r), 3),
                             "spearman": round(float(rho), 3), "p": float(p)})
            pvals.append(p)

    # categorical <-> categorical
    for i, a in enumerate(cats):
        for b in cats[i + 1:]:
            sub = df.select([a, b]).drop_nulls()
            if sub.height < 20:
                continue
            v, p = cramers_v(np.array(sub[a].cast(str).to_list()), np.array(sub[b].cast(str).to_list()))
            findings.append({"kind": "categorical~categorical", "a": a, "b": b, "n": sub.height,
                             "stat": "Cramér's V", "value": round(v, 3), "p": p})
            pvals.append(p)

    # categorical -> numeric
    for a in cats:
        for b in nums:
            sub = df.select([pl.col(a).cast(str), pl.col(b).cast(pl.Float64, strict=False)]).drop_nulls()
            if sub.height < 20:
                continue
            groups = [g[b].to_numpy() for _, g in sub.group_by(a) if g.height >= 3]
            if len(groups) < 2:
                continue
            try:
                f, p = stats.f_oneway(*groups)
            except Exception:
                continue
            if not np.isfinite(p):
                continue
            findings.append({"kind": "categorical→numeric", "a": a, "b": b, "n": sub.height,
                             "stat": "η² (ANOVA)", "value": round(eta_squared(groups), 3), "p": float(p)})
            pvals.append(p)

    rejected, q = benjamini_hochberg(pvals, alpha) if pvals else ([], [])
    for f, keep, qv in zip(findings, rejected, q):
        f["q"] = round(float(qv), 5)
        f["p"] = round(f["p"], 6)
        f["significant"] = bool(keep)
        f["strength"] = ("strong" if abs(f["value"]) >= 0.6 else
                         "moderate" if abs(f["value"]) >= 0.3 else "weak")

    findings.sort(key=lambda f: (not f["significant"], -abs(f["value"])))
    n_sig = sum(1 for f in findings if f["significant"])
    return {"findings": findings, "n_tests": len(findings), "n_significant": n_sig,
            "alpha": alpha, "correction": "Benjamini-Hochberg FDR",
            "discarded_as_noise": len(findings) - n_sig,
            "numeric_columns": nums, "categorical_columns": cats}
