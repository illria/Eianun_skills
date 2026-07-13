"""Shared helpers for Stage A pipeline."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass
class Cue:
    index: int
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def parse_timecode(value: str) -> float:
    value = value.strip().replace(",", ".")
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def format_timecode(seconds: float, srt: bool = True) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis == 1000:
        secs += 1
        millis = 0
    if secs == 60:
        minutes += 1
        secs = 0
    if minutes == 60:
        hours += 1
        minutes = 0
    sep = "," if srt else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{millis:03d}"


def parse_srt(path: Path) -> list[Cue]:
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return []
    blocks = re.split(r"\n\s*\n", raw)
    cues: list[Cue] = []
    for block in blocks:
        lines = [line.strip("﻿") for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        # allow missing numeric index
        if "-->" in lines[0]:
            timing = lines[0]
            text_lines = lines[1:]
            index = len(cues) + 1
        else:
            try:
                index = int(lines[0])
            except ValueError:
                index = len(cues) + 1
            timing = lines[1]
            text_lines = lines[2:]
        if "-->" not in timing:
            continue
        start_s, end_s = [part.strip() for part in timing.split("-->")]
        # drop optional positioning
        start_s = start_s.split(" ")[0]
        end_s = end_s.split(" ")[0]
        text = " ".join(text_lines).strip()
        if not text:
            continue
        cues.append(Cue(index=index, start=parse_timecode(start_s), end=parse_timecode(end_s), text=text))
    cues.sort(key=lambda c: (c.start, c.end))
    return cues


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_srt(path: Path, cues: Iterable[Cue]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for i, cue in enumerate(cues, start=1):
        blocks.append(
            f"{i}\n{format_timecode(cue.start)} --> {format_timecode(cue.end)}\n{cue.text}\n"
        )
    path.write_text("\n".join(blocks).rstrip() + "\n", encoding="utf-8")


def cue_text_join(cues: list[Cue], start: float, end: float) -> str:
    parts = [c.text for c in cues if c.end > start and c.start < end]
    return " ".join(parts).strip()


def cues_in_range(cues: list[Cue], start: float, end: float) -> list[Cue]:
    return [c for c in cues if c.end > start and c.start < end]


def remap_cues_to_timeline(
    cues: list[Cue],
    segments: list[dict[str, float]],
) -> list[Cue]:
    """Map source-time cues onto a concatenated timeline defined by segments.

    segments: [{source_start, source_end, timeline_start}, ...]
    """
    remapped: list[Cue] = []
    for seg in segments:
        ss, se, ts = seg["source_start"], seg["source_end"], seg["timeline_start"]
        for cue in cues_in_range(cues, ss, se):
            local_start = max(cue.start, ss) - ss
            local_end = min(cue.end, se) - ss
            if local_end - local_start < 0.08:
                continue
            remapped.append(
                Cue(
                    index=len(remapped) + 1,
                    start=ts + local_start,
                    end=ts + local_end,
                    text=cue.text,
                )
            )
    return remapped


def dataclass_list(items: list[Any]) -> list[dict]:
    return [asdict(item) if hasattr(item, "__dataclass_fields__") else item for item in items]
