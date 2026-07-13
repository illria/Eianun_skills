"""Visual classification and 9:16 reframing for tech-tutorial screens.

Primary content is browser / panel / terminal screen recording.
Talking-head paths exist only as defensive fallback when a face truly dominates.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np


@dataclass
class FrameAnalysis:
    t: float
    kind: str  # screen | ui_dense | terminal | mixed | face | unknown
    face_box: tuple[int, int, int, int] | None
    content_box: tuple[int, int, int, int] | None
    edge_density: float
    confidence: float


@dataclass
class SegmentLayout:
    source_start: float
    source_end: float
    role: str
    title: str
    kind: str
    strategy: str  # screen_zoom | blur_pad | hybrid_pip | face_center
    crop: dict[str, float]
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_FACE_CASCADE = None
_FACE_CASCADE_TRIED = False


def _face_cascade():
    """Optional; OpenCV 5 headless may not ship CascadeClassifier."""
    global _FACE_CASCADE, _FACE_CASCADE_TRIED
    if _FACE_CASCADE_TRIED:
        return _FACE_CASCADE
    _FACE_CASCADE_TRIED = True
    clf_cls = getattr(cv2, "CascadeClassifier", None)
    if clf_cls is None:
        _FACE_CASCADE = False
        return None
    try:
        data = getattr(cv2, "data", None)
        base = getattr(data, "haarcascades", "") if data is not None else ""
        path = base + "haarcascade_frontalface_default.xml"
        clf = clf_cls(path)
        # empty cascade loads fail silently on some builds
        if hasattr(clf, "empty") and clf.empty():
            _FACE_CASCADE = False
            return None
        _FACE_CASCADE = clf
        return _FACE_CASCADE
    except Exception:
        _FACE_CASCADE = False
        return None


def _edge_density(gray: np.ndarray) -> float:
    edges = cv2.Canny(gray, 80, 160)
    return float(edges.mean() / 255.0)


def _largest_face(gray: np.ndarray) -> tuple[int, int, int, int] | None:
    # Tech-tutorial pipeline: face cascade is optional defensive path only.
    cascade = _face_cascade()
    if cascade is None or cascade is False:
        return None
    try:
        faces = cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(64, 64)
        )
    except Exception:
        return None
    if len(faces) == 0:
        return None
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    return int(x), int(y), int(w), int(h)


def _content_roi(gray: np.ndarray) -> tuple[int, int, int, int]:
    h, w = gray.shape[:2]
    edges = cv2.Canny(gray, 60, 140)
    m = edges.copy()
    m[: int(h * 0.03), :] = 0
    m[int(h * 0.97) :, :] = 0
    m[:, : int(w * 0.02)] = 0
    m[:, int(w * 0.98) :] = 0
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    dense = cv2.dilate(m, kernel, iterations=2)
    ys, xs = np.where(dense > 0)
    if len(xs) < 80:
        return 0, 0, w, h
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    pad_x = int((x1 - x0) * 0.06)
    pad_y = int((y1 - y0) * 0.06)
    x0 = max(0, x0 - pad_x)
    y0 = max(0, y0 - pad_y)
    x1 = min(w - 1, x1 + pad_x)
    y1 = min(h - 1, y1 + pad_y)
    return x0, y0, max(1, x1 - x0), max(1, y1 - y0)


def _is_terminal_like(gray: np.ndarray) -> bool:
    h, w = gray.shape[:2]
    roi = gray[int(h * 0.15) : int(h * 0.85), int(w * 0.05) : int(w * 0.95)]
    if roi.size == 0:
        return False
    mean = float(roi.mean())
    if mean > 70:
        return False
    row_std = float(roi.mean(axis=1).std())
    return row_std > 12 and mean < 55


def analyze_frame(frame: np.ndarray, t: float) -> FrameAnalysis:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray_s = cv2.resize(gray, (0, 0), fx=0.5, fy=0.5)
    face = _largest_face(gray_s)
    if face:
        face = (face[0] * 2, face[1] * 2, face[2] * 2, face[3] * 2)
    dens = _edge_density(gray_s)
    content = _content_roi(gray)
    h, w = frame.shape[:2]
    face_area = 0.0
    if face:
        face_area = (face[2] * face[3]) / float(w * h)

    terminal = _is_terminal_like(gray)

    if terminal and dens >= 0.04:
        kind, conf = "terminal", 0.7
    elif dens >= 0.11:
        kind, conf = "ui_dense", min(0.95, 0.5 + dens * 3)
    elif dens >= 0.06 and (not face or face_area < 0.08):
        kind, conf = "screen", min(0.95, 0.45 + dens * 3.5)
    elif face and face_area >= 0.05 and dens < 0.08:
        kind, conf = "face", min(0.9, 0.5 + face_area * 4)
    elif face and dens >= 0.06:
        kind, conf = "mixed", 0.55
    else:
        kind, conf = "screen", 0.4

    return FrameAnalysis(
        t=t,
        kind=kind,
        face_box=face,
        content_box=content,
        edge_density=round(dens, 4),
        confidence=round(conf, 3),
    )


def sample_segment_analysis(
    video_path: Path,
    start: float,
    end: float,
    samples: int = 5,
) -> list[FrameAnalysis]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open video: {video_path}")
    duration = max(0.2, end - start)
    times = [start + duration * (i + 0.5) / samples for i in range(samples)]
    results: list[FrameAnalysis] = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        results.append(analyze_frame(frame, t))
    cap.release()
    return results


def majority_kind(analyses: list[FrameAnalysis]) -> str:
    if not analyses:
        return "screen"
    counts: dict[str, float] = {}
    for a in analyses:
        counts[a.kind] = counts.get(a.kind, 0.0) + a.confidence
    return max(counts.items(), key=lambda kv: kv[1])[0]


def strategy_for(kind: str, role: str, visual_bias: str = "screen_zoom") -> str:
    if kind in {"ui_dense"} and role in {"方法", "步骤", "操作", "验证"}:
        return "screen_zoom"
    if kind == "terminal":
        return "screen_zoom"
    if kind in {"screen", "ui_dense", "unknown"}:
        return visual_bias if visual_bias in {"screen_zoom", "blur_pad"} else "screen_zoom"
    if kind == "mixed":
        return "hybrid_pip" if role in {"方法", "步骤", "操作"} else "screen_zoom"
    if kind == "face":
        return "face_center"
    if role in {"结果", "验证", "操作", "步骤"}:
        return "screen_zoom"
    return visual_bias or "screen_zoom"


def _aggregate_crop(
    analyses: list[FrameAnalysis],
    frame_w: int,
    frame_h: int,
    strategy: str,
) -> dict[str, float]:
    cx, cy, zoom = 0.5, 0.5, 1.0

    if strategy == "face_center":
        faces = [a.face_box for a in analyses if a.face_box]
        if faces:
            xs = [f[0] + f[2] / 2 for f in faces]
            ys = [f[1] + f[3] * 0.38 for f in faces]
            sizes = [max(f[2], f[3]) for f in faces]
            cx = float(np.mean(xs) / frame_w)
            cy = float(np.mean(ys) / frame_h)
            face_frac = float(np.mean(sizes) / min(frame_w, frame_h))
            zoom = float(np.clip(0.42 / max(face_frac, 0.08), 1.15, 2.4))
        else:
            cx, cy, zoom = 0.5, 0.42, 1.35

    elif strategy in {"screen_zoom", "hybrid_pip"}:
        boxes = [a.content_box for a in analyses if a.content_box]
        if boxes:
            x0 = min(b[0] for b in boxes)
            y0 = min(b[1] for b in boxes)
            x1 = max(b[0] + b[2] for b in boxes)
            y1 = max(b[1] + b[3] for b in boxes)
            cx = ((x0 + x1) / 2) / frame_w
            cy = ((y0 + y1) / 2) / frame_h
            bw = (x1 - x0) / frame_w
            bh = (y1 - y0) / frame_h
            fill = max(bw, bh * 9 / 16)
            zoom = float(np.clip(1.15 / max(fill, 0.55), 1.2, 2.0))
            cy = float(np.clip(cy - 0.03, 0.30, 0.70))
        else:
            cx, cy, zoom = 0.5, 0.48, 1.35

    else:
        cx, cy, zoom = 0.5, 0.5, 1.0

    return {
        "cx": round(float(np.clip(cx, 0.2, 0.8)), 4),
        "cy": round(float(np.clip(cy, 0.2, 0.8)), 4),
        "zoom": round(float(zoom), 3),
    }


def probe_video_size(video_path: Path) -> tuple[int, int]:
    cap = cv2.VideoCapture(str(video_path))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    cap.release()
    if w <= 0 or h <= 0:
        return 1920, 1080
    return w, h


def plan_segment_layouts(
    video_path: Path,
    segments: list[dict],
    samples_per_seg: int = 5,
    visual_bias: str = "screen_zoom",
) -> list[SegmentLayout]:
    fw, fh = probe_video_size(video_path)
    layouts: list[SegmentLayout] = []
    for seg in segments:
        start = float(seg["source_start"])
        end = float(seg["source_end"])
        role = str(seg.get("role") or "")
        title = str(seg.get("title") or "")
        analyses = sample_segment_analysis(video_path, start, end, samples_per_seg)
        kind = majority_kind(analyses)
        strategy = strategy_for(kind, role, visual_bias=visual_bias)
        crop = _aggregate_crop(analyses, fw, fh, strategy)
        notes = (
            f"samples={len(analyses)}; kinds="
            + ",".join(a.kind for a in analyses)
            + f"; dens={[a.edge_density for a in analyses]}"
        )
        layouts.append(
            SegmentLayout(
                source_start=start,
                source_end=end,
                role=role,
                title=title,
                kind=kind,
                strategy=strategy,
                crop=crop,
                notes=notes,
            )
        )
    return layouts


def ffmpeg_vf_simple(
    layout: SegmentLayout,
    *,
    width: int = 720,
    height: int = 1280,
) -> str:
    z = max(1.0, float(layout.crop.get("zoom", 1.0)))
    cx = float(layout.crop.get("cx", 0.5))
    cy = float(layout.crop.get("cy", 0.5))
    strategy = layout.strategy

    if strategy in {"screen_zoom", "face_center", "hybrid_pip"}:
        return (
            f"scale=iw*{z:.3f}:ih*{z:.3f},"
            f"crop='min(iw,ih*9/16)':'min(ih,iw*16/9)':"
            f"(iw-min(iw\\,ih*9/16))*{cx:.4f}:(ih-min(ih\\,iw*16/9))*{cy:.4f},"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"setsar=1,fps=30,format=yuv420p"
        )

    if strategy == "blur_pad":
        # Preserve every source pixel in the foreground.  A blurred, dimmed
        # duplicate fills the 9:16 canvas so wide browser recordings do not
        # lose their side panels to a forced crop.
        return (
            "split=2[bg][fg];"
            f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},boxblur=18:2,eq=brightness=-0.18:saturation=0.75[bg];"
            f"[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p"
        )

    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,"
        f"setsar=1,fps=30,format=yuv420p"
    )
