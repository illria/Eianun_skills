"""Stage B renderer: smart reframe + ASS burn-in."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from visual import SegmentLayout, ffmpeg_vf_simple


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
            "ffmpeg failed:\n" + (proc.stderr[-4000:] if proc.stderr else proc.stdout[-1500:])
        )


def _escape_filter_path(path: Path) -> str:
    s = str(path.resolve())
    s = s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return s


def _fonts_dir() -> str:
    try:
        from subtitles_ass import resolve_fonts_dir
        return resolve_fonts_dir()
    except Exception:
        for d in ("/System/Library/Fonts", "/Library/Fonts", "/usr/share/fonts/opentype/noto"):
            if Path(d).exists():
                return d
        return "/System/Library/Fonts"


def render_stage_b_preview(
    source_video: Path,
    layouts: list[SegmentLayout],
    output_mp4: Path,
    *,
    ass_path: Path | None = None,
    width: int = 720,
    height: int = 1280,
    # Stage-B output is a review proxy.  Keep the final source untouched and
    # favour responsive review renders on large screen recordings.
    crf: int = 26,
    preset: str = "ultrafast",
    burn_subtitles: bool = True,
) -> None:
    ffmpeg = require_ffmpeg()
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if not layouts:
        raise ValueError("no layouts")

    with tempfile.TemporaryDirectory(prefix="eianun-b-") as tmp:
        tmp_path = Path(tmp)
        parts: list[Path] = []
        for i, layout in enumerate(layouts):
            ss = layout.source_start
            se = layout.source_end
            dur = max(0.2, se - ss)
            part = tmp_path / f"part_{i:02d}.mp4"
            vf = ffmpeg_vf_simple(layout, width=width, height=height)
            cmd = [
                ffmpeg, "-y",
                "-ss", f"{ss:.3f}",
                "-t", f"{dur:.3f}",
                "-i", str(source_video),
                "-vf", vf,
                "-af", "aresample=48000",
                "-c:v", "libx264",
                "-preset", preset,
                "-crf", str(crf),
                "-c:a", "aac",
                "-b:a", "160k",
                "-movflags", "+faststart",
                str(part),
            ]
            _run(cmd)
            parts.append(part)

        joined = tmp_path / "joined.mp4"
        if len(parts) == 1:
            shutil.copyfile(parts[0], joined)
        else:
            list_file = tmp_path / "concat.txt"
            list_file.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
            _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(joined)])

        if burn_subtitles and ass_path and ass_path.exists():
            # Prefer ffmpeg ass/subtitles when built with libass; else PIL burn-in.
            fontsdir = _fonts_dir()
            local_ass = tmp_path / "subs.ass"
            shutil.copyfile(ass_path, local_ass)
            local_esc = _escape_filter_path(local_ass)
            fonts_esc = fontsdir.replace("\\", "\\\\").replace(":", "\\:")
            burned = False
            for vf in (
                f"ass={local_esc}:fontsdir={fonts_esc}",
                f"ass={local_esc}",
                f"subtitles={local_esc}",
            ):
                try:
                    _run(
                        [
                            ffmpeg,
                            "-y",
                            "-i",
                            str(joined),
                            "-vf",
                            vf,
                            "-c:v",
                            "libx264",
                            "-preset",
                            preset,
                            "-crf",
                            str(crf),
                            "-c:a",
                            "copy",
                            "-movflags",
                            "+faststart",
                            str(output_mp4),
                        ]
                    )
                    burned = True
                    break
                except RuntimeError:
                    continue
            if not burned:
                from burn_subs import burn_subtitles_on_video

                srt_side = ass_path.with_suffix(".srt")
                # also accept sibling subtitle.srt next to ass
                if not srt_side.exists():
                    alt = ass_path.parent / "subtitle.srt"
                    srt_side = alt if alt.exists() else srt_side
                burn_subtitles_on_video(
                    joined,
                    output_mp4,
                    srt_path=srt_side if srt_side.exists() else None,
                    font_size=42,
                    margin_v=180,
                )
        else:
            shutil.copyfile(joined, output_mp4)
