"""Phase 3 - ML leakage & data-integrity checks."""
from __future__ import annotations
import numpy as np
import polars as pl


def detect(df: pl.DataFrame, profile: dict, target: str | None = None) -> list[dict]:
    out = []
    n = df.height

    for c in profile["columns"]:
        if c["name"] not in df.columns:
            continue
        if c["is_candidate_key"] and c["semantic_type"] not in ("identifier", "uuid"):
            out.append({"type": "id_like_column", "column": c["name"], "severity": "medium",
                        "detail": f"'{c['name']}' is unique on every row - it behaves as a row index. "
                                  "Feeding it to a model gives perfect training fit and zero generalization."})
        if c["unique_rate"] > 0.98 and c["inferred_type"] == "numeric" and n > 50:
            out.append({"type": "near_unique_numeric", "column": c["name"], "severity": "low",
                        "detail": "almost every value is distinct - likely an identifier or timestamp, not a feature"})

    dup = profile["n_duplicate_rows"]
    if dup:
        out.append({"type": "duplicate_rows_split_risk", "column": None, "severity": "high",
                    "detail": f"{dup} duplicated rows will land in both train and test after a random split, "
                              "inflating any accuracy score you report."})

    if target and target in df.columns:
        t = df[target].cast(pl.Float64, strict=False)
        if t.null_count() < n:
            for c in profile["columns"]:
                name = c["name"]
                if name == target or name not in df.columns or c["inferred_type"] != "numeric":
                    continue
                sub = df.select([pl.col(name).cast(pl.Float64, strict=False),
                                 pl.col(target).cast(pl.Float64, strict=False)]).drop_nulls()
                if sub.height < 10:
                    continue
                x, y = sub[name].to_numpy(), sub[target].to_numpy()
                if x.std() == 0 or y.std() == 0:
                    continue
                r = float(np.corrcoef(x, y)[0, 1])
                if abs(r) > 0.97:
                    out.append({"type": "target_leakage", "column": name, "severity": "critical",
                                "detail": f"'{name}' correlates r={r:.3f} with the target '{target}'. "
                                          "It is almost certainly a restatement of the answer."})
    return out
