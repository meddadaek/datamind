"""Image and video segmentation.

Same philosophy as the tabular side: the heavy lifting is deterministic code that
runs offline with no model download and no account, and a language model is an
optional layer on top that only ever sees derived statistics — never pixels.

Two engines:
  * `classical`  — SLIC superpixels + felzenszwalb + region properties (scikit-image).
                   Always available, no weights, no network.
  * `yolo`       — ultralytics instance segmentation, if the user has installed it.
                   Opt-in, because it pulls torch.

Video is handled by sampling frames, segmenting each, and tracking region counts
and areas over time, which turns a clip into exactly the kind of table the rest of
DataMind already knows how to analyse.
"""
from __future__ import annotations
import base64, io, math, time
from dataclasses import dataclass, field, asdict
from pathlib import Path

import numpy as np
from PIL import Image

MAX_SIDE = 900          # work at a sane resolution; masks are upscaled for display
PALETTE = [(23, 168, 155), (224, 112, 95), (98, 114, 232), (201, 145, 51),
           (63, 159, 212), (163, 102, 214), (79, 163, 92), (216, 85, 140),
           (120, 190, 90), (230, 160, 70)]


@dataclass
class Region:
    id: int
    label: str
    area_px: int
    area_pct: float
    bbox: list           # x, y, w, h in display coordinates
    centroid: list
    mean_color: list     # r, g, b
    hex: str
    solidity: float
    eccentricity: float
    confidence: float | None = None


@dataclass
class FrameResult:
    index: int
    time_s: float
    n_regions: int
    coverage_pct: float
    regions: list = field(default_factory=list)
    overlay: str = ""    # data: URI of the segmentation overlay


def _load(path) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if max(im.size) > MAX_SIDE:
        s = MAX_SIDE / max(im.size)
        im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    return np.asarray(im)


def _to_datauri(arr: np.ndarray, quality=82) -> str:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _overlay(rgb: np.ndarray, labels: np.ndarray, alpha=0.45) -> np.ndarray:
    """Tint each region and draw its boundary, so the segmentation is legible."""
    from skimage.segmentation import find_boundaries
    out = rgb.astype(np.float32).copy()
    ids = [i for i in np.unique(labels) if i >= 0]
    for k, rid in enumerate(ids):
        col = np.array(PALETTE[k % len(PALETTE)], dtype=np.float32)
        m = labels == rid
        out[m] = out[m] * (1 - alpha) + col * alpha
    b = find_boundaries(labels, mode="outer")
    out[b] = np.array([255, 255, 255], dtype=np.float32) * 0.9 + out[b] * 0.1
    return np.clip(out, 0, 255).astype(np.uint8)


