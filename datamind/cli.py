"""CLI:  python -m datamind.cli clean <file> [--target COL]   |   replay <file> <recipe.json>"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from . import orchestrator as orch, dashboard


def main(argv=None):
    ap = argparse.ArgumentParser(prog="datamind")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("clean")
    c.add_argument("file"); c.add_argument("--target", default=None)
    c.add_argument("--out", default="out"); c.add_argument("--no-dashboard", action="store_true")
    rp = sub.add_parser("replay")
    rp.add_argument("file"); rp.add_argument("recipe"); rp.add_argument("--out", default="out")
    a = ap.parse_args(argv)

    if a.cmd == "clean":
        clean, r = orch.run(a.file, outdir=a.out, target=a.target)
        print(f"backend        {r.llm_backend}")
        print(f"quality        {r.quality_before['overall']} -> {r.quality_after['overall']}")
        print(f"issues         {len(r.issues)} ({sum(1 for i in r.issues if i['severity'] >= 4)} high+)")
        print(f"fixes applied  {len(r.audit)}   held for review {len(r.skipped)}")
        print(f"relations      {r.relations['n_significant']}/{r.relations['n_tests']} significant "
              f"({r.relations['discarded_as_noise']} discarded as noise)")
        print(f"paradoxes      {len(r.paradoxes)}      leakage {len(r.leakage)}")
        print(f"cleaned        {r.clean_path}")
        print(f"recipe         {r.recipe_path}")
        Path(a.out, "run.json").write_text(json.dumps(r.to_dict(), ensure_ascii=False, default=str, indent=2),
                                           encoding="utf-8")
        if not a.no_dashboard:
            print(f"dashboard      {dashboard.render(clean, r, Path(a.out) / 'dashboard.html')}")
    else:
        df, res, out = orch.replay(a.file, a.recipe, outdir=a.out)
        print(f"replayed {len(res.audit)} steps -> {out}  ({res.rows_before} -> {res.rows_after} rows)")


if __name__ == "__main__":
    main()
