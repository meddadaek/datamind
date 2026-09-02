"""FastAPI app.  python -m datamind.server   ->  http://127.0.0.1:8000"""
from __future__ import annotations
import shutil, uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import orchestrator as orch, payload as PL
from .core import ops as O
from .agents import providers as PV, insight as IN
from .agents.client import EgressGuard
from .connectors import sources as CX
from .vision import segment as VS

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
WORK = ROOT / "out" / "sessions"
WORK.mkdir(parents=True, exist_ok=True)

TABLE_EXT = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".parquet"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
MAX_BYTES = 200 * 1024 * 1024

app = FastAPI(title="DataMind")
SESSIONS: dict[str, dict] = {}


# ───────────────────────────────────────────────────────────────── helpers
def _build(sid, target=None, approvals=None):
    st = SESSIONS[sid]
    clean, r = orch.execute(st["state"], approvals=approvals, target=target, outdir=st["dir"])
    st["clean"], st["result"], st["target"] = clean, r, target
    d = PL.build(clean, st["state"]["df"], r)
    d["sid"] = sid
    d["ops_catalogue"] = O.catalogue()
    d["ai"] = PV.probe()
    st["payload"] = d
    return d


def _save_upload(file: UploadFile, dest: Path) -> int:
    size = 0
    with dest.open("wb") as f:
        while True:
            chunk = file.file.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise HTTPException(413, "File exceeds the 200 MB limit.")
            f.write(chunk)
    return size


def _new_session(name: str) -> tuple[str, Path]:
    sid = uuid.uuid4().hex[:12]
    sdir = WORK / sid
    sdir.mkdir(parents=True, exist_ok=True)
    return sid, sdir / Path(name).name


def _require(sid):
    if sid not in SESSIONS:
        raise HTTPException(404, "That session expired. Load the data again.")
    return SESSIONS[sid]


# ───────────────────────────────────────────────────────────────── pages
@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB / "index.html").read_text(encoding="utf-8")


# ────────────────────────────────────────────────────────────── tabular
@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), target: str = Form(default="")):
    ext = Path(file.filename or "").suffix.lower()
    if ext in IMAGE_EXT or ext in VIDEO_EXT:
        raise HTTPException(400, "That looks like media — use the Images & video tab.")
    if ext not in TABLE_EXT:
        raise HTTPException(400, f"Unsupported file type '{ext}'. "
                                 "Use CSV, TSV, Excel, JSON or Parquet.")
    sid, dest = _new_session(file.filename)
    _save_upload(file, dest)
    try:
        state = orch.analyze(dest)
    except Exception as e:
        raise HTTPException(400, f"Could not read that file: {e}")
    SESSIONS[sid] = {"state": state, "dir": str(dest.parent), "file": dest.name, "kind": "table"}
    return JSONResponse(_build(sid, target=target or None))


@app.post("/api/sample")
def sample():
    src = ROOT / "messy_sales.csv"
    if not src.exists():
        import subprocess, sys
        subprocess.run([sys.executable, str(ROOT / "make_messy_data.py"), str(src)], check=True)
    sid, dest = _new_session(src.name)
    shutil.copy(src, dest)
    SESSIONS[sid] = {"state": orch.analyze(dest), "dir": str(dest.parent),
                     "file": dest.name, "kind": "table"}
    return JSONResponse(_build(sid, target="Revenue"))


@app.post("/api/apply")
async def apply(body: dict):
    st = _require(body.get("sid"))
    return JSONResponse(_build(body["sid"], target=body.get("target") or st.get("target"),
                               approvals=body.get("approvals") or {}))


@app.get("/api/download/{sid}/{what}")
def download(sid: str, what: str):
    r = _require(sid).get("result")
    if not r:
        raise HTTPException(400, "Nothing has been cleaned yet.")
    p = Path(r.clean_path if what == "clean" else r.recipe_path)
    if not p.exists():
        raise HTTPException(404, "File not found.")
    return FileResponse(p, filename=p.name,
                        media_type="text/csv" if what == "clean" else "application/json")


# ───────────────────────────────────────────────────────────── connectors
@app.get("/api/connectors")
def connectors():
    return {"connectors": CX.catalogue()}