# ────────────────────────────────────────────────────────── classical engine
def segment_classical(rgb: np.ndarray, n_segments=140, min_area_pct=0.25,
                      compactness=11.0) -> tuple[np.ndarray, list[Region]]:
    """Unsupervised segmentation: SLIC superpixels merged by colour similarity.

    No model, no weights, no network. It answers "what distinct areas are in this
    image and how big are they" rather than "what object is that" — which is the
    honest thing an offline engine can do.
    """
    from skimage.segmentation import slic
    from skimage.measure import regionprops, label as sklabel
    from skimage.color import rgb2lab
    from skimage.graph import RAG, cut_threshold

    lab = rgb2lab(rgb)
    sp = slic(rgb, n_segments=n_segments, compactness=compactness, start_label=1,
              channel_axis=-1)
    try:
        # Mean Lab colour per superpixel, vectorised. The obvious loop over
        # np.ndindex(sp.shape) is ~270k Python iterations per frame and made a
        # single image take 20+ seconds; bincount does the same work in one pass.
        flat = sp.ravel()
        nseg = int(flat.max()) + 1
        counts = np.bincount(flat, minlength=nseg).astype(np.float64)
        counts[counts == 0] = 1.0
        means = np.stack([np.bincount(flat, weights=lab[..., c].ravel(), minlength=nseg) / counts
                          for c in range(3)], axis=1)

        g = RAG(sp, connectivity=2)
        for n in g:
            g.nodes[n].update({"labels": [n], "pixel count": float(counts[n]),
                               "mean color": means[n]})
        for x, y, d in g.edges(data=True):
            d["weight"] = float(np.linalg.norm(means[x] - means[y]))
        merged = cut_threshold(sp, g, 22)
    except Exception:
        merged = sp

    merged = sklabel(merged, connectivity=2, background=-1)
    total = merged.size
    keep = np.zeros_like(merged)
    regions: list[Region] = []
    rid = 0
    for prop in sorted(regionprops(merged), key=lambda p: -p.area):
        pct = prop.area / total * 100
        if pct < min_area_pct:
            continue
        rid += 1
        keep[merged == prop.label] = rid
        mask = merged == prop.label
        mc = rgb[mask].mean(axis=0)
        minr, minc, maxr, maxc = prop.bbox
        regions.append(Region(
            id=rid, label=f"region {rid}", area_px=int(prop.area), area_pct=round(pct, 2),
            bbox=[int(minc), int(minr), int(maxc - minc), int(maxr - minr)],
            centroid=[round(float(prop.centroid[1]), 1), round(float(prop.centroid[0]), 1)],
            mean_color=[int(v) for v in mc],
            hex="#%02x%02x%02x" % tuple(int(v) for v in mc),
            solidity=round(float(prop.solidity), 3),
            eccentricity=round(float(prop.eccentricity), 3)))
        if rid >= 24:
            break
    keep[keep == 0] = 0
    return keep, regions


# ────────────────────────────────────────────────────────────── yolo engine
def segment_yolo(rgb: np.ndarray, conf=0.35) -> tuple[np.ndarray, list[Region]]:
    """Instance segmentation with named classes. Requires `pip install ultralytics`."""
    from ultralytics import YOLO
    global _YOLO
    try:
        _YOLO
    except NameError:
        _YOLO = YOLO("yolo11n-seg.pt")
    res = _YOLO.predict(rgb, conf=conf, verbose=False)[0]
    h, w = rgb.shape[:2]
    labels = np.zeros((h, w), dtype=np.int32)
    regions: list[Region] = []
    if res.masks is None:
        return labels, regions
    names = res.names
    for i, (m, box) in enumerate(zip(res.masks.data.cpu().numpy(), res.boxes), start=1):
        mask = np.array(Image.fromarray((m * 255).astype(np.uint8)).resize((w, h))) > 127
        if not mask.any():
            continue
        labels[mask] = i
        x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
        mc = rgb[mask].mean(axis=0)
        ys, xs = np.nonzero(mask)
        regions.append(Region(
            id=i, label=str(names[int(box.cls[0])]), area_px=int(mask.sum()),
            area_pct=round(mask.sum() / mask.size * 100, 2),
            bbox=[x1, y1, x2 - x1, y2 - y1],
            centroid=[round(float(xs.mean()), 1), round(float(ys.mean()), 1)],
            mean_color=[int(v) for v in mc],
            hex="#%02x%02x%02x" % tuple(int(v) for v in mc),
            solidity=1.0, eccentricity=0.0,
            confidence=round(float(box.conf[0]), 3)))
    return labels, regions


def engines() -> list[dict]:
    out = [{"id": "classical", "label": "Colour-region segmentation",
            "available": True,
            "detail": "SLIC superpixels merged by colour, then region statistics. "
                      "Offline, no weights, no account."}]
    try:
        import ultralytics  # noqa: F401
        ok, why = True, "instance segmentation with named object classes"
    except Exception:
        ok, why = False, "pip install ultralytics  (downloads torch, ~2 GB)"
    out.append({"id": "yolo", "label": "YOLO instance segmentation",
                "available": ok, "detail": why})
    return out


