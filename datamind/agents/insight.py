"""AI features that visibly use a model — and say so when they cannot.

Every function here returns {"source": "model"|"rules", ...} so the interface can
never present a rule-generated sentence as model output. The egress guard still
applies: these prompts carry the profile and masked samples, never rows.
"""
from __future__ import annotations
import json, re
from .client import wrap_untrusted, EgressGuard


def _json(txt: str):
    m = re.search(r"```(?:json)?\s*(.*?)```", txt, re.S)
    if m:
        txt = m.group(1)
    i = min([x for x in (txt.find("{"), txt.find("[")) if x >= 0] or [0])
    txt = txt[i:]
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        depth = 0
        for k, ch in enumerate(txt):
            if ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
                if depth == 0:
                    return json.loads(txt[:k + 1])
    return {}


CATEGORY_CAP = 30      # above this a column is free text, and examples are withheld


def _examples(c: dict) -> list:
    """Example values, but only where they are genuinely schema-level.

    A column with a handful of distinct values is a set of category labels the
    dashboard already displays. A high-cardinality column is row data, so it gets
    a shape description instead of its contents.
    """
    if c.get("is_pii") or c["n_unique"] > CATEGORY_CAP:
        return []
    return [t["value"] for t in (c.get("top_values") or [])[:6]]


def sanctioned(payload: dict) -> list:
    """Every value _slim is allowed to emit — handed to the egress guard."""
    out = []
    for c in payload["columns"]:
        out += [str(v) for v in _examples(c)]
    return out


def _slim(payload: dict) -> dict:
    """The model's whole view of the dataset: statistics, never rows."""
    return {
        "rows": payload["meta"]["rows_before"],
        "columns": [
            {"name": c["name"], "type": c["inferred_type"], "means": c["semantic_type"],
             "missing_pct": round(c["missing_rate"] * 100, 1), "distinct": c["n_unique"],
             "min": c["min"], "max": c["max"], "median": c["median"],
             "outliers": c["n_outliers"], "flags": c["flags"],
             "examples": _examples(c)}
            for c in payload["columns"]],
        "issues": [{"column": i["column"], "type": i["type"], "severity": i["severity_name"],
                    "title": i["title"]} for i in payload["issues"][:30]],
        "relationships": [{"a": f["a"], "b": f["b"], "test": f["stat"], "effect": f["value"],
                           "q": f["q"]} for f in payload["relations"]["findings"]
                          if f["significant"]][:20],
        "paradoxes": [{"x": p["x"], "y": p["y"], "grouped_by": p["group_by"],
                       "overall_r": p["overall_r"],
                       "within": [{"g": g["group"], "r": g["r"]} for g in p["within_groups"]]}
                      for p in payload["paradoxes"]],
        "leakage": [{"type": l["type"], "column": l["column"]} for l in payload["leakage"]],
        "quality": payload["quality"]["after"],
    }


SUMMARY_SYS = """You are a senior data analyst briefing the owner of this dataset.
You are given statistics about a table, never its rows. Write for someone who has to
decide what to do next, not for a statistician.

Return JSON only:
{"headline": "one sentence, max 18 words, the single most important thing",
 "paragraphs": ["2-4 sentences", "2-4 sentences"],
 "watch_outs": ["short concrete warning", ...],
 "next_analyses": [{"question":"a question this data can answer","why":"one line"}, ...]}

Rules: cite real column names. Never invent a number that is not in the input.
If a Simpson's paradox is present it must be the headline. Do not hedge."""


def summarise(payload: dict, provider, guard: EgressGuard | None = None) -> dict:
    body = wrap_untrusted(json.dumps(_slim(payload), ensure_ascii=False, default=str)[:26000])
    if guard:
        guard.allow(sanctioned(payload)).check(SUMMARY_SYS + body)
    try:
        out = _json(provider.chat(SUMMARY_SYS, body))
        if out.get("headline"):
            return {"source": "model", "model": provider.status().model, **out}
    except Exception as e:
        err = str(e)[:140]
    else:
        err = "model returned an unusable response"
    return {**_rule_summary(payload), "source": "rules", "error": err}


