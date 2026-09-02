"""Data connectors — pull a table from somewhere other than a local upload.

Everything here is chosen to work without a payment card: public URLs, local
database files, SQL connection strings the user already owns, Hugging Face
datasets (free account), and published Google Sheets. Nothing requires a billing
relationship with a cloud vendor.
"""
from __future__ import annotations
import io, os, re, tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from urllib.parse import urlparse

import polars as pl

MAX_BYTES = 200 * 1024 * 1024


@dataclass
class Connector:
    id: str
    label: str
    detail: str
    fields: list          # [{name, label, placeholder, required, type}]
    available: bool = True
    reason: str = ""

    def to_dict(self):
        return asdict(self)


def _f(name, label, placeholder="", required=True, type="text"):
    return {"name": name, "label": label, "placeholder": placeholder,
            "required": required, "type": type}


def catalogue() -> list[dict]:
    def has(mod):
        try:
            __import__(mod); return True
        except Exception:
            return False

    return [
        Connector("url", "Public URL",
                  "Any http(s) link to a CSV, TSV, JSON, Parquet or Excel file.",
                  [_f("url", "File URL", "https://example.com/data.csv")]).to_dict(),
        Connector("gsheet", "Google Sheet",
                  "A sheet published to the web, or any sheet link you can open without "
                  "signing in. No Google Cloud account, no API key.",
                  [_f("url", "Sheet URL", "https://docs.google.com/spreadsheets/d/…"),
                   _f("gid", "Tab id (gid)", "0", required=False)]).to_dict(),
        Connector("sqlite", "SQLite file",
                  "A .db or .sqlite file already on this machine.",
                  [_f("path", "File path", "C:\\data\\app.db"),
                   _f("query", "SQL", "SELECT * FROM orders LIMIT 100000")]).to_dict(),
        Connector("postgres", "PostgreSQL",
                  "Any Postgres you can already reach — local, Supabase, Neon, RDS.",
                  [_f("dsn", "Connection string", "postgresql://user:pass@host:5432/db",
                      type="password"),
                   _f("query", "SQL", "SELECT * FROM public.orders LIMIT 100000")],
                  available=has("psycopg") or has("psycopg2") or has("connectorx"),
                  reason="pip install connectorx").to_dict(),
        Connector("mysql", "MySQL / MariaDB",
                  "Same idea as Postgres, for MySQL-compatible databases.",
                  [_f("dsn", "Connection string", "mysql://user:pass@host:3306/db",
                      type="password"),
                   _f("query", "SQL", "SELECT * FROM orders LIMIT 100000")],
                  available=has("connectorx"), reason="pip install connectorx").to_dict(),
        Connector("huggingface", "Hugging Face dataset",
                  "Any dataset on the Hub. Free account, no card.",
                  [_f("repo", "Dataset id", "scikit-learn/iris"),
                   _f("split", "Split / file", "train", required=False)]).to_dict(),
    ]


# ─────────────────────────────────────────────────────────────── loaders
def _download(url: str, suffix: str) -> Path:
    import requests
    with requests.get(url, stream=True, timeout=60,
                      headers={"User-Agent": "DataMind/1.0"}) as r:
        r.raise_for_status()
        tmp = Path(tempfile.mkdtemp()) / f"download{suffix}"
        size = 0
        with tmp.open("wb") as f:
            for chunk in r.iter_content(1 << 20):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("that file is larger than 200 MB")
                f.write(chunk)
    return tmp


def _suffix_for(url: str) -> str:
    ext = Path(urlparse(url).path).suffix.lower()
    return ext if ext in (".csv", ".tsv", ".txt", ".json", ".parquet", ".xlsx", ".xls") else ".csv"


def fetch(kind: str, params: dict, workdir: Path) -> tuple[Path, str]:
    """Returns (local file path, human-readable source name)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    if kind == "url":
        url = params["url"].strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError("that is not an http(s) URL")
        src = _download(url, _suffix_for(url))
        dest = workdir / (Path(urlparse(url).path).name or "download.csv")
        dest.write_bytes(src.read_bytes())
        return dest, url

    if kind == "gsheet":
        url = params["url"].strip()
        m = re.search(r"/spreadsheets/d/([A-Za-z0-9-_]+)", url)
        if not m:
            raise ValueError("that does not look like a Google Sheets link")
        gid = (params.get("gid") or "0").strip() or "0"
        csv_url = (f"https://docs.google.com/spreadsheets/d/{m.group(1)}"
                   f"/export?format=csv&gid={gid}")
        src = _download(csv_url, ".csv")
        dest = workdir / "google_sheet.csv"
        dest.write_bytes(src.read_bytes())
        return dest, f"Google Sheet {m.group(1)[:10]}…"

    if kind == "sqlite":
        import sqlite3
        path = Path(params["path"].strip().strip('"'))
        if not path.exists():
            raise ValueError(f"no file at {path}")
        con = sqlite3.connect(str(path))
        try:
            df = pl.read_database(params.get("query") or "SELECT name FROM sqlite_master", con)
        finally:
            con.close()
        dest = workdir / f"{path.stem}.csv"
        df.write_csv(dest)
        return dest, f"{path.name} ({df.height:,} rows)"

    if kind in ("postgres", "mysql"):
        dsn, query = params["dsn"].strip(), params["query"].strip()
        try:
            import connectorx  # noqa: F401
            df = pl.read_database_uri(query, dsn)
        except ImportError:
            raise ValueError("install connectorx to use SQL connectors:  pip install connectorx")
        dest = workdir / "query_result.csv"
        df.write_csv(dest)
        host = urlparse(dsn).hostname or kind
        return dest, f"{kind} @ {host} ({df.height:,} rows)"

    if kind == "huggingface":
        repo = params["repo"].strip()
        split = (params.get("split") or "train").strip()
        for tmpl in (f"https://huggingface.co/api/datasets/{repo}/parquet/default/{split}/0.parquet",
                     f"https://huggingface.co/datasets/{repo}/resolve/main/{split}.csv",
                     f"https://huggingface.co/datasets/{repo}/resolve/main/{split}.parquet"):
            try:
                src = _download(tmpl, Path(tmpl).suffix)
                dest = workdir / f"{repo.replace('/', '_')}{Path(tmpl).suffix}"
                dest.write_bytes(src.read_bytes())
                return dest, f"🤗 {repo} · {split}"
            except Exception:
                continue
        raise ValueError(f"could not find a downloadable {split} split for {repo}")

    raise ValueError(f"unknown connector: {kind}")
