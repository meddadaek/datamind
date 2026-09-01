"""Builds the single JSON document the web app renders. All chart maths happens here."""
from __future__ import annotations
import math, random
from pathlib import Path
import numpy as np
import polars as pl
from .core.quality import grade
from .core.profile import mask
from . import narrate

SEV_NAME = {5: "critical", 4: "high", 3: "medium", 2: "low", 1: "info"}


def _hist(vals, bins=20):
    vals = [v for v in vals if v is not None and isinstance(v, (int, float)) and math.isfinite(v)]
    if len(vals) < 3:
        return None
    lo, hi = min(vals), max(vals)
    if hi == lo:
        return {"bins": [{"x0": lo, "x1": hi, "n": len(vals)}]}
    w = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        counts[min(bins - 1, int((v - lo) / w))] += 1
    return {"bins": [{"x0": round(lo + i * w, 3), "x1": round(lo + (i + 1) * w, 3), "n": c}
                     for i, c in enumerate(counts)]}


def _corr_matrix(df, cols):
    cols = cols[:14]
    if len(cols) < 2:
        return None
    m = []
    series = {}
    for c in cols:
        series[c] = df[c].cast(pl.Float64, strict=False).to_numpy()
    for a in cols:
        row = []
        for b in cols:
            x, y = series[a], series[b]
            ok = np.isfinite(x) & np.isfinite(y)
            if ok.sum() < 5 or np.std(x[ok]) == 0 or np.std(y[ok]) == 0:
                row.append(None)
            else:
                row.append(round(float(np.corrcoef(x[ok], y[ok])[0, 1]), 3))
        m.append(row)
    return {"labels": cols, "matrix": m}


def _sample_rows(df, prof, n=40):
    by = {c["name"]: c for c in prof["columns"]}
    take = df.head(n)
    rows = []
    for r in take.rows(named=True):
        rows.append({k: (mask(v, by.get(k, {}).get("semantic_type", "text")) if v is not None else None)
                     for k, v in r.items()})
    return {"columns": df.columns, "rows": rows}


def build(clean: pl.DataFrame, raw: pl.DataFrame, r) -> dict:
    prof_a, prof_b = r.profile_after, r.profile_before
    q_b, q_a = r.quality_before, r.quality_after
    g = grade(q_a["overall"])

    # ---- per-column detail + charts
    cols = []
    for c in prof_a["columns"]:
        e = {k: c[k] for k in ("name", "inferred_type", "semantic_type", "is_pii", "n_missing",
                               "missing_rate", "n_unique", "unique_rate", "min", "max", "mean",
                               "median", "std", "n_outliers", "flags", "top_values")}
        if c["inferred_type"] == "numeric" and c["name"] in clean.columns:
            e["hist"] = _hist(clean[c["name"]].cast(pl.Float64, strict=False).to_list())
        cols.append(e)

    numeric = [c["name"] for c in prof_a["columns"]
               if c["inferred_type"] == "numeric" and c["name"] in clean.columns]

    # ---- issues, enriched with their proposed fixes and critic verdicts
    verdicts = {(v["op"], v["column"]): v for v in r.reviews}
    steps = []
    for i, s in enumerate(r.steps):
        v = verdicts.get((s["op"], s["column"]), {})
        steps.append({"key": f"{i}:{s['op']}:{s['column']}", "idx": i,
                      **{k: s[k] for k in ("op", "column", "params", "reason", "confidence",
                                           "issue_id", "approved", "risk")},
                      "verdict": v.get("verdict", "approve"),
                      "critic_reason": v.get("reason", ""), "rule": v.get("rule", "")})
    prev_by_key = {p['key']: p for p in r.previews}

    issues = []
    sev_mix = {}
    for iss in r.issues:
        name = SEV_NAME.get(iss["severity"], "info")
        sev_mix[name] = sev_mix.get(name, 0) + 1
        mine = [s for s in steps if s["issue_id"] == iss["id"]]
        for s in mine:
            s["preview"] = prev_by_key.get(s["key"], {}).get("rows", [])
            s["rows_delta"] = prev_by_key.get(s["key"], {}).get("rows_delta", 0)
        issues.append({**iss, "severity_name": name,
                       "explanation": narrate.ISSUE_TEXT.get(iss["type"], ""), "steps": mine})

    type_mix = {}
    for c in prof_b["columns"]:
        type_mix[c["semantic_type"]] = type_mix.get(c["semantic_type"], 0) + 1

    paradoxes = []
    for p in r.paradoxes:
        pts = []
        if all(k in clean.columns for k in (p["x"], p["y"], p["group_by"])):
            sub = clean.select([pl.col(p["x"]).cast(pl.Float64, strict=False).alias("x"),
                                pl.col(p["y"]).cast(pl.Float64, strict=False).alias("y"),
                                pl.col(p["group_by"]).cast(str).alias("g")]).drop_nulls()
            rows = sub.rows()
            if len(rows) > 600:
                random.seed(1); rows = random.sample(rows, 600)
            pts = [{"x": round(a, 3), "y": round(b, 3), "g": gg} for a, b, gg in rows]
        paradoxes.append({**p, "points": pts, "story": narrate.paradox_story(p)})

    for f in r.relations["findings"]:
        f["stat_help"] = narrate.STAT_TEXT.get(f["stat"], "")

    return {
        "meta": {"source": Path(r.source).name, "rows_before": q_b["n_rows"], "rows_after": q_a["n_rows"],
                 "cols_before": q_b["n_cols"], "cols_after": q_a["n_cols"], "backend": r.llm_backend,
                 "elapsed": r.elapsed_s, "ingest": r.ingest, "grade": g},
        "quality": {"before": q_b, "after": q_a, "grade": g,
                    "story": narrate.quality_story(q_b, q_a, g),
                    "dim_help": narrate.DIM_TEXT},
        "issues": issues, "steps": steps, "audit": r.audit, "skipped": r.skipped,
        "relations": {**r.relations, "story": narrate.relations_story(r.relations)},
        "paradoxes": paradoxes, "leakage": r.leakage, "columns": cols,
        "charts": {
            "severity_mix": sev_mix, "severity_story": narrate.severity_story(sev_mix),
            "type_mix": type_mix, "type_story": narrate.types_story(type_mix),
            "missing": sorted([{"name": c["name"], "rate": c["missing_rate"], "n": c["n_missing"]}
                               for c in prof_b["columns"]], key=lambda x: -x["rate"])[:14],
            "missing_story": narrate.missing_story(prof_b["columns"]),
            "corr": _corr_matrix(clean, numeric), "corr_story": narrate.heatmap_story(),
        },
        "preview": {"before": _sample_rows(raw, prof_b), "after": _sample_rows(clean, prof_a)},
        "security": {"egress_values_guarded": r.egress_blocked, "pii_columns": prof_b["pii_columns"],
                     "backend": r.llm_backend},
    }