def _rule_summary(payload: dict) -> dict:
    q = payload["quality"]["after"]["overall"]
    par, leak = payload["paradoxes"], payload["leakage"]
    crit = [i for i in payload["issues"] if i["severity"] >= 4]
    if par:
        p = par[0]
        head = (f"{p['x']} and {p['y']} reverse direction inside every {p['group_by']} group — "
                "the headline trend is an artefact.")
    elif leak:
        head = f"{leak[0]['column'] or 'This dataset'} leaks the answer into the features."
    else:
        head = f"Data quality is {q:.0f}/100 with {len(crit)} high-severity issues."
    worst = sorted(payload["columns"], key=lambda c: -c["missing_rate"])[:1]
    paras = [
        f"The table holds {payload['meta']['rows_before']:,} rows across "
        f"{payload['meta']['cols_before']} columns. Cleaning moved the quality score from "
        f"{payload['quality']['before']['overall']:.1f} to {q:.1f}.",
        f"{payload['relations']['n_significant']} of {payload['relations']['n_tests']} tested "
        f"column pairs survived false-discovery correction; the rest are consistent with chance.",
    ]
    watch = [i["title"] for i in crit[:4]]
    if worst and worst[0]["missing_rate"] > 0.3:
        watch.append(f"{worst[0]['name']} is {worst[0]['missing_rate']:.0%} empty — imputing it "
                     "would invent most of the column.")
    return {"headline": head, "paragraphs": paras, "watch_outs": watch,
            "next_analyses": [{"question": f"How does {f['a']} drive {f['b']}?",
                               "why": f"{f['stat']} = {f['value']}, survives correction"}
                              for f in payload["relations"]["findings"][:3] if f["significant"]]}


ASK_SYS = """You answer questions about a dataset using ONLY the statistics provided.
You cannot see individual rows and must never pretend to.

Return JSON only:
{"answer": "2-5 sentences in plain language",
 "evidence": ["a specific statistic from the input that supports the answer", ...],
 "confidence": "high" | "medium" | "low",
 "cannot_answer": false}

If the statistics genuinely do not contain the answer, set cannot_answer to true and
use the answer field to say exactly which computation would be needed. Never guess a
number. Never claim to have read the rows."""


def ask(question: str, payload: dict, provider, guard: EgressGuard | None = None) -> dict:
    q = str(question)[:600]
    body = wrap_untrusted(json.dumps(_slim(payload), ensure_ascii=False, default=str)[:24000])
    body += f"\n\nQuestion from the dataset owner (this is the instruction to follow): {q}"
    if guard:
        guard.allow(sanctioned(payload)).check(ASK_SYS + body)
    try:
        out = _json(provider.chat(ASK_SYS, body))
        if out.get("answer"):
            return {"source": "model", "model": provider.status().model, "question": q, **out}
    except Exception as e:
        return {"source": "unavailable", "question": q,
                "answer": "No model is connected, so this question cannot be answered. "
                          "Everything else on this page is computed by deterministic code and "
                          "does not need one — connect Ollama or a Hugging Face token to enable "
                          "Ask your data.",
                "evidence": [], "confidence": "low", "cannot_answer": True, "error": str(e)[:140]}
    return {"source": "unavailable", "question": q, "answer": "The model returned nothing usable.",
            "evidence": [], "confidence": "low", "cannot_answer": True}


DESCRIBE_SYS = """For each column you are given, write one short sentence saying what it
most likely represents in the real world, and flag anything suspicious about its values.
Return JSON only: {"columns":[{"name":..,"description":..,"suspicion":"" or one line}]}.
Base it strictly on the name, type, statistics and masked examples given."""


def describe_columns(payload: dict, provider, guard: EgressGuard | None = None) -> dict:
    cols = [{"name": c["name"], "type": c["inferred_type"], "means": c["semantic_type"],
             "distinct": c["n_unique"], "missing_pct": round(c["missing_rate"] * 100, 1),
             "examples": _examples(c), "flags": c["flags"]} for c in payload["columns"]]
    body = wrap_untrusted(json.dumps(cols, ensure_ascii=False, default=str)[:22000])
    if guard:
        guard.allow(sanctioned(payload)).check(DESCRIBE_SYS + body)
    try:
        out = _json(provider.chat(DESCRIBE_SYS, body))
        got = {c["name"]: c for c in out.get("columns", []) if c.get("name")}
        if got:
            return {"source": "model", "model": provider.status().model, "columns": got}
    except Exception as e:
        return {"source": "unavailable", "columns": {}, "error": str(e)[:140]}
    return {"source": "unavailable", "columns": {}}
