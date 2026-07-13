"""FFmpeg-based vertical preview renderer (Stage A, speed-first)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def require_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg not found in PATH")
    return path


def probe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return 0.0
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return 0.0


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            "ffmpeg failed:\n" + (proc.stderr[-3500:] if proc.stderr else proc.stdout[-1500:])
        )


def render_vertical_preview(
    source_video: Path,
    segments: list[dict],
    output_mp4: Path,
    *,
    width: int = 720,
    height: int = 1280,
    crf: int = 23,
    preset: str = "ultrafast",
) -> None:
    """Cut/reorder segments into 9:16 with letterbox pad (no blur — Stage A speed).

    segments: list of {source_start, source_end}
    """
    ffmpeg = require_ffmpeg()
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if not segments:
        raise ValueError("no segments to render")

    with tempfile.TemporaryDirectory(prefix="eianun-render-") as tmp:
        tmp_path = Path(tmp)
        part_files: list[Path] = []
        for i, seg in enumerate(segments):
            ss = float(seg["source_start"])
            se = float(seg["source_end"])
            dur = max(0.2, se - ss)
            part = tmp_path / f"part_{i:02d}.mp4"
            # scale to fit width, pad to 9:16 black bars — much faster than boxblur overlay
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,"
                f"setsar=1,fps=30,format=yuv420p"
            )
            cmd = [
                ffmpeg,
                "-y",
                "-ss",
                f"{ss:.3f}",
                "-t",
                f"{dur:.3f}",
                "-i",
                str(source_video),
                "-vf",
                vf,
                "-af",
                "aresample=48000",
                "-c:v",
                "libx264",
                "-preset",
                preset,
                "-crf",
                str(crf),
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(part),
            ]
            _run(cmd)
            part_files.append(part)

        if len(part_files) == 1:
            shutil.copyfile(part_files[0], output_mp4)
            return

        list_file = tmp_path / "concat.txt"
        list_file.write_text(
            "".join(f"file '{p.resolve()}'\n" for p in part_files),
            encoding="utf-8",
        )
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
        _run(cmd)
