"""Phase 2 - The agents: semantic typer, issue detector, planner, critic.

Each agent is deterministic-first: rules produce a baseline, the LLM only refines.
That means the system works offline and degrades gracefully under rate limits,
and the LLM is never load-bearing for correctness.
"""
from __future__ import annotations
import difflib, json, re
from dataclasses import dataclass, field, asdict
from ..core.executor import Step
from ..core import ops as O
from .client import wrap_untrusted

SEV = {"critical": 5, "high": 4, "medium": 3, "low": 2, "info": 1}


@dataclass
class Issue:
    id: str
    column: str | None
    type: str
    severity: int
    title: str
    evidence: str
    n_affected: int = 0
    confidence: float = 0.9
    source: str = "rules"


# --------------------------------------------------------------- semantic typer
SEMANTIC_SYS = """You are a data semantics expert. Given column metadata (names, masked
samples, pattern statistics), state what each column MEANS in the real world.
Return JSON only: {"columns":[{"name":..,"semantic_type":..,"unit":..,"is_pii":true|false,
"note":..}]}. Never invent values. You are given no raw rows."""


def semantic_agent(profile: dict, client) -> dict:
    cols = [{"name": c["name"], "guess": c["semantic_type"], "type": c["inferred_type"],
             "samples": c["sample_masked"], "patterns": c["pattern_mix"], "n_unique": c["n_unique"]}
            for c in profile["columns"]]
    body = wrap_untrusted(json.dumps(cols, ensure_ascii=False)[:20000])
    try:
        out = client.complete(SEMANTIC_SYS, body)
    except Exception:
        out = {}
    refined = {c["name"]: c["semantic_type"] for c in profile["columns"]}
    for c in (out or {}).get("columns", []):
        if c.get("name") in refined and c.get("semantic_type"):
            refined[c["name"]] = str(c["semantic_type"])[:32]
    for c in profile["columns"]:
        c["semantic_type"] = refined[c["name"]]
    return profile