@app.post("/api/connect")
async def connect(body: dict):
    kind, params = body.get("kind", ""), body.get("params") or {}
    sid, _ = _new_session("connected.csv")
    sdir = WORK / sid
    try:
        path, label = CX.fetch(kind, params, sdir)
        state = orch.analyze(path)
    except Exception as e:
        shutil.rmtree(sdir, ignore_errors=True)
        raise HTTPException(400, str(e))
    SESSIONS[sid] = {"state": state, "dir": str(sdir), "file": path.name,
                     "kind": "table", "source": label}
    d = _build(sid, target=body.get("target") or None)
    d["meta"]["source"] = label
    return JSONResponse(d)


# ────────────────────────────────────────────────────────────────── vision
@app.get("/api/vision/engines")
def vision_engines():
    return {"engines": VS.engines()}


@app.post("/api/vision")
async def vision(file: UploadFile = File(...), engine: str = Form(default="classical"),
                 max_frames: int = Form(default=10)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in IMAGE_EXT | VIDEO_EXT:
        raise HTTPException(400, f"Unsupported media type '{ext}'.")
    sid, dest = _new_session(file.filename)
    _save_upload(file, dest)
    try:
        if ext in VIDEO_EXT:
            res = VS.analyse_video(dest, engine=engine, max_frames=int(max_frames))
        else:
            res = VS.analyse_image(dest, engine=engine)
    except Exception as e:
        raise HTTPException(400, f"Segmentation failed: {e}")
    res["source"] = dest.name
    res["sid"] = sid
    SESSIONS[sid] = {"dir": str(dest.parent), "file": dest.name, "kind": "media", "vision": res}
    return JSONResponse(res)


@app.post("/api/vision/to-table")
async def vision_to_table(body: dict):
    st = _require(body.get("sid"))
    res = st.get("vision")
    if not res:
        raise HTTPException(400, "That session holds no segmentation result.")
    import polars as pl
    rows = VS.to_table(res)
    if not rows:
        raise HTTPException(400, "No regions were found to tabulate.")
    path = Path(st["dir"]) / "regions.csv"
    pl.DataFrame(rows).write_csv(path)
    sid2, dest = _new_session(path.name)
    shutil.copy(path, dest)
    SESSIONS[sid2] = {"state": orch.analyze(dest), "dir": str(dest.parent),
                      "file": dest.name, "kind": "table",
                      "source": f"regions from {res.get('source', 'media')}"}
    d = _build(sid2)
    d["meta"]["source"] = f"regions from {res.get('source', 'media')}"
    return JSONResponse(d)


# ────────────────────────────────────────────────────────────────────── ai
@app.get("/api/ai/status")
def ai_status():
    return PV.probe()


@app.post("/api/ai/configure")
async def ai_configure(body: dict):
    cfg = {k: v for k, v in body.items() if k in ("kind", "api_key", "model", "base_url")}
    PV.save_config(cfg)
    return PV.probe(cfg)


@app.post("/api/ai/summary")
async def ai_summary(body: dict):
    st = _require(body.get("sid"))
    d = st.get("payload") or _build(body["sid"])
    guard = EgressGuard().register_frame(st["state"]["df"], d["security"]["pii_columns"])
    return JSONResponse(IN.summarise(d, PV.build(), guard))


@app.post("/api/ai/ask")
async def ai_ask(body: dict):
    st = _require(body.get("sid"))
    q = (body.get("question") or "").strip()
    if not q:
        raise HTTPException(400, "Ask a question first.")
    d = st.get("payload") or _build(body["sid"])
    guard = EgressGuard().register_frame(st["state"]["df"], d["security"]["pii_columns"])
    return JSONResponse(IN.ask(q, d, PV.build(), guard))


@app.post("/api/ai/describe")
async def ai_describe(body: dict):
    st = _require(body.get("sid"))
    d = st.get("payload") or _build(body["sid"])
    guard = EgressGuard().register_frame(st["state"]["df"], d["security"]["pii_columns"])
    return JSONResponse(IN.describe_columns(d, PV.build(), guard))


app.mount("/static", StaticFiles(directory=WEB), name="static")


def main():
    import uvicorn
    print("DataMind  ->  http://127.0.0.1:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
