"""Vertical cover generation for Stage B."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def _load_font_path() -> str:
    candidates = [
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return p
    return ""


def _put_chinese(
    img: np.ndarray,
    text: str,
    org: tuple[int, int],
    font_size: int,
    color: tuple[int, int, int] = (255, 255, 255),
    stroke: int = 3,
) -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont

        font_path = _load_font_path()
        if font_path:
            try:
                font = ImageFont.truetype(font_path, font_size)
            except OSError:
                font = ImageFont.truetype(font_path, font_size, index=0)
        else:
            font = ImageFont.load_default()
        pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil)
        x, y = org
        for dx in range(-stroke, stroke + 1):
            for dy in range(-stroke, stroke + 1):
                if dx == 0 and dy == 0:
                    continue
                draw.text((x + dx, y + dy), text, font=font, fill=(0, 0, 0))
        draw.text((x, y), text, font=font, fill=(color[2], color[1], color[0]))
        img[:, :, :] = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    except Exception:
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, max(0.6, font_size / 48), (0, 0, 0), stroke + 2, cv2.LINE_AA)
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, max(0.6, font_size / 48), color, max(1, stroke - 1), cv2.LINE_AA)


def _wrap_title(title: str, max_chars: int = 8) -> list[str]:
    title = title.strip()
    if len(title) <= max_chars:
        return [title]
    lines, buf = [], ""
    for ch in title:
        buf += ch
        if len(buf) >= max_chars:
            lines.append(buf)
            buf = ""
    if buf:
        lines.append(buf)
    return lines[:3]


def grab_frame(video_path: Path, t: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise RuntimeError(f"cannot grab frame at {t}s from {video_path}")
    return frame


def make_vertical_cover(
    source_video: Path,
    output_png: Path,
    *,
    title: str,
    badge: str = "先看结果",
    t: float = 58.0,
    width: int = 720,
    height: int = 1280,
    crop_cx: float = 0.5,
    crop_cy: float = 0.45,
    zoom: float = 1.35,
) -> Path:
    frame = grab_frame(source_video, t)
    h, w = frame.shape[:2]
    crop_w = min(w, int(h * 9 / 16))
    crop_h = min(h, int(w * 16 / 9))
    crop_w = int(crop_w / max(1.0, zoom))
    crop_h = int(crop_h / max(1.0, zoom))
    if crop_w / max(crop_h, 1) > 9 / 16:
        crop_w = int(crop_h * 9 / 16)
    else:
        crop_h = int(crop_w * 16 / 9)
    crop_w = max(2, crop_w)
    crop_h = max(2, crop_h)
    x = int(np.clip(w * crop_cx - crop_w / 2, 0, max(0, w - crop_w)))
    y = int(np.clip(h * crop_cy - crop_h / 2, 0, max(0, h - crop_h)))
    crop = frame[y : y + crop_h, x : x + crop_w]
    canvas = cv2.resize(crop, (width, height), interpolation=cv2.INTER_AREA)

    overlay = canvas.copy()
    for i in range(height // 2, height):
        alpha = (i - height // 2) / (height / 2)
        overlay[i, :] = (overlay[i, :] * (1 - alpha * 0.75)).astype(np.uint8)
    canvas = overlay

    badge_h, badge_w = 56, min(width - 80, 280)
    bx, by = 40, 80
    cv2.rectangle(canvas, (bx, by), (bx + badge_w, by + badge_h), (0, 180, 255), -1)
    _put_chinese(canvas, badge, (bx + 18, by + 8), 32, (0, 0, 0), stroke=1)

    lines = _wrap_title(title, max_chars=8)
    y0 = height - 280
    for i, line in enumerate(lines):
        _put_chinese(canvas, line, (48, y0 + i * 72), 58, (255, 255, 255), stroke=4)

    cv2.rectangle(canvas, (40, height - 90), (200, height - 78), (0, 200, 255), -1)
    _put_chinese(canvas, "Eianun ReCut", (40, height - 70), 28, (220, 220, 220), stroke=1)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_png), canvas)
    return output_png
