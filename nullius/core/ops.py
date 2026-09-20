"""Phase 1 - The operation DSL.

This is the security boundary. A planning agent can ONLY emit operations named in
OPS. It cannot express "run this shell command" or "eval this Python", because the
executor never interprets agent text as code - it looks up a name in this table.
"""
from __future__ import annotations
import re, unicodedata
import polars as pl
from .profile import DIGIT_MAP, _to_float

SAFE, RISKY, DESTRUCTIVE = "safe", "risky", "destructive"
OPS: dict[str, dict] = {}


def op(name, risk, desc):
    def deco(fn):
        OPS[name] = {"fn": fn, "risk": risk, "desc": desc, "name": name}
        return fn
    return deco


def _s(df, c):
    return df[c].cast(pl.Utf8, strict=False)


# ---------------------------------------------------------------- safe ops
@op("trim_whitespace", SAFE, "Strip leading/trailing whitespace")
def _trim(df, c, **k):
    return df.with_columns(_s(df, c).str.strip_chars().alias(c))


@op("collapse_spaces", SAFE, "Collapse runs of internal whitespace to one space")
def _collapse(df, c, **k):
    return df.with_columns(_s(df, c).str.replace_all(r"\s+", " ").alias(c))


@op("standardize_nulls", SAFE, "Convert placeholder strings (N/A, -, ?, unknown) to real nulls")
def _nulls(df, c, **k):
    ph = ["", "na", "n/a", "null", "none", "-", "--", "?", "??", "nan", "missing", "unknown", "#n/a"]
    return df.with_columns(
        pl.when(_s(df, c).str.strip_chars().str.to_lowercase().is_in(ph))
        .then(None).otherwise(_s(df, c)).alias(c))


@op("normalize_digits", SAFE, "Convert Arabic-Indic/Persian digits to Western 0-9")
def _digits(df, c, **k):
    return df.with_columns(
        _s(df, c).map_elements(lambda v: None if v is None else str(v).translate(DIGIT_MAP),
                               return_dtype=pl.Utf8).alias(c))


@op("normalize_case", SAFE, "Standardize text case (title/upper/lower)")
def _case(df, c, mode="title", **k):
    s = _s(df, c)
    s = s.str.to_uppercase() if mode == "upper" else s.str.to_lowercase() if mode == "lower" else s.str.to_titlecase()
    return df.with_columns(s.alias(c))


@op("strip_accents", SAFE, "Remove diacritics so 'Béjaïa' and 'Bejaia' match")
def _accents(df, c, **k):
    def f(v):
        if v is None: return None
        return "".join(ch for ch in unicodedata.normalize("NFD", str(v)) if unicodedata.category(ch) != "Mn")
    return df.with_columns(_s(df, c).map_elements(f, return_dtype=pl.Utf8).alias(c))


@op("parse_numeric", SAFE, "Convert text that is really a number (currency, thousands separators) to float")
def _num(df, c, **k):
    return df.with_columns(
        _s(df, c).map_elements(lambda v: None if v is None else _to_float(v), return_dtype=pl.Float64).alias(c))


@op("strip_currency", SAFE, "Remove currency symbols/codes, keep the number")
def _cur(df, c, **k):
    return _num(df, c)


@op("parse_percent", SAFE, "Convert '45%' to 0.45")
def _pct(df, c, **k):
    def f(v):
        x = _to_float(v)
        return None if x is None else x / 100.0
    return df.with_columns(_s(df, c).map_elements(f, return_dtype=pl.Float64).alias(c))


@op("parse_date", SAFE, "Parse mixed date formats to a single ISO date type")
def _date(df, c, **k):
    fmts = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y",
            "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M", "%b %d, %Y", "%d %b %Y"]
    from datetime import datetime, date as _d
    def f(v):
        if v is None: return None
        t = str(v).strip()
        for fmt in fmts:
            try: return datetime.strptime(t, fmt).date()
            except ValueError: continue
        return None
    return df.with_columns(_s(df, c).map_elements(f, return_dtype=pl.Date).alias(c))


@op("standardize_boolean", SAFE, "Map yes/no/oui/1/0 variants to true/false")
def _bool(df, c, **k):
    t = {"true", "yes", "y", "oui", "vrai", "1"}
    f = {"false", "no", "n", "non", "faux", "0"}
    def g(v):
        if v is None: return None
        s = str(v).strip().lower()
        return True if s in t else False if s in f else None
    return df.with_columns(_s(df, c).map_elements(g, return_dtype=pl.Boolean).alias(c))


