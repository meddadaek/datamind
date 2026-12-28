"""Nullius as an MCP server.

Run this and any MCP client — Claude Desktop, Claude Code, Cursor — can profile,
clean and analyse a dataset through Nullius's tools. The same guarantee holds
across the boundary: tools return statistics, findings and file paths, never rows.

    pip install mcp
    python -m nullius.mcp_server

Register it with a client by pointing at that command over stdio.
"""
from __future__ import annotations
import json
from pathlib import Path

from . import orchestrator as orch, payload as PL
from .core import ops as O
from .vision import segment as VS
from .connectors import sources as CX

OUT = Path(__file__).resolve().parent / "out" / "mcp"
OUT.mkdir(parents=True, exist_ok=True)
_STATE: dict[str, dict] = {}


# ─────────────────────────────────────────────── the tools, plain functions
def profile_dataset(path: str) -> dict:
    """Profile a data file: schema, semantic types, defects, quality score. Nothing is modified."""
    st = orch.analyze(path)
    clean, r = orch.execute(st, outdir=OUT)
    d = PL.build(clean, st["df"], r)
    _STATE[path] = {"state": st, "payload": d}
    return {"file": Path(path).name, "rows": d["meta"]["rows_before"],
            "columns": [{"name": c["name"], "type": c["inferred_type"],
                         "means": c["semantic_type"], "missing_pct": round(c["missing_rate"] * 100, 1),
                         "distinct": c["n_unique"], "flags": c["flags"]} for c in d["columns"]],
            "quality": d["quality"]["after"], "grade": d["quality"]["grade"],
            "issues": [{"severity": i["severity_name"], "column": i["column"],
                        "title": i["title"]} for i in d["issues"]]}


def clean_dataset(path: str, apply_risky: bool = False) -> dict:
    """Clean a data file and write the result plus a replayable recipe."""
    st = _STATE.get(path, {}).get("state") or orch.analyze(path)
    approvals = {}
    if apply_risky:
        approvals = {f"{i}:{s.op}:{s.column}": True for i, s in enumerate(st["steps"])}
    clean, r = orch.execute(st, approvals=approvals, outdir=OUT)
    return {"clean_csv": r.clean_path, "recipe_json": r.recipe_path,
            "rows_before": r.quality_before["n_rows"], "rows_after": r.quality_after["n_rows"],
            "quality_before": r.quality_before["overall"], "quality_after": r.quality_after["overall"],
            "operations_applied": [{"op": a["op"], "column": a["column"], "why": a["reason"]}
                                   for a in r.audit],
            "held_for_review": [{"op": s["op"], "column": s["column"], "risk": s["risk"]}
                                for s in r.steps if s["approved"] is not True]}


def analyse_relationships(path: str, target: str | None = None) -> dict:
    """Test every column pair, FDR-correct, and check for Simpson's paradox and leakage."""
    st = _STATE.get(path, {}).get("state") or orch.analyze(path)
    clean, r = orch.execute(st, target=target, outdir=OUT)
    return {"tests_run": r.relations["n_tests"], "significant": r.relations["n_significant"],
            "discarded_as_noise": r.relations["discarded_as_noise"],
            "correction": r.relations["correction"],
            "relationships": [{"a": f["a"], "b": f["b"], "test": f["stat"], "effect": f["value"],
                               "q": f["q"], "strength": f["strength"]}
                              for f in r.relations["findings"] if f["significant"]],
            "paradoxes": r.paradoxes, "leakage": r.leakage}


def replay_recipe(path: str, recipe: str) -> dict:
    """Apply a previously saved recipe to a new file — same cleaning, reproducibly."""
    df, res, out = orch.replay(path, recipe, outdir=OUT)
    return {"output_csv": out, "steps_applied": len(res.audit),
            "rows_before": res.rows_before, "rows_after": res.rows_after}


def segment_media(path: str, engine: str = "classical", max_frames: int = 10) -> dict:
    """Segment an image or video into regions and return their statistics (no pixels)."""
    ext = Path(path).suffix.lower()
    if ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        r = VS.analyse_video(path, engine=engine, max_frames=max_frames)
        r.pop("frames", None)
        return r
    r = VS.analyse_image(path, engine=engine)
    r.pop("original", None); r.pop("overlay", None)
    return r


def list_operations() -> dict:
    """The whitelist of cleaning operations Nullius is allowed to perform."""
    return {"operations": O.catalogue()}


def list_connectors() -> dict:
    """Data sources Nullius can pull from."""
    return {"connectors": CX.catalogue()}


TOOLS = [profile_dataset, clean_dataset, analyse_relationships, replay_recipe,
         segment_media, list_operations, list_connectors]


def main():
    try:
        from mcp.server.mcpserver import MCPServer as Server      # SDK 2.x
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as Server      # SDK 1.x
        except ImportError:
            raise SystemExit("MCP support needs the SDK:  pip install mcp")
    app = Server("nullius")
    for fn in TOOLS:
        app.tool()(fn)
    app.run()


if __name__ == "__main__":
    main()
