"""FastAPI app.  python -m datamind.server   ->  http://127.0.0.1:8000"""
from __future__ import annotations
import shutil, uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile, Form
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import orchestrator as orch, payload as PL
from .core import ops as O

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
WORK = ROOT / "out" / "sessions"
WORK.mkdir(parents=True, exist_ok=True)
ALLOWED = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".parquet"}
MAX_BYTES = 100 * 1024 * 1024

app = FastAPI(title="DataMind")
SESSIONS: dict[str, dict] = {}


def _build(sid, target=None, approvals=None):
    st = SESSIONS[sid]
    clean, r = orch.execute(st["state"], approvals=approvals, target=target, outdir=st["dir"])
    st["clean"], st["result"], st["target"] = clean, r, target
    d = PL.build(clean, st["state"]["df"], r)
    d["sid"] = sid
    d["ops_catalogue"] = O.catalogue()
    return d


@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB / "index.html").read_text(encoding="utf-8")


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), target: str = Form(default="")):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Use CSV, TSV, Excel, JSON or Parquet.")
    sid = uuid.uuid4().hex[:12]
    sdir = WORK / sid
    sdir.mkdir(parents=True, exist_ok=True)
    dest = sdir / Path(file.filename).name
    size = 0
    with dest.open("wb") as f:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_BYTES:
                shutil.rmtree(sdir, ignore_errors=True)
                raise HTTPException(413, "File exceeds the 100 MB limit.")
            f.write(chunk)
    try:
        state = orch.analyze(dest)
    except Exception as e:
        raise HTTPException(400, f"Could not read that file: {e}")
    SESSIONS[sid] = {"state": state, "dir": str(sdir), "file": dest.name}
    return JSONResponse(_build(sid, target=target or None))


@app.post("/api/sample")
def sample():
    src = ROOT / "messy_sales.csv"
    if not src.exists():
        import subprocess, sys
        subprocess.run([sys.executable, str(ROOT / "make_messy_data.py"), str(src)], check=True)
    sid = uuid.uuid4().hex[:12]
    sdir = WORK / sid
    sdir.mkdir(parents=True, exist_ok=True)
    dest = sdir / src.name
    shutil.copy(src, dest)
    SESSIONS[sid] = {"state": orch.analyze(dest), "dir": str(sdir), "file": dest.name}
    return JSONResponse(_build(sid, target="Revenue"))


@app.post("/api/apply")
async def apply(body: dict):
    sid = body.get("sid")
    if sid not in SESSIONS:
        raise HTTPException(404, "That session expired. Upload the file again.")
    return JSONResponse(_build(sid, target=body.get("target") or SESSIONS[sid].get("target"),
                               approvals=body.get("approvals") or {}))


@app.get("/api/download/{sid}/{what}")
def download(sid: str, what: str):
    if sid not in SESSIONS:
        raise HTTPException(404, "Session expired.")
    r = SESSIONS[sid].get("result")
    if not r:
        raise HTTPException(400, "Nothing has been cleaned yet.")
    p = Path(r.clean_path if what == "clean" else r.recipe_path)
    if not p.exists():
        raise HTTPException(404, "File not found.")
    return FileResponse(p, filename=p.name,
                        media_type="text/csv" if what == "clean" else "application/json")


app.mount("/static", StaticFiles(directory=WEB), name="static")


def main():
    import uvicorn
    print("DataMind  ->  http://127.0.0.1:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
