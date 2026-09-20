"""Phase 1 - Profiler. Pure code, no LLM. Produces the ONLY object agents ever see."""
from __future__ import annotations
import re, statistics
from dataclasses import dataclass, field, asdict
import polars as pl

ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
WESTERN = "0123456789"
DIGIT_MAP = str.maketrans(ARABIC_DIGITS + PERSIAN_DIGITS, WESTERN * 2)

PATTERNS = {
    "email":    re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$"),
    "url":      re.compile(r"^https?://\S+$", re.I),
    "iban":     re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9 ]{10,30}$", re.I),
    "uuid":     re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I),
    "ip":       re.compile(r"^\d{1,3}(\.\d{1,3}){3}$"),
    "percent":  re.compile(r"^-?[\d.,]+\s*%$"),
    "currency": re.compile(r"^\s*[$€£¥]\s*[\d.,]+$|^[\d.,]+\s*(DA|DZD|USD|EUR|MAD|TND)\s*$", re.I),
    "datetime": re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}[ T]\d{1,2}:\d{2}"),
    "date":     re.compile(r"^\s*\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\s*$"),
    "boolean":  re.compile(r"^(true|false|yes|no|y|n|oui|non|vrai|faux)$", re.I),
    "numeric":  re.compile(r"^-?[\d\s,.’']+$"),
    "phone_dz": re.compile(r"^(\+?213|00213|0)\s?[5-7]\d{2}[\s.-]?\d{2}[\s.-]?\d{2}[\s.-]?\d{2}$"),
    "phone":    re.compile(r"^(\+|00)?[\d\s().-]{7,20}$"),
}

PHONE_TYPES = ("phone", "phone_dz")


def _is_phone_like(s: str) -> bool:
    """Guard the loose phone pattern: real phone numbers carry 9-15 digits and an
    international or trunk prefix. Without this, '2025-03-14' and '1234.56' match."""
    d = re.sub(r"\D", "", s)
    return 9 <= len(d) <= 15 and (s.startswith("+") or s.startswith("00") or s.startswith("0"))

PII_TYPES = {"email", "phone", "phone_dz", "iban", "uuid", "ip", "person_name", "address"}

NAME_HINTS = [
    ("email", "email"), ("mail", "email"), ("phone", "phone"), ("tel", "phone"), ("mobile", "phone"),
    ("address", "address"), ("adresse", "address"), ("name", "person_name"), ("nom", "person_name"),
    ("client", "person_name"), ("customer", "person_name"), ("salary", "money"), ("price", "money"),
    ("amount", "money"), ("montant", "money"), ("revenue", "money"), ("cost", "money"), ("total", "money"),
    ("date", "date"), ("created", "date"), ("wilaya", "region_dz"), ("city", "city"), ("ville", "city"),
    ("country", "country"), ("pays", "country"), ("age", "age"), ("gender", "gender"), ("sexe", "gender"),
    ("qty", "quantity"), ("quantity", "quantity"), ("id", "identifier"), ("code", "identifier"), ("ref", "identifier"),
]

DZ_WILAYAS = {"alger", "algiers", "oran", "constantine", "annaba", "blida", "batna", "setif", "sétif",
              "djelfa", "sidi bel abbes", "biskra", "tebessa", "tlemcen", "bejaia", "béjaïa",
              "tizi ouzou", "skikda", "chlef", "mostaganem", "bordj bou arreridj", "ouargla", "adrar"}


@dataclass
class ColumnProfile:
    name: str
    inferred_type: str = "string"
    semantic_type: str = "unknown"
    is_pii: bool = False
    n: int = 0
    n_missing: int = 0
    missing_rate: float = 0.0
    n_unique: int = 0
    unique_rate: float = 0.0
    is_constant: bool = False
    is_candidate_key: bool = False
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    n_outliers: int = 0
    outlier_bounds: list | None = None
    top_values: list = field(default_factory=list)
    sample_masked: list = field(default_factory=list)
    pattern_mix: dict = field(default_factory=dict)
    flags: list = field(default_factory=list)


def mask(v, sem: str) -> str:
    """Irreversible masking applied before any value can reach an agent."""
    if v is None:
        return "∅"
    v = str(v)
    if sem == "email":
        u, at, d = v.partition("@")
        return (u[:1] + "***@" + d) if at else "***"
    if sem in ("phone", "phone_dz"):
        return v[:4] + "*" * max(0, len(v) - 6) + v[-2:]
    if sem in ("iban", "uuid", "identifier"):
        return (v[:3] + "…" + v[-2:]) if len(v) > 6 else "***"
    if sem in ("person_name", "address"):
        return " ".join(w[:1] + "." for w in v.split()[:3]) or "***"
    return v if len(v) <= 28 else v[:25] + "…"


def _classify(values, colname):
    mix = {}
    for v in values:
        s = str(v).strip()
        hit = "other"
        for name, rx in PATTERNS.items():
            if rx.match(s):
                if name in PHONE_TYPES and not _is_phone_like(s):
                    continue
                hit = name
                break
        mix[hit] = mix.get(hit, 0) + 1
    total = max(1, sum(mix.values()))
    mix = {k: round(v / total, 3) for k, v in sorted(mix.items(), key=lambda x: -x[1])}
    dominant = next(iter(mix), "other")
    low = colname.lower()
    tokens = set(re.split(r"[^a-z0-9]+", low)) - {""}
    if tokens & {"id", "code", "ref", "reference", "sku", "uuid"} and not tokens & {"email", "mail", "phone", "tel"}:
        return "identifier", mix
    for hint, sem in sorted(NAME_HINTS, key=lambda h: -len(h[0])):
        if hint in tokens or (len(hint) > 4 and hint in low):
            if sem in ("money", "quantity", "age") and dominant in ("numeric", "currency", "other"):
                return sem, mix
            if sem == "date" and dominant in ("date", "datetime", "numeric", "other"):
                return sem, mix
            if sem in ("person_name", "address", "city", "country", "region_dz", "gender", "identifier", "email", "phone"):
                return sem, mix
    if dominant in ("email", "url", "phone_dz", "phone", "iban", "uuid", "ip",
                    "boolean", "percent", "currency", "date", "datetime"):
        return dominant, mix
    if dominant == "numeric":
        return "number", mix
    if {str(v).strip().lower() for v in values[:300]} & DZ_WILAYAS:
        return "region_dz", mix
    uniq = len(set(values))
    return ("category" if uniq <= max(20, len(values) * 0.05) else "text"), mix


