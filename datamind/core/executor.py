"""Phase 1 - Executor. Applies a recipe. Versioned, reversible, fully audited."""
from __future__ import annotations
import json, hashlib, time
from dataclasses import dataclass, field, asdict
import polars as pl
from . import ops as O


@dataclass
class Step:
    op: str
    column: str | None = None
    params: dict = field(default_factory=dict)
    reason: str = ""
    confidence: float = 0.8
    issue_id: str | None = None
    approved: bool | None = None      # None = auto (safe), True/False = human decision

    @property
    def risk(self):
        return O.risk_of(self.op)


@dataclass
class Recipe:
    """The product. Replayable on next month's file, diffable, reviewable."""
    version: str = "1"
    source: str = ""
    created_at: str = ""
    steps: list = field(default_factory=list)

    def to_dict(self):
        d = asdict(self)
        d["steps"] = [asdict(s) if isinstance(s, Step) else s for s in self.steps]
        return d

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

    @staticmethod
    def load(path):
        d = json.load(open(path, encoding="utf-8"))
        return Recipe(d["version"], d["source"], d["created_at"], [Step(**s) for s in d["steps"]])


@dataclass
class ExecResult:
    df: pl.DataFrame
    audit: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    rows_before: int = 0
    rows_after: int = 0
    cells_changed: int = 0


def _fingerprint(df: pl.DataFrame) -> str:
    h = hashlib.sha256()
    h.update(str(df.schema).encode())
    h.update(str(df.height).encode())
    return h.hexdigest()[:12]


def apply_recipe(df: pl.DataFrame, recipe: Recipe, auto_risk=(O.SAFE,)) -> ExecResult:
    """Applies steps. RISKY/DESTRUCTIVE steps run only when approved is True."""
    res = ExecResult(df=df, rows_before=df.height)
    original = df
    for i, st in enumerate(recipe.steps):
        st = st if isinstance(st, Step) else Step(**st)
        gate = st.approved if st.approved is not None else (st.risk in auto_risk)
        if not gate:
            res.skipped.append({"step": i, "op": st.op, "column": st.column,
                                "risk": st.risk, "why": "awaiting approval"})
            continue
        spec = O.OPS.get(st.op)
        if spec is None:
            res.skipped.append({"step": i, "op": st.op, "why": "not in operation whitelist"})
            continue
        if st.column and st.column not in res.df.columns:
            res.skipped.append({"step": i, "op": st.op, "column": st.column, "why": "column no longer present"})
            continue
        before_rows, before_nulls = res.df.height, res.df.null_count().sum_horizontal()[0]
        t0 = time.perf_counter()
        try:
            res.df = spec["fn"](res.df, st.column, **st.params)
        except Exception as e:
            res.skipped.append({"step": i, "op": st.op, "column": st.column, "why": f"error: {e}"})
            continue
        after_nulls = res.df.null_count().sum_horizontal()[0]
        res.audit.append({
            "step": i, "op": st.op, "column": st.column, "params": st.params, "risk": st.risk,
            "reason": st.reason, "rows_delta": res.df.height - before_rows,
            "nulls_delta": int(after_nulls - before_nulls),
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        })
    res.rows_after = res.df.height
    res.cells_changed = _diff_cells(original, res.df)
    return res


def _diff_cells(a: pl.DataFrame, b: pl.DataFrame) -> int:
    """Count changed cells on the columns and rows both frames still share."""
    n = min(a.height, b.height)
    changed = 0
    for c in set(a.columns) & set(b.columns):
        x = a[c].head(n).cast(pl.Utf8, strict=False).fill_null("∅").to_list()
        y = b[c].head(n).cast(pl.Utf8, strict=False).fill_null("∅").to_list()
        changed += sum(1 for i in range(n) if x[i] != y[i])
    return changed


def preview(df: pl.DataFrame, step: Step, k: int = 5):
    """Before/after sample for one step - what the human approves against."""
    spec = O.OPS.get(step.op)
    if not spec or (step.column and step.column not in df.columns):
        return None
    try:
        after = spec["fn"](df, step.column, **step.params)
    except Exception as e:
        return {"error": str(e)}
    col = step.column
    if col and col in after.columns:
        b = df[col].cast(pl.Utf8, strict=False).fill_null("∅").to_list()
        a = after[col].cast(pl.Utf8, strict=False).fill_null("∅").to_list()
        rows = [{"before": b[i], "after": a[i]} for i in range(min(len(a), len(b))) if b[i] != a[i]][:k]
        return {"column": col, "rows": rows, "rows_delta": after.height - df.height}
    return {"column": col, "rows": [], "rows_delta": after.height - df.height}
