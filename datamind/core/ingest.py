"""Phase 1 - Ingestion. Format/encoding/delimiter/header sniffing -> Polars DataFrame."""
from __future__ import annotations
import csv, io, json, os, re
from dataclasses import dataclass, field
from pathlib import Path
import polars as pl

PLACEHOLDER_NULLS = ["", " ", "NA", "N/A", "n/a", "na", "null", "NULL", "None", "none",
                     "-", "--", "?", "??", "nan", "NaN", "#N/A", "#NULL!", "missing", "unknown", "UNKNOWN"]


@dataclass
class IngestReport:
    path: str
    fmt: str
    encoding: str = "utf-8"
    delimiter: str | None = None
    header_row: int = 0
    sheet: str | None = None
    n_rows: int = 0
    n_cols: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self): return self.__dict__.copy()


def _sniff_encoding(path: Path) -> str:
    raw = path.read_bytes()[:200_000]
    if raw.startswith(b"\xef\xbb\xbf"): return "utf-8-sig"
    for enc in ("utf-8", "utf-16", "cp1252", "latin-1"):
        try:
            raw.decode(enc); return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except Exception:
        counts = {d: sample.count(d) for d in ",;\t|"}
        return max(counts, key=counts.get) or ","


def _find_header_row(lines: list[str], delim: str, max_scan: int = 12) -> int:
    """Skip title/blank rows produced by Excel exports: pick the first row whose
    field-count matches the modal field-count of the following rows."""
    counts = [len(l.split(delim)) for l in lines[:max_scan] if l.strip()]
    if not counts: return 0
    modal = max(set(counts), key=counts.count)
    for i, l in enumerate(lines[:max_scan]):
        if l.strip() and len(l.split(delim)) == modal:
            return i
    return 0


def load(path: str | Path) -> tuple[pl.DataFrame, IngestReport]:
    path = Path(path)
    ext = path.suffix.lower()
    rep = IngestReport(path=str(path), fmt=ext.lstrip("."))

    if ext in (".csv", ".txt", ".tsv"):
        rep.encoding = _sniff_encoding(path)
        text = path.read_text(encoding=rep.encoding, errors="replace")
        lines = text.splitlines()
        rep.delimiter = "\t" if ext == ".tsv" else _sniff_delimiter("\n".join(lines[:50]))
        rep.header_row = _find_header_row(lines, rep.delimiter)
        if rep.header_row: rep.notes.append(f"skipped {rep.header_row} preamble row(s) before the header")
        body = "\n".join(lines[rep.header_row:])
        df = pl.read_csv(io.StringIO(body), separator=rep.delimiter, infer_schema_length=0,
                         null_values=PLACEHOLDER_NULLS, truncate_ragged_lines=True, ignore_errors=True)
    elif ext in (".xlsx", ".xls"):
        import pandas as pd
        xl = pd.ExcelFile(path)
        rep.sheet = xl.sheet_names[0]
        if len(xl.sheet_names) > 1:
            rep.notes.append(f"{len(xl.sheet_names)} sheets found; loaded '{rep.sheet}'")
        pdf = xl.parse(rep.sheet, dtype=str)
        pdf.columns = [str(c) for c in pdf.columns]
        df = pl.from_pandas(pdf.astype(str)).with_columns(
            [pl.col(c).replace(PLACEHOLDER_NULLS + ["None"], None) for c in pdf.columns])
    elif ext == ".json":
        raw = json.loads(path.read_text(encoding=_sniff_encoding(path)))
        if isinstance(raw, dict):
            raw = next((v for v in raw.values() if isinstance(v, list)), [raw])
        df = pl.DataFrame([{k: (None if v is None else str(v)) for k, v in r.items()} for r in raw])
    elif ext == ".parquet":
        df = pl.read_parquet(path).cast(pl.Utf8)
    else:
        raise ValueError(f"unsupported format: {ext}")

    df.columns = [c.strip() if c.strip() else f"column_{i}" for i, c in enumerate(df.columns)]
    seen: dict[str, int] = {}
    fixed = []
    for c in df.columns:
        if c in seen:
            seen[c] += 1; fixed.append(f"{c}_{seen[c]}"); rep.notes.append(f"duplicate header '{c}' renamed")
        else:
            seen[c] = 0; fixed.append(c)
    df.columns = fixed
    rep.n_rows, rep.n_cols = df.height, df.width
    return df, rep