@op("normalize_email", SAFE, "Lowercase and trim email addresses")
def _email(df, c, **k):
    return df.with_columns(_s(df, c).str.strip_chars().str.to_lowercase().alias(c))


@op("normalize_phone_dz", SAFE, "Normalize Algerian phone numbers to +213XXXXXXXXX")
def _phone(df, c, **k):
    def f(v):
        if v is None: return None
        d = re.sub(r"\D", "", str(v).translate(DIGIT_MAP))
        if d.startswith("00213"): d = d[5:]
        elif d.startswith("213"): d = d[3:]
        elif d.startswith("0"): d = d[1:]
        return "+213" + d if len(d) == 9 else str(v).strip()
    return df.with_columns(_s(df, c).map_elements(f, return_dtype=pl.Utf8).alias(c))


@op("map_values", SAFE, "Canonicalize spelling variants via an explicit mapping")
def _map(df, c, mapping=None, **k):
    mapping = mapping or {}
    def f(v):
        if v is None: return None
        return mapping.get(str(v).strip().lower(), v)
    return df.with_columns(_s(df, c).map_elements(f, return_dtype=pl.Utf8).alias(c))


@op("rename_column", SAFE, "Rename a column to a clean snake_case name")
def _rename(df, c, to=None, **k):
    return df.rename({c: to}) if to and to != c else df


@op("cast_type", SAFE, "Cast a column to an explicit type")
def _cast(df, c, to="Utf8", **k):
    t = {"Utf8": pl.Utf8, "Float64": pl.Float64, "Int64": pl.Int64, "Boolean": pl.Boolean}.get(to, pl.Utf8)
    return df.with_columns(df[c].cast(t, strict=False).alias(c))


# ---------------------------------------------------------------- risky ops
@op("fill_missing", RISKY, "Impute missing values (median/mean/mode/constant/ffill)")
def _fill(df, c, method="median", value=None, **k):
    s = df[c]
    if method == "constant":
        return df.with_columns(s.fill_null(value).alias(c))
    if method == "ffill":
        return df.with_columns(s.fill_null(strategy="forward").alias(c))
    if method == "mode":
        m = s.drop_nulls().mode()
        return df.with_columns(s.fill_null(m[0] if len(m) else value).alias(c))
    num = s.cast(pl.Float64, strict=False)
    v = num.median() if method == "median" else num.mean()
    return df.with_columns(s.cast(pl.Float64, strict=False).fill_null(v).alias(c))


@op("clip_outliers", RISKY, "Winsorize values outside the IQR fence to the fence (keeps rows)")
def _clip(df, c, lower=None, upper=None, **k):
    return df.with_columns(df[c].cast(pl.Float64, strict=False).clip(lower, upper).alias(c))


@op("drop_duplicate_rows", RISKY, "Remove exactly duplicated rows")
def _dedup(df, c=None, **k):
    return df.unique(keep="first", maintain_order=True)


@op("deduplicate_by_key", RISKY, "Keep the first row per key column value")
def _dedup_key(df, c, **k):
    return df.unique(subset=[c], keep="first", maintain_order=True)


# ---------------------------------------------------------------- destructive
@op("drop_column", DESTRUCTIVE, "Remove a column entirely")
def _dropcol(df, c, **k):
    return df.drop(c) if c in df.columns else df


@op("drop_rows_missing", DESTRUCTIVE, "Delete rows where this column is null")
def _droprows(df, c, **k):
    return df.filter(df[c].is_not_null())


@op("remove_outliers", DESTRUCTIVE, "Delete rows outside the IQR fence")
def _rmout(df, c, lower=None, upper=None, **k):
    v = df[c].cast(pl.Float64, strict=False)
    return df.filter((v.is_null()) | ((v >= lower) & (v <= upper)))


@op("mask_pii", SAFE, "Irreversibly mask a PII column in the exported output")
def _maskpii(df, c, semantic="text", **k):
    from .profile import mask as _m
    return df.with_columns(_s(df, c).map_elements(lambda v: _m(v, semantic), return_dtype=pl.Utf8).alias(c))


def risk_of(name: str) -> str:
    return OPS.get(name, {}).get("risk", DESTRUCTIVE)


def catalogue():
    return [{"name": k, "risk": v["risk"], "desc": v["desc"]} for k, v in sorted(OPS.items())]