# ─────────────────────────────────────────────────────────────────── images
def analyse_image(path, engine="classical", **kw) -> dict:
    t0 = time.perf_counter()
    rgb = _load(path)
    fn = segment_yolo if engine == "yolo" else segment_classical
    labels, regions = fn(rgb, **({} if engine == "yolo" else kw))
    over = _overlay(rgb, labels)
    coverage = float((labels > 0).mean() * 100)
    return {
        "kind": "image", "engine": engine,
        "width": int(rgb.shape[1]), "height": int(rgb.shape[0]),
        "original": _to_datauri(rgb), "overlay": _to_datauri(over),
        "n_regions": len(regions), "coverage_pct": round(coverage, 2),
        "regions": [asdict(r) for r in regions],
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


# ─────────────────────────────────────────────────────────────────── video
def analyse_video(path, engine="classical", max_frames=12, **kw) -> dict:
    import cv2
    t0 = time.perf_counter()
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("could not open that video")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    duration = total / fps if fps else 0.0
    step = max(1, total // max_frames) if total else 1

    fn = segment_yolo if engine == "yolo" else segment_classical
    frames, i, taken = [], 0, 0
    while taken < max_frames:
        ok = cap.grab()
        if not ok:
            break
        if i % step == 0:
            ok, bgr = cap.retrieve()
            if not ok:
                break
            rgb = bgr[:, :, ::-1]
            if max(rgb.shape[:2]) > MAX_SIDE:
                s = MAX_SIDE / max(rgb.shape[:2])
                rgb = np.asarray(Image.fromarray(rgb).resize(
                    (int(rgb.shape[1] * s), int(rgb.shape[0] * s)), Image.LANCZOS))
            labels, regions = fn(rgb, **({} if engine == "yolo" else kw))
            frames.append(FrameResult(
                index=i, time_s=round(i / fps, 2) if fps else float(i),
                n_regions=len(regions),
                coverage_pct=round(float((labels > 0).mean() * 100), 2),
                regions=[asdict(r) for r in regions[:12]],
                overlay=_to_datauri(_overlay(rgb, labels), quality=70)))
            taken += 1
        i += 1
    cap.release()
    if not frames:
        raise ValueError("no frames could be read from that video")

    counts = [f.n_regions for f in frames]
    cover = [f.coverage_pct for f in frames]
    labels_seen: dict[str, int] = {}
    for f in frames:
        for r in f.regions:
            labels_seen[r["label"]] = labels_seen.get(r["label"], 0) + 1

    return {
        "kind": "video", "engine": engine,
        "duration_s": round(duration, 2), "fps": round(fps, 2), "total_frames": total,
        "sampled": len(frames),
        "width": int(frames[0].overlay and 0) or None,
        "frames": [asdict(f) for f in frames],
        "series": {"time": [f.time_s for f in frames], "regions": counts, "coverage": cover},
        "stability": {
            "mean_regions": round(float(np.mean(counts)), 2),
            "std_regions": round(float(np.std(counts)), 2),
            "mean_coverage": round(float(np.mean(cover)), 2),
            "max_change": round(float(np.max(np.abs(np.diff(cover)))) if len(cover) > 1 else 0.0, 2),
        },
        "label_counts": dict(sorted(labels_seen.items(), key=lambda kv: -kv[1])[:12]),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


def to_table(result: dict) -> list[dict]:
    """Flatten a segmentation result into rows, so the tabular pipeline can analyse it."""
    rows = []
    if result["kind"] == "image":
        for r in result["regions"]:
            rows.append({"frame": 0, "time_s": 0.0, **{k: v for k, v in r.items()
                                                       if k not in ("bbox", "centroid", "mean_color")},
                         "x": r["bbox"][0], "y": r["bbox"][1],
                         "w": r["bbox"][2], "h": r["bbox"][3]})
    else:
        for f in result["frames"]:
            for r in f["regions"]:
                rows.append({"frame": f["index"], "time_s": f["time_s"],
                             **{k: v for k, v in r.items()
                                if k not in ("bbox", "centroid", "mean_color")},
                             "x": r["bbox"][0], "y": r["bbox"][1],
                             "w": r["bbox"][2], "h": r["bbox"][3]})
    return rows
