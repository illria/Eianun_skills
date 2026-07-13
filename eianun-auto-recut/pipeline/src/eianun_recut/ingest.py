"""Generic episode asset discovery (any video folder, not just episode 17)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from common import parse_srt


VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".webm"}
SRT_EXTS = {".srt"}
META_EXTS = {".md", ".txt"}


@dataclass
class EpisodeAssets:
    episode_dir: Path
    video_name: str
    video: Path
    srt: Path
    meta: Path | None = None
    proxy: Path | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("episode_dir", "video", "srt", "meta", "proxy"):
            if d.get(k) is not None:
                d[k] = str(d[k])
        return d


def _score_video_name(name: str) -> int:
    n = name.lower()
    score = 0
    if "proxy" in n:
        score += 50
    if n.endswith(".mp4"):
        score += 10
    if "source" in n:
        score += 20
    if n.endswith(".mov"):
        score += 5
    # prefer shorter non-duplicate names
    score -= min(20, len(name) // 20)
    return score


def _score_srt_name(name: str) -> int:
    n = name.lower()
    score = 0
    if "fixed" in n:
        score += 40
    if "extracted" in n:
        score += 20
    if "source" in n:
        score += 15
    if name.endswith(".srt"):
        score += 5
    return score


def find_videos(episode_dir: Path) -> list[Path]:
    files = []
    for p in episode_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in VIDEO_EXTS and ".git" not in p.parts:
            files.append(p)
    return sorted(files, key=lambda p: (-_score_video_name(p.name), p.stat().st_size), reverse=False)


def find_srts(episode_dir: Path) -> list[Path]:
    files = [p for p in episode_dir.rglob("*.srt") if p.is_file()]
    return sorted(files, key=lambda p: -_score_srt_name(p.name))


def find_meta(episode_dir: Path) -> Path | None:
    preferred = []
    for p in episode_dir.iterdir() if episode_dir.is_dir() else []:
        if not p.is_file():
            continue
        if p.suffix.lower() not in META_EXTS:
            continue
        name = p.name
        if "简介" in name or "youtube" in name.lower() or "title" in name.lower() or "meta" in name.lower():
            preferred.append(p)
        elif name.lower() in {"readme.md", "description.md", "info.md"}:
            preferred.append(p)
    if preferred:
        return preferred[0]
    # any md
    mds = [p for p in episode_dir.glob("*.md") if p.is_file()]
    return mds[0] if mds else None


def parse_youtube_meta(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    title = ""
    m = re.search(r"##\s*标题建议\s*\n(.+)", text)
    if m:
        title = m.group(1).strip()
    if not title:
        m = re.search(r"^#\s+(.+)$", text, flags=re.M)
        if m:
            title = m.group(1).strip()
    if not title:
        # first non-empty line
        for line in text.splitlines():
            line = line.strip().lstrip("#").strip()
            if line:
                title = line[:120]
                break
    intro = ""
    m2 = re.search(r"##\s*简介\s*\n([\s\S]*?)(?:\n##\s|\Z)", text)
    if m2:
        intro = m2.group(1).strip()
    if not intro:
        intro = text[:800]
    return {"title": title, "description": intro, "raw_path": str(path)}


def discover_assets(
    episode_dir: Path,
    *,
    video_name: str | None = None,
    prefer_proxy: Path | None = None,
    explicit_video: Path | None = None,
    explicit_srt: Path | None = None,
) -> EpisodeAssets:
    episode_dir = episode_dir.resolve()
    if not episode_dir.is_dir():
        raise FileNotFoundError(f"episode dir not found: {episode_dir}")

    video: Path | None = None
    proxy: Path | None = None

    if explicit_video and explicit_video.exists():
        video = explicit_video.resolve()
    if prefer_proxy and prefer_proxy.exists():
        proxy = prefer_proxy.resolve()
        if video is None:
            video = proxy

    if video is None:
        videos = find_videos(episode_dir)
        if not videos:
            # also check sibling proxy paths
            raise FileNotFoundError(f"No video found under {episode_dir}")
        # choose best: prefer proxy-named if present, else largest mp4/mov
        ranked = sorted(
            videos,
            key=lambda p: (
                0 if "proxy" in p.name.lower() else 1,
                0 if p.suffix.lower() == ".mp4" else 1,
                -p.stat().st_size,
            ),
        )
        video = ranked[0]
        for p in ranked:
            if "proxy" in p.name.lower():
                proxy = p
                break

    if explicit_srt and explicit_srt.exists():
        srt = explicit_srt.resolve()
    else:
        srts = find_srts(episode_dir)
        if not srts:
            raise FileNotFoundError(f"No SRT found under {episode_dir}")
        srt = srts[0]

    # validate srt parses
    cues = parse_srt(srt)
    if not cues:
        # try next srt
        for alt in find_srts(episode_dir):
            if alt == srt:
                continue
            if parse_srt(alt):
                srt = alt
                cues = parse_srt(alt)
                break
    if not cues:
        raise RuntimeError(f"SRT parsed empty: {srt}")

    meta = find_meta(episode_dir)
    name = video_name or episode_dir.name
    return EpisodeAssets(
        episode_dir=episode_dir,
        video_name=name,
        video=video,
        srt=srt,
        meta=meta,
        proxy=proxy,
        extras={"cue_count": len(cues)},
    )