# --------------------------------------------------------------- issue detector
def _deaccent(v: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFD", str(v)) if unicodedata.category(ch) != "Mn")


def _fuzzy_groups(values, cutoff=0.86):
    """Find spelling variants of the same category (Algiers / algiers / Alger )."""
    canon, groups = [], {}
    for v in sorted(set(values), key=lambda x: -values.count(x)):
        key = re.sub(r"\s+", " ", str(v).strip().lower())
        hit = difflib.get_close_matches(key, canon, n=1, cutoff=cutoff)
        if hit:
            groups.setdefault(hit[0], []).append(v)
        else:
            canon.append(key)
            groups.setdefault(key, []).append(v)
    return {k: v for k, v in groups.items() if len(set(x.strip().lower() for x in v)) > 1 or len(set(v)) > 1}


def detect_issues(df, profile: dict, client=None) -> list[Issue]:
    issues, i = [], 0

    def add(**kw):
        nonlocal i
        i += 1
        issues.append(Issue(id=f"I{i:03d}", **kw))

    if profile["n_duplicate_rows"] > 0:
        add(column=None, type="duplicate_rows", severity=SEV["high"],
            title=f"{profile['n_duplicate_rows']} exactly duplicated rows",
            evidence=f"{profile['n_duplicate_rows']}/{profile['n_rows']} rows are byte-identical to another row",
            n_affected=profile["n_duplicate_rows"])

    for c in profile["columns"]:
        name, flags = c["name"], set(c["flags"])
        if c["missing_rate"] > 0:
            sev = SEV["critical"] if c["missing_rate"] > 0.5 else SEV["high"] if c["missing_rate"] > 0.2 else SEV["medium"]
            add(column=name, type="missing_values", severity=sev,
                title=f"{c['n_missing']} missing values in '{name}' ({c['missing_rate']:.1%})",
                evidence=f"nulls plus placeholder strings; {c['missing_rate']:.1%} of {c['n']} rows",
                n_affected=c["n_missing"])
        if "numbers_stored_as_text" in flags:
            add(column=name, type="wrong_type", severity=SEV["high"],
                title=f"'{name}' holds numbers stored as text",
                evidence=f"{max(c['pattern_mix'].values() or [0]):.0%} of values parse as numeric but dtype is text",
                n_affected=c["n"] - c["n_missing"])
        if "whitespace_padding" in flags:
            add(column=name, type="whitespace", severity=SEV["low"],
                title=f"Leading/trailing whitespace in '{name}'",
                evidence="values differ from their stripped form", n_affected=0)
        if "arabic_indic_digits" in flags:
            add(column=name, type="mixed_numerals", severity=SEV["high"],
                title=f"Arabic-Indic digits mixed with Western digits in '{name}'",
                evidence="values contain ٠-٩ which break numeric parsing and sorting", n_affected=0)
        if "casing_or_spacing_variants" in flags:
            vals = [str(v) for v in df[name].drop_nulls().head(5000).to_list()]
            groups = _fuzzy_groups(vals)
            if groups:
                ex = next(iter(groups.items()))
                add(column=name, type="inconsistent_categories", severity=SEV["high"],
                    title=f"'{name}' has {len(groups)} category groups written several ways",
                    evidence=f"e.g. {sorted(set(ex[1]))[:4]} all mean '{ex[0]}'",
                    n_affected=sum(len(v) for v in groups.values()))
        if "mixed_date_formats" in flags or ("mixed_formats" in flags and c["semantic_type"] in ("date", "datetime")):
            add(column=name, type="mixed_date_formats", severity=SEV["high"],
                title=f"'{name}' mixes several date formats",
                evidence=f"pattern mix {c['pattern_mix']}", n_affected=c["n"])
        if c["n_outliers"] > 0 and c["inferred_type"] == "numeric":
            rate = c["n_outliers"] / max(1, c["n"])
            add(column=name, type="outliers", severity=SEV["medium"] if rate > 0.01 else SEV["low"],
                title=f"{c['n_outliers']} outliers in '{name}'",
                evidence=f"outside IQR fence {c['outlier_bounds']}; min={c['min']} max={c['max']}",
                n_affected=c["n_outliers"])
        if "negative_where_unexpected" in flags:
            add(column=name, type="impossible_value", severity=SEV["critical"],
                title=f"Negative values in '{name}' where only positives make sense",
                evidence=f"min={c['min']} for a {c['semantic_type']} column", n_affected=0)
        if "constant" in flags:
            add(column=name, type="constant_column", severity=SEV["low"],
                title=f"'{name}' has a single value for every row",
                evidence="zero variance; carries no information", n_affected=c["n"])
        if c["is_pii"]:
            add(column=name, type="pii", severity=SEV["critical"],
                title=f"'{name}' contains personal data ({c['semantic_type']})",
                evidence="matched a PII pattern; excluded from model context and maskable on export",
                n_affected=c["n"] - c["n_missing"])
        if c["is_candidate_key"] and c["n_missing"] > 0:
            add(column=name, type="key_integrity", severity=SEV["high"],
                title=f"Key column '{name}' has missing values",
                evidence=f"{c['n_missing']} rows have no identifier", n_affected=c["n_missing"])
        if c["semantic_type"] == "identifier" and not c["is_candidate_key"] and c["unique_rate"] > 0.5:
            dupes = (c["n"] - c["n_missing"]) - c["n_unique"]
            if dupes > 0:
                add(column=name, type="duplicate_keys", severity=SEV["high"],
                    title=f"'{name}' looks like an ID but repeats {dupes} times",
                    evidence=f"{c['n_unique']} unique of {c['n'] - c['n_missing']} non-null",
                    n_affected=dupes)

    issues.sort(key=lambda x: (-x.severity, -x.n_affected))
    return issues


# --------------------------------------------------------------- planner
PLANNER_SYS = """You are a cautious data-cleaning planner. You receive a column profile and
a list of detected issues. Propose operations ONLY from the allowed operation list.
Return JSON only: {"steps":[{"issue_id":..,"op":..,"column":..,"params":{},"reason":..,
"confidence":0-1}]}. Prefer non-destructive operations. Never drop rows or columns unless
the column is constant or the value is impossible. You have no access to raw data."""


def plan(df, profile: dict, issues: list[Issue], client=None) -> list[Step]:
    by_name = {c["name"]: c for c in profile["columns"]}
    steps: list[Step] = []

    def add(op, col, params=None, reason="", conf=0.9, issue=None):
        steps.append(Step(op=op, column=col, params=params or {}, reason=reason,
                          confidence=conf, issue_id=issue))

    for iss in issues:
        c = by_name.get(iss.column) if iss.column else None
        t = iss.type
        if t == "whitespace":
            add("trim_whitespace", iss.column, reason="strip padding so values compare equal", issue=iss.id)
            add("collapse_spaces", iss.column, reason="normalize internal spacing", issue=iss.id)
        elif t == "mixed_numerals":
            add("normalize_digits", iss.column, reason="convert ٠-٩ to 0-9 so the column parses", issue=iss.id)
        elif t == "wrong_type":
            if c and c["semantic_type"] == "money":
                add("strip_currency", iss.column, reason="drop currency symbols, keep the amount", issue=iss.id)
            else:
                add("parse_numeric", iss.column, reason="cast text that is really numeric to float", issue=iss.id)
        elif t == "inconsistent_categories":
            vals = [str(v) for v in df[iss.column].drop_nulls().head(5000).to_list()]
            groups = _fuzzy_groups([_deaccent(v) for v in vals])
            mapping = {}
            for canon, members in groups.items():
                best = max(set(members), key=members.count).strip()
                best = best.title() if best.islower() or best.isupper() else best
                for m in set(members):
                    mapping[m.strip().lower()] = best
            add("trim_whitespace", iss.column, reason="prepare for canonicalization", issue=iss.id)
            add("strip_accents", iss.column,
                reason="fold diacritics so 'Bejaia' and 'Béjaïa' collapse to one category", issue=iss.id)
            add("map_values", iss.column, {"mapping": mapping},
                reason=f"merge {len(groups)} spelling variants onto their most common form", issue=iss.id)
        elif t == "mixed_date_formats":
            add("parse_date", iss.column, reason="parse all known formats to one ISO date type", issue=iss.id)
        elif t == "missing_values":
            if c and c["inferred_type"] == "numeric":
                add("fill_missing", iss.column, {"method": "median"},
                    reason="median imputation resists the outliers present in this column",
                    conf=0.6, issue=iss.id)
            elif c and c["semantic_type"] in ("category", "gender", "city", "country", "region_dz"):
                add("fill_missing", iss.column, {"method": "constant", "value": "Unknown"},
                    reason="explicit Unknown beats a silently guessed category", conf=0.7, issue=iss.id)
        elif t == "outliers" and c and c["outlier_bounds"]:
            lo, hi = c["outlier_bounds"]
            add("clip_outliers", iss.column, {"lower": lo, "upper": hi},
                reason="winsorize to the IQR fence - keeps the row, caps the extreme", conf=0.5, issue=iss.id)
        elif t == "impossible_value":
            add("clip_outliers", iss.column, {"lower": 0, "upper": None},
                reason=f"a {c['semantic_type'] if c else 'value'} cannot be negative", conf=0.75, issue=iss.id)
        elif t == "constant_column":
            add("drop_column", iss.column, reason="zero variance, carries no information",
                conf=0.8, issue=iss.id)
        elif t == "duplicate_rows":
            add("drop_duplicate_rows", None, reason="identical rows inflate every aggregate",
                conf=0.85, issue=iss.id)
        elif t == "duplicate_keys":
            add("deduplicate_by_key", iss.column, reason="keep the first record per identifier",
                conf=0.5, issue=iss.id)
        elif t == "pii":
            add("mask_pii", iss.column, {"semantic": c["semantic_type"] if c else "text"},
                reason="mask before export so the cleaned file is shareable", conf=0.6, issue=iss.id)
        elif t == "key_integrity":
            add("drop_rows_missing", iss.column, reason="rows without an identifier cannot be joined or traced",
                conf=0.5, issue=iss.id)

    for c in profile["columns"]:
        if c["semantic_type"] == "email":
            add("normalize_email", c["name"], reason="lowercase + trim for reliable matching", conf=0.95)
        if c["semantic_type"] in ("phone_dz", "phone"):
            add("normalize_phone_dz", c["name"], reason="one canonical +213 format", conf=0.8)
        clean = re.sub(r"[^0-9a-zA-Z]+", "_", c["name"]).strip("_").lower()
        if clean and clean != c["name"]:
            add("rename_column", c["name"], {"to": clean}, reason="snake_case for safe downstream use", conf=0.99)

    # Two issues can propose the same operation on the same column (an impossible
    # negative value and an IQR outlier both want clip_outliers). Merge them into one
    # step with the tightest bounds rather than applying the same op twice.
    merged: dict = {}
    for s_ in steps:
        k = (s_.op, s_.column)
        if k not in merged:
            merged[k] = s_
            continue
        prev = merged[k]
        if s_.op == "clip_outliers":
            def tighter(a, b, hi):
                vals = [v for v in (a, b) if v is not None]
                return (min(vals) if hi else max(vals)) if vals else None
            prev.params = {"lower": tighter(prev.params.get("lower"), s_.params.get("lower"), False),
                           "upper": tighter(prev.params.get("upper"), s_.params.get("upper"), True)}
            prev.reason = "clip to the tightest bound implied by every issue on this column"
            prev.confidence = min(prev.confidence, s_.confidence)
    steps = list(merged.values())

    # Ordering is correctness, not cosmetics: mask_pii before normalize_phone_dz would
    # normalize an already-masked string, and rename_column before anything else would
    # leave every later step pointing at a column name that no longer exists.
    ORDER = {"rename_column": 90, "mask_pii": 80, "drop_column": 70, "drop_duplicate_rows": 65,
             "deduplicate_by_key": 64, "drop_rows_missing": 63, "clip_outliers": 50,
             "fill_missing": 45, "map_values": 30, "strip_accents": 25, "parse_date": 22,
             "parse_numeric": 22, "strip_currency": 22, "parse_percent": 22,
             "normalize_phone_dz": 20, "normalize_email": 20, "normalize_digits": 10,
             "collapse_spaces": 6, "trim_whitespace": 5, "standardize_nulls": 4}
    steps.sort(key=lambda s: ORDER.get(s.op, 40))

    # LLM refinement of confidence + reasons (never adds ops outside the whitelist)
    if client is not None:
        payload = {"allowed_ops": [o["name"] for o in O.catalogue()],
                   "issues": [asdict(x) for x in issues[:40]],
                   "draft_steps": [asdict(s) for s in steps[:60]]}
        try:
            out = client.complete(PLANNER_SYS, wrap_untrusted(json.dumps(payload, ensure_ascii=False)[:30000]))
            for s in (out or {}).get("steps", []):
                if s.get("op") in O.OPS:
                    for existing in steps:
                        if existing.op == s["op"] and existing.column == s.get("column"):
                            existing.reason = s.get("reason", existing.reason)
                            existing.confidence = float(s.get("confidence", existing.confidence))
        except Exception:
            pass
    return steps


# --------------------------------------------------------------- critic
CRITIC_SYS = """You are an adversarial reviewer whose job is to BLOCK data-destroying steps.
For each proposed step decide verdict = approve | flag | block, with a one-line reason.
Block anything that deletes rows/columns holding real information, imputes a column that is
mostly missing, or removes outliers that could be genuine. Return JSON only:
{"reviews":[{"op":..,"column":..,"verdict":..,"reason":..}]}."""


@dataclass
class Review:
    op: str
    column: str | None
    verdict: str
    reason: str
    rule: str = ""


def critic(profile: dict, steps: list[Step], client=None) -> list[Review]:
    by_name = {c["name"]: c for c in profile["columns"]}
    reviews: list[Review] = []
    for s in steps:
        c = by_name.get(s.column) if s.column else None
        verdict, reason, rule = "approve", "non-destructive and reversible", "safe_op"

        if s.risk == O.DESTRUCTIVE:
            verdict, reason, rule = "flag", "removes data - needs a human", "destructive_default"
        if s.op == "drop_column" and c and not c["is_constant"]:
            verdict, reason, rule = "block", "column is not constant; dropping loses information", "no_drop_informative"
        if s.op == "drop_rows_missing" and c and c["missing_rate"] > 0.05:
            verdict, reason, rule = "block", (f"would delete {c['missing_rate']:.1%} of all rows"), "row_loss_cap"
        if s.op == "remove_outliers":
            verdict, reason, rule = "block", "prefer clipping; outliers are often the real signal", "prefer_winsorize"
        if s.op == "fill_missing" and c and c["missing_rate"] > 0.4:
            verdict, reason, rule = "block", (f"{c['missing_rate']:.0%} missing - imputation would invent "
                                              "most of the column"), "imputation_ceiling"
        if s.op == "fill_missing" and c and c["is_candidate_key"]:
            verdict, reason, rule = "block", "never impute an identifier", "no_impute_keys"
        if s.op == "deduplicate_by_key" and c and c["unique_rate"] < 0.9:
            verdict, reason, rule = "flag", "many repeats - may be a legitimate one-to-many table", "maybe_not_a_key"
        if s.op == "clip_outliers" and c and c["n_outliers"] / max(1, c["n"]) > 0.1:
            verdict, reason, rule = "flag", ">10% of rows sit outside the fence - the distribution may be skewed, "\
                                            "not dirty", "fat_tail"
        reviews.append(Review(s.op, s.column, verdict, reason, rule))

    if client is not None:
        try:
            payload = {"steps": [asdict(s) for s in steps[:60]],
                       "columns": [{k: c[k] for k in ("name", "semantic_type", "missing_rate",
                                                      "n_unique", "unique_rate", "n_outliers")}
                                   for c in profile["columns"]]}
            out = client.complete(CRITIC_SYS, wrap_untrusted(json.dumps(payload, ensure_ascii=False)[:30000]))
            idx = {(r.op, r.column): r for r in reviews}
            for r in (out or {}).get("reviews", []):
                key = (r.get("op"), r.get("column"))
                if key in idx and r.get("verdict") in ("approve", "flag", "block"):
                    # the LLM may only make a review STRICTER, never looser
                    order = {"approve": 0, "flag": 1, "block": 2}
                    if order[r["verdict"]] > order[idx[key].verdict]:
                        idx[key].verdict = r["verdict"]
                        idx[key].reason = r.get("reason", idx[key].reason)
                        idx[key].rule = "llm_critic"
        except Exception:
            pass
    return reviews


def gate(steps: list[Step], reviews: list[Review]) -> list[Step]:
    """Apply critic verdicts: approve -> auto if safe, flag -> needs human, block -> off."""
    idx = {(r.op, r.column): r for r in reviews}
    for s in steps:
        r = idx.get((s.op, s.column))
        if r is None:
            continue
        if r.verdict == "block":
            s.approved = False
        elif r.verdict == "flag":
            s.approved = None if s.risk == O.SAFE else False
        else:
            s.approved = True if s.risk == O.SAFE else None
    return steps
