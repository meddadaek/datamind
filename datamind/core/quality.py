"""Phase 1 - Data quality scorecard. Turns 'it looks cleaner' into a number."""
from __future__ import annotations
import polars as pl
from .profile import profile_frame, PATTERNS

DIMENSIONS = ["completeness", "validity", "uniqueness", "consistency", "type_integrity"]


def _validity(prof) -> float:
    """Share of columns whose values match one dominant, coherent pattern."""
    scores = []
    for c in prof["columns"]:
        mix = c.get("pattern_mix") or {}
        if not mix:
            continue
        scores.append(max(mix.values()))
    return sum(scores) / len(scores) if scores else 1.0


def _consistency(prof) -> float:
    bad = 0
    total = max(1, len(prof["columns"]))
    for c in prof["columns"]:
        f = set(c["flags"])
        if f & {"whitespace_padding", "casing_or_spacing_variants", "arabic_indic_digits", "mixed_formats"}:
            bad += 1
    return 1 - bad / total


def _type_integrity(prof) -> float:
    bad = sum(1 for c in prof["columns"] if "numbers_stored_as_text" in c["flags"])
    return 1 - bad / max(1, len(prof["columns"]))


def score(df: pl.DataFrame, prof=None) -> dict:
    prof = prof or profile_frame(df)
    n_cells = max(1, prof["n_rows"] * prof["n_cols"])
    missing = sum(c["n_missing"] for c in prof["columns"])
    dims = {
        "completeness": 1 - missing / n_cells,
        "validity": _validity(prof),
        "uniqueness": 1 - prof["n_duplicate_rows"] / max(1, prof["n_rows"]),
        "consistency": _consistency(prof),
        "type_integrity": _type_integrity(prof),
    }
    dims = {k: round(max(0.0, min(1.0, v)) * 100, 1) for k, v in dims.items()}
    overall = round(sum(dims.values()) / len(dims), 1)
    return {"overall": overall, "dimensions": dims,
            "n_rows": prof["n_rows"], "n_cols": prof["n_cols"],
            "n_missing_cells": missing, "n_duplicate_rows": prof["n_duplicate_rows"]}


def grade(v: float) -> str:
    return "A" if v >= 90 else "B" if v >= 80 else "C" if v >= 70 else "D" if v >= 60 else "F"