CURRENCY_WORDS = re.compile(r"\b(DA|DZD|USD|EUR|MAD|TND|EURO|DOLLAR)\b", re.I)


def _to_float(v):
    """Parse a value that is *meant* to be a number. Anything carrying letters other
    than a currency code is not a number - without this guard an email address like
    'a.b12@example.dz' strips down to '12' and gets read as numeric."""
    t = str(v).translate(DIGIT_MAP).strip()
    if "@" in t:
        return None
    t = CURRENCY_WORDS.sub("", t)
    if re.search(r"[A-Za-z؀-ۿ]", t):
        return None
    t = t.strip()
    t = t.replace(" ", "").replace(" ", "")
    t = re.sub(r"[^\d.,\-]", "", t)
    if t.count(",") and t.count("."):
        t = t.replace(",", "")
    else:
        t = t.replace(",", ".")
    if t.count(".") > 1:
        head, _, tail = t.rpartition(".")
        t = head.replace(".", "") + "." + tail
    t = t[0] + t[1:].replace("-", "") if t else t
    if t in ("", "-", ".", "-."):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def profile_frame(df: pl.DataFrame, sample_cap: int = 20000) -> dict:
    cols = []
    n = df.height
    for name in df.columns:
        s = df[name]
        cp = ColumnProfile(name=name, n=n)
        cp.n_missing = int(s.null_count())
        cp.missing_rate = round(cp.n_missing / n, 4) if n else 0.0
        nonnull = [v for v in s.head(sample_cap).to_list() if v is not None and str(v).strip() != ""]
        cp.n_unique = int(s.n_unique())
        cp.unique_rate = round(cp.n_unique / n, 4) if n else 0.0
        cp.is_constant = cp.n_unique <= 1
        cp.is_candidate_key = n > 0 and cp.n_unique == (n - cp.n_missing) and cp.unique_rate > 0.95
        cp.semantic_type, cp.pattern_mix = _classify(nonnull, name) if nonnull else ("empty", {})
        cp.is_pii = cp.semantic_type in PII_TYPES

        nums = [x for x in (_to_float(v) for v in nonnull) if x is not None]
        ratio = len(nums) / max(1, len(nonnull))
        if ratio > 0.9 and cp.semantic_type not in ("identifier", "phone", "phone_dz", "date", "datetime", "uuid"):
            cp.inferred_type = "numeric"
            cp.min, cp.max = min(nums), max(nums)
            cp.mean = round(statistics.fmean(nums), 4)
            cp.median = round(statistics.median(nums), 4)
            cp.std = round(statistics.pstdev(nums), 4) if len(nums) > 1 else 0.0
            q = sorted(nums)
            k = len(q)
            q1, q3 = q[max(0, k // 4)], q[min(k - 1, (3 * k) // 4)]
            iqr = q3 - q1
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            cp.outlier_bounds = [round(lo, 4), round(hi, 4)]
            cp.n_outliers = sum(1 for x in nums if x < lo or x > hi)
            if str(s.dtype) == "String":
                cp.flags.append("numbers_stored_as_text")
        elif cp.semantic_type in ("date", "datetime"):
            cp.inferred_type = "datetime"

        vc = s.drop_nulls().value_counts(sort=True).head(8)
        cp.top_values = [{"value": mask(r[0], cp.semantic_type), "count": int(r[1])} for r in vc.rows()]
        cp.sample_masked = [mask(v, cp.semantic_type) for v in nonnull[:5]]

        raw = [str(v) for v in nonnull]
        if any(v != v.strip() for v in raw):
            cp.flags.append("whitespace_padding")
        if any(any(ch in ARABIC_DIGITS for ch in v) for v in raw):
            cp.flags.append("arabic_indic_digits")
        if cp.semantic_type in ("category", "text", "city", "country", "region_dz", "gender"):
            if len({v.strip().lower() for v in raw}) < len(set(raw)):
                cp.flags.append("casing_or_spacing_variants")
        if len(cp.pattern_mix) > 2 and max(cp.pattern_mix.values()) < 0.9:
            cp.flags.append("mixed_formats")
        if cp.semantic_type in ("date", "datetime") and raw:
            # '2024-12-17' and '16/07/2024' both match the date pattern, so pattern_mix
            # cannot see the difference. Compare digit-shapes instead.
            shapes = {re.sub(r"\d", "9", v.strip()) for v in raw[:2000]}
            if len(shapes) > 1:
                cp.flags.append("mixed_date_formats")
        if cp.is_constant:
            cp.flags.append("constant")
        if cp.missing_rate > 0.4:
            cp.flags.append("mostly_missing")
        if cp.semantic_type in ("money", "quantity", "age") and cp.min is not None and cp.min < 0:
            cp.flags.append("negative_where_unexpected")
        cols.append(cp)

    return {
        "n_rows": n,
        "n_cols": df.width,
        "n_duplicate_rows": int(n - df.n_unique()),
        "columns": [asdict(c) for c in cols],
        "pii_columns": [c.name for c in cols if c.is_pii],
    }
