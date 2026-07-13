"""Read/write review decisions for an episode output dir."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def list_episodes(outputs_root: Path) -> list[dict[str, Any]]:
    outputs_root = outputs_root.resolve()
    if not outputs_root.exists():
        return []
    items = []
    for p in sorted(outputs_root.iterdir()):
        if not p.is_dir():
            continue
        if (p / "source_manifest.json").exists() or any(p.glob("clip_*/edit_plan.json")):
            clips = [c.name for c in sorted(p.glob("clip_*")) if c.is_dir() and "stage_b" not in c.name]
            items.append({"name": p.name, "path": str(p), "clip_count": len(clips), "clips": clips})
    return items


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def list_clips(episode_out: Path) -> list[dict[str, Any]]:
    episode_out = episode_out.resolve()
    clips = []
    for p in sorted(episode_out.glob("clip_*")):
        if not p.is_dir() or "stage_b" in p.name:
            continue
        plan = load_json(p / "edit_plan.json", {})
        review = load_json(p / "review.json", {}) or {}
        status = review.get("status") or plan.get("status") or "pending_review"
        files = {
            "preview": (p / "preview.mp4").exists(),
            "srt": (p / "subtitle.srt").exists(),
            "ass": (p / "subtitle.ass").exists(),
            "cover": (p / "cover.png").exists(),
            "publish": (p / "publish.md").exists(),
            "handoff": (p / "draft_handoff").is_dir(),
        }
        clips.append(
            {
                "id": p.name,
                "title": plan.get("title") or p.name,
                "score": plan.get("score"),
                "duration": plan.get("duration"),
                "hook_type": plan.get("hook_type"),
                "style_id": plan.get("style_id"),
                "reasons": plan.get("reasons") or [],
                "risks": plan.get("risks") or [],
                "structure": plan.get("structure") or [],
                "segments": plan.get("segments") or [],
                "status": status,
                "mark": review.get("mark") or "none",  # keep | delete | regenerate | none
                "notes": review.get("notes") or "",
                "files": files,
                "paths": {
                    "dir": str(p),
                    "preview": f"/media/{episode_out.name}/{p.name}/preview.mp4",
                    "cover": f"/media/{episode_out.name}/{p.name}/cover.png",
                    "publish": f"/media/{episode_out.name}/{p.name}/publish.md",
                    "srt": f"/media/{episode_out.name}/{p.name}/subtitle.srt",
                },
            }
        )
    return clips


def get_clip(episode_out: Path, clip_id: str) -> dict[str, Any]:
    for c in list_clips(episode_out):
        if c["id"] == clip_id:
            plan = load_json(episode_out / clip_id / "edit_plan.json", {})
            c["edit_plan"] = plan
            c["publish_md"] = (episode_out / clip_id / "publish.md").read_text(encoding="utf-8") if (episode_out / clip_id / "publish.md").exists() else ""
            c["source_map"] = load_json(episode_out / clip_id / "source_map.json", {})
            c["review"] = load_json(episode_out / clip_id / "review.json", {}) or {}
            return c
    raise KeyError(clip_id)


def update_review(
    episode_out: Path,
    clip_id: str,
    *,
    mark: str | None = None,
    status: str | None = None,
    notes: str | None = None,
    style_id: str | None = None,
    segments: list[dict] | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    clip_dir = episode_out / clip_id
    if not clip_dir.exists():
        raise FileNotFoundError(clip_dir)
    review = load_json(clip_dir / "review.json", {}) or {}
    if mark is not None:
        review["mark"] = mark
        if mark == "keep":
            review["status"] = "kept"
        elif mark == "delete":
            review["status"] = "deleted"
        elif mark == "regenerate":
            review["status"] = "regenerate"
    if status is not None:
        review["status"] = status
    if notes is not None:
        review["notes"] = notes
    review["updated_at"] = datetime.now(timezone.utc).isoformat()
    save_json(clip_dir / "review.json", review)

    plan = load_json(clip_dir / "edit_plan.json", {}) or {}
    changed = False
    if style_id is not None:
        plan["style_id"] = style_id
        changed = True
    if title is not None:
        plan["title"] = title
        changed = True
    if segments is not None:
        # recompute timeline
        cursor = 0.0
        new_segs = []
        source_map = []
        for s in segments:
            ss = float(s["source_start"])
            se = float(s["source_end"])
            dur = max(0.2, se - ss)
            new_segs.append(
                {
                    "source_start": ss,
                    "source_end": se,
                    "timeline_start": round(cursor, 3),
                    "timeline_end": round(cursor + dur, 3),
                    "role": s.get("role") or "",
                    "title": s.get("title") or "",
                }
            )
            source_map.append(
                {
                    "timeline_start": round(cursor, 3),
                    "timeline_end": round(cursor + dur, 3),
                    "source_start": ss,
                    "source_end": se,
                    "label": s.get("title") or "",
                }
            )
            cursor += dur
        plan["segments"] = new_segs
        plan["duration"] = round(cursor, 3)
        plan["structure"] = [s.get("role") or "" for s in new_segs]
        save_json(clip_dir / "source_map.json", {"clip_id": clip_id, "map": source_map})
        changed = True
    if review.get("status"):
        plan["status"] = review["status"]
        changed = True
    if changed:
        plan["updated_at"] = datetime.now(timezone.utc).isoformat()
        save_json(clip_dir / "edit_plan.json", plan)
    return get_clip(episode_out, clip_id)


def reorder_segments(episode_out: Path, clip_id: str, order: list[int]) -> dict[str, Any]:
    plan = load_json(episode_out / clip_id / "edit_plan.json", {}) or {}
    segs = plan.get("segments") or []
    if not segs:
        raise ValueError("no segments")
    if sorted(order) != list(range(len(segs))):
        raise ValueError(f"order must be permutation of 0..{len(segs)-1}")
    new_segs = [segs[i] for i in order]
    return update_review(episode_out, clip_id, segments=new_segs)


def trim_segment(
    episode_out: Path,
    clip_id: str,
    index: int,
    *,
    source_start: float | None = None,
    source_end: float | None = None,
) -> dict[str, Any]:
    plan = load_json(episode_out / clip_id / "edit_plan.json", {}) or {}
    segs = list(plan.get("segments") or [])
    if index < 0 or index >= len(segs):
        raise IndexError(index)
    if source_start is not None:
        segs[index]["source_start"] = float(source_start)
    if source_end is not None:
        segs[index]["source_end"] = float(source_end)
    if float(segs[index]["source_end"]) <= float(segs[index]["source_start"]) + 0.2:
        raise ValueError("segment too short")
    return update_review(episode_out, clip_id, segments=segs)


def delete_segment(episode_out: Path, clip_id: str, index: int) -> dict[str, Any]:
    plan = load_json(episode_out / clip_id / "edit_plan.json", {}) or {}
    segs = list(plan.get("segments") or [])
    if index < 0 or index >= len(segs):
        raise IndexError(index)
    if len(segs) <= 1:
        raise ValueError("cannot delete last segment")
    segs.pop(index)
    return update_review(episode_out, clip_id, segments=segs)
