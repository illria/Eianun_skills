"""Confirm review → re-render final clips + draft handoff into final/."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common import parse_srt, remap_cues_to_timeline, write_json, write_srt  # noqa: E402
from jianying import write_draft_handoff  # noqa: E402
from run_stage_b import run_clip_b  # noqa: E402
from styles import load_style, pick_style_for_hook  # noqa: E402


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_source_video(episode_out: Path) -> Path:
    manifest = episode_out / "source_manifest.json"
    if manifest.exists():
        m = _load(manifest)
        for key in ("source_video",):
            p = Path(m.get(key) or "")
            if p.exists():
                return p
        assets = m.get("assets") or {}
        for key in ("proxy", "video"):
            p = Path(assets.get(key) or "")
            if p.exists():
                return p
    raise FileNotFoundError(f"source video not found for {episode_out}")


def resolve_source_srt(episode_out: Path) -> Path:
    manifest = episode_out / "source_manifest.json"
    if manifest.exists():
        m = _load(manifest)
        p = Path(m.get("source_srt") or "")
        if p.exists():
            return p
        assets = m.get("assets") or {}
        p = Path(assets.get("srt") or "")
        if p.exists():
            return p
    raise FileNotFoundError("source srt not found")


def refresh_clip_subtitles(episode_out: Path, clip_id: str) -> None:
    clip_dir = episode_out / clip_id
    plan = _load(clip_dir / "edit_plan.json")
    cues = parse_srt(resolve_source_srt(episode_out))
    remapped = remap_cues_to_timeline(cues, plan.get("segments") or [])
    write_srt(clip_dir / "subtitle.srt", remapped)


def finalize_episode(
    episode_out: Path,
    *,
    only_kept: bool = True,
    burn_subtitles: bool = True,
    handoff: bool = True,
    reuse_existing: bool = True,
) -> dict[str, Any]:
    episode_out = episode_out.resolve()
    source = resolve_source_video(episode_out)
    final_root = episode_out / "final"
    if final_root.exists():
        shutil.rmtree(final_root)
    final_root.mkdir(parents=True, exist_ok=True)

    selected = []
    for clip_dir in sorted(episode_out.glob("clip_*")):
        if not clip_dir.is_dir() or "stage_b" in clip_dir.name:
            continue
        review = {}
        if (clip_dir / "review.json").exists():
            review = _load(clip_dir / "review.json")
        plan = _load(clip_dir / "edit_plan.json")
        mark = review.get("mark") or "none"
        status = review.get("status") or plan.get("status") or "pending_review"
        if only_kept and mark not in {"keep", "kept"} and status not in {"kept", "approved", "final"}:
            # if nothing marked, include all non-deleted
            if mark == "delete" or status == "deleted":
                continue
            # default: if no reviews at all later, include all
            pass
        if mark == "delete" or status == "deleted":
            continue
        selected.append(clip_dir.name)

    # If user never marked anything, export all non-deleted
    if only_kept:
        any_keep = False
        for cid in list(selected):
            rev = _load(episode_out / cid / "review.json") if (episode_out / cid / "review.json").exists() else {}
            if rev.get("mark") in {"keep", "kept"} or rev.get("status") in {"kept", "approved", "final"}:
                any_keep = True
                break
        if any_keep:
            selected = [
                cid
                for cid in selected
                if (_load(episode_out / cid / "review.json") if (episode_out / cid / "review.json").exists() else {}).get("mark")
                in {"keep", "kept"}
                or (_load(episode_out / cid / "review.json") if (episode_out / cid / "review.json").exists() else {}).get("status")
                in {"kept", "approved", "final"}
            ]

    results = []
    for cid in selected:
        clip_dir = episode_out / cid
        refresh_clip_subtitles(episode_out, cid)
        plan = _load(clip_dir / "edit_plan.json")
        style_id = plan.get("style_id")
        if not style_id:
            style = pick_style_for_hook(plan.get("hook_type") or "")
            style_id = style.id
            plan["style_id"] = style_id
            write_json(clip_dir / "edit_plan.json", plan)

        out_dir = final_root / cid
        stage_b = episode_out / f"{cid}_stage_b"
        can_reuse = (
            reuse_existing
            and stage_b.exists()
            and (stage_b / "preview.mp4").exists()
            and (clip_dir / "review.json").exists()
        )
        # if segments/style changed after stage_b, re-render
        if can_reuse:
            b_plan = _load(stage_b / "edit_plan.json") if (stage_b / "edit_plan.json").exists() else {}
            if b_plan.get("style_id") != style_id or b_plan.get("segments") != plan.get("segments"):
                can_reuse = False
        if can_reuse:
            print(f"[final] reusing stage_b for {cid}")
            if out_dir.exists():
                shutil.rmtree(out_dir)
            shutil.copytree(stage_b, out_dir)
            # refresh publish from clip_dir
            if (clip_dir / "publish.md").exists():
                shutil.copy2(clip_dir / "publish.md", out_dir / "publish.md")
            if handoff:
                write_draft_handoff(out_dir)
        else:
            print(f"[final] rendering {cid} style={style_id}")
            run_clip_b(
                source_video=source,
                clip_dir=clip_dir,
                out_dir=out_dir,
                burn_subtitles=burn_subtitles,
                handoff=handoff,
                style_id=style_id,
            )
        # mark final
        plan = _load(out_dir / "edit_plan.json")
        plan["status"] = "final"
        plan["finalized_at"] = datetime.now(timezone.utc).isoformat()
        write_json(out_dir / "edit_plan.json", plan)
        # also copy publish
        if (clip_dir / "publish.md").exists():
            shutil.copy2(clip_dir / "publish.md", out_dir / "publish.md")
        results.append(
            {
                "id": cid,
                "title": plan.get("title"),
                "dir": str(out_dir),
                "preview": str(out_dir / "preview.mp4"),
                "cover": str(out_dir / "cover.png"),
                "handoff": str(out_dir / "draft_handoff") if (out_dir / "draft_handoff").is_dir() else None,
            }
        )

    summary = {
        "episode": episode_out.name,
        "finalized_at": datetime.now(timezone.utc).isoformat(),
        "source_video": str(source),
        "count": len(results),
        "clips": results,
    }
    write_json(final_root / "final_summary.json", summary)
    # convenience: pack all publish into one
    pub_lines = [f"# {episode_out.name} 最终发布清单", ""]
    for r in results:
        pub_lines.append(f"## {r['id']} — {r['title']}")
        pub_path = Path(r["dir"]) / "publish.md"
        if pub_path.exists():
            pub_lines.append(pub_path.read_text(encoding="utf-8"))
        pub_lines.append("")
    (final_root / "ALL_PUBLISH.md").write_text("\n".join(pub_lines), encoding="utf-8")
    return summary
