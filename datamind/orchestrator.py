"""The orchestrator: a typed state machine, not a free-running agent loop.

Split into analyze() and execute() so the web app can run the agents once, then
re-execute the plan as fast as the user flips approval switches.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
import polars as pl

from .core import ingest, profile as P, quality, executor as EX, ops as O
from .agents.client import EgressGuard, make_client
from .agents import pipeline as AG
from .analysis import relations, paradox, leakage


@dataclass
class RunResult:
    source: str
    ingest: dict
    profile_before: dict
    profile_after: dict
    quality_before: dict
    quality_after: dict
    issues: list
    steps: list
    reviews: list
    audit: list
    skipped: list
    relations: dict
    paradoxes: list
    leakage: list
    previews: list
    llm_backend: str
    egress_blocked: int
    elapsed_s: float
    recipe_path: str = ""
    clean_path: str = ""

    def to_dict(self):
        return asdict(self)


def analyze(path) -> dict:
    """Phases 1-2: ingest, profile, and run every agent. Nothing is mutated yet."""
    t0 = time.perf_counter()
    df, rep = ingest.load(path)
    prof = P.profile_frame(df)
    q_before = quality.score(df, prof)

    guard = EgressGuard().register_frame(df, prof["pii_columns"])
    client = make_client(guard)

    prof = AG.semantic_agent(prof, client)
    issues = AG.detect_issues(df, prof, client)
    steps = AG.plan(df, prof, issues, client)
    reviews = AG.critic(prof, steps, client)
    steps = AG.gate(steps, reviews)

    return {"path": str(path), "df": df, "ingest": rep.to_dict(), "profile": prof,
            "quality_before": q_before, "issues": issues, "steps": steps, "reviews": reviews,
            "backend": client.name, "guarded": len(guard.forbidden),
            "analyze_s": round(time.perf_counter() - t0, 2)}


def execute(state: dict, approvals: dict | None = None, target=None,
            outdir="out") -> tuple[pl.DataFrame, RunResult]:
    """Phase 1 executor + Phase 3 analysis, re-runnable with different approvals."""
    t0 = time.perf_counter()
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    df, prof, steps = state["df"], state["profile"], state["steps"]

    for i, s in enumerate(steps):
        key = f"{i}:{s.op}:{s.column}"
        if approvals and key in approvals:
            s.approved = bool(approvals[key])

    previews = []
    for i, s in enumerate(steps):
        if s.approved is not True:
            pv = EX.preview(df, s)
            if pv and pv.get("rows") is not None:
                previews.append({"key": f"{i}:{s.op}:{s.column}", "op": s.op, "column": s.column,
                                 "risk": s.risk, "reason": s.reason,
                                 "confidence": s.confidence, **pv})

    recipe = EX.Recipe(source=state["path"], created_at=datetime.now(timezone.utc).isoformat(), steps=steps)
    res = EX.apply_recipe(df, recipe, auto_risk=(O.SAFE,))
    clean = res.df

    prof_after = P.profile_frame(clean)
    q_after = quality.score(clean, prof_after)

    rel = relations.discover(clean, prof_after)
    par = paradox.detect(clean, rel, prof_after)
    if target and target not in clean.columns:
        for st in steps:
            if st.op == "rename_column" and st.column == target and st.approved is not False:
                target = st.params.get("to", target)
                break
    leak = leakage.detect(clean, prof_after, target=target)

    stem = Path(state["path"]).stem
    recipe_path = outdir / f"{stem}.recipe.json"
    clean_path = outdir / f"{stem}.clean.csv"
    recipe.save(recipe_path)
    clean.write_csv(clean_path)

    rr = RunResult(
        source=state["path"], ingest=state["ingest"], profile_before=prof, profile_after=prof_after,
        quality_before=state["quality_before"], quality_after=q_after,
        issues=[asdict(i) for i in state["issues"]],
        steps=[{**asdict(s), "risk": s.risk} for s in steps],
        reviews=[asdict(r) for r in state["reviews"]],
        audit=res.audit, skipped=res.skipped, relations=rel, paradoxes=par, leakage=leak,
        previews=previews, llm_backend=state["backend"], egress_blocked=state["guarded"],
        elapsed_s=round(state.get("analyze_s", 0) + time.perf_counter() - t0, 2),
        recipe_path=str(recipe_path), clean_path=str(clean_path),
    )
    return clean, rr


def run(path, outdir="out", target=None, approvals=None):
    return execute(analyze(path), approvals=approvals, target=target, outdir=outdir)


def replay(path, recipe_path, outdir="out"):
    """The recipe is the product: re-run last month's cleaning on this month's file."""
    df, _ = ingest.load(path)
    recipe = EX.Recipe.load(recipe_path)
    res = EX.apply_recipe(df, recipe, auto_risk=(O.SAFE, O.RISKY, O.DESTRUCTIVE))
    out = Path(outdir) / f"{Path(path).stem}.replayed.csv"
    res.df.write_csv(out)
    return res.df, res, str(out)
