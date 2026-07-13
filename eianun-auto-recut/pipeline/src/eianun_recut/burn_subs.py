"""Burn subtitles onto video without libass (Mac ffmpeg often lacks ass/subtitles filters)."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from common import Cue, parse_srt


def _font_path() -> str:
    for p in (
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
    ):
        if Path(p).exists():
            return p
    return ""


def _wrap(text: str, max_chars: int = 12) -> list[str]:
    text = re.sub(r"\s+", "", text)
    if len(text) <= max_chars:
        return [text]
    lines = []
    for i in range(0, len(text), max_chars):
        lines.append(text[i : i + max_chars])
        if len(lines) >= 3:
            break
    return lines


def _draw_text_block(
    img: np.ndarray,
    lines: list[str],
    *,
    font_size: int = 42,
    margin_v: int = 180,
    highlight_words: list[str] | None = None,
) -> None:
    from PIL import Image, ImageDraw, ImageFont

    h, w = img.shape[:2]
    font_path = _font_path()
    try:
        font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()
    except OSError:
        font = ImageFont.truetype(font_path, font_size, index=0) if font_path else ImageFont.load_default()

    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)

    # measure block
    line_sizes = []
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_sizes.append((bbox[2] - bbox[0], bbox[3] - bbox[1]))
    block_w = max((s[0] for s in line_sizes), default=0) + 24
    line_h = max((s[1] for s in line_sizes), default=font_size) + 8
    block_h = line_h * len(lines) + 16
    x0 = max(8, (w - block_w) // 2)
    y0 = max(8, h - margin_v - block_h)

    # semi-transparent background
    overlay = Image.new("RGBA", pil.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle(
        [x0 - 8, y0 - 6, x0 + block_w + 8, y0 + block_h + 4],
        radius=10,
        fill=(0, 0, 0, 140),
    )
    pil = pil.convert("RGBA")
    pil = Image.alpha_composite(pil, overlay)
    draw = ImageDraw.Draw(pil)

    hl = highlight_words or ["免费", "16亿", "API", "Token", "部署", "100%", "1%", "GitHub"]
    for i, line in enumerate(lines):
        y = y0 + 8 + i * line_h
        # simple full-line white; keyword tint if whole line contains highlight
        color = (255, 255, 255, 255)
        if any(k.lower() in line.lower() for k in hl):
            # draw with yellow for keywords — approximate: if short keyword-only-ish
            if any(line == k or k in line and len(line) <= 8 for k in hl):
                color = (255, 220, 0, 255)
        # stroke
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                if dx == 0 and dy == 0:
                    continue
                draw.text((x0 + 12 + dx, y + dy), line, font=font, fill=(0, 0, 0, 255))
        draw.text((x0 + 12, y), line, font=font, fill=color)

    out = cv2.cvtColor(np.array(pil.convert("RGB")), cv2.COLOR_RGB2BGR)
    img[:, :, :] = out


def _active_cues(cues: list[Cue], t: float) -> list[Cue]:
    return [c for c in cues if c.start <= t < c.end]


def burn_subtitles_on_video(
    input_mp4: Path,
    output_mp4: Path,
    *,
    srt_path: Path | None = None,
    ass_path: Path | None = None,
    cues: list[Cue] | None = None,
    font_size: int = 42,
    margin_v: int = 180,
    max_chars: int = 12,
) -> Path:
    if cues is None:
        if srt_path and srt_path.exists():
            cues = parse_srt(srt_path)
        else:
            cues = []

    cap = cv2.VideoCapture(str(input_mp4))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {input_mp4}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="eianun-burn-") as tmp:
        tmp_path = Path(tmp)
        raw_out = tmp_path / "burned.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_out), fourcc, fps, (width, height))
        if not writer.isOpened():
            cap.release()
            raise RuntimeError("VideoWriter failed")

        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = idx / fps
            active = _active_cues(cues, t)
            if active:
                # prefer shortest active cue text
                text = active[-1].text
                lines = _wrap(text, max_chars=max_chars)
                # UI-ish words → higher subtitle
                mv = margin_v
                if re.search(r"按钮|点击|面板|申请|创建|粘贴|配置|部署|绿色|健康", text):
                    mv = max(margin_v, 240)
                _draw_text_block(frame, lines, font_size=font_size, margin_v=mv)
            writer.write(frame)
            idx += 1

        writer.release()
        cap.release()

        # remux with original audio
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            shutil.copyfile(raw_out, output_mp4)
            return output_mp4
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(raw_out),
            "-i",
            str(input_mp4),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            # fallback copy video only
            shutil.copyfile(raw_out, output_mp4)
        return output_mp4
