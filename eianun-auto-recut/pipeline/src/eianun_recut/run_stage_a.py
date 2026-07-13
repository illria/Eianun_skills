"""Stage A runner: ingest → candidates → render top clips → write outputs."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
USER_ASSET_SOURCE = ROOT.parent / "assets" / "user_assets" / "source"
SRC = Path(__file__).resolve().parent
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common import (  # noqa: E402
    remap_cues_to_timeline,
    write_json,
    write_srt,
)
from highlights import discover_candidates  # noqa: E402
from ingest import discover_assets, parse_youtube_meta  # noqa: E402
from renderer import probe_duration, render_vertical_preview  # noqa: E402
from common import parse_srt  # noqa: E402


def build_publish_md(candidate: dict, meta: dict) -> str:
    title = candidate["title"]
    yt = meta.get("title") or "科技教程长视频"
    reasons = "；".join(candidate.get("reasons", [])[:3])
    tags = ["免费AIAPI", "大模型", "Token", "AI工具", "程序员", "GitHub", "服务器部署", "效率工具"]
    lines = [
        f"# {title}",
        "",
        "## 抖音标题候选",
        f"1. {title}｜亲测能用",
        f"2. 别再本地硬扛了：{title}",
        f"3. 一条长视频拆出来的干货：{title}",
        "",
        "## 简介",
        f"来源长视频：《{yt}》",
        f"这条短视频结构：{' → '.join(candidate.get('structure', []))}",
        f"入选理由：{reasons or '高信息密度科技教程片段'}",
        "完整申请与部署步骤见原片。",
        "",
        "## 话题",
        " ".join(f"#{t}" for t in tags),
        "",
        "## 置顶评论建议",
        "你更想看哪段完整版：免费 API 申请清单、聚合面板配置，还是服务器部署？评论区扣 1/2/3。",
        "",
        "## 风险提示",
    ]
    for risk in candidate.get("risks") or ["无明显自动风险，发布前人工过一遍字幕与关键 UI。"]:
        lines.append(f"- {risk}")
    lines.append("")
    return "\n".join(lines)


def run(
    episode_dir: Path,
    output_root: Path,
    video_name: str | None,
    render_top: int,
    use_proxy: Path | None,
    *,
    mode: str = "auto",
    explicit_video: Path | None = None,
    explicit_srt: Path | None = None,
) -> Path:
    assets = discover_assets(
        episode_dir,
        video_name=video_name,
        prefer_proxy=use_proxy,
        explicit_video=explicit_video,
        explicit_srt=explicit_srt,
    )
    video_name = assets.video_name
    output_root = output_root.resolve()
    out_dir = output_root / video_name
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = parse_youtube_meta(assets.meta)
    cues = parse_srt(assets.srt)
    if not cues:
        raise RuntimeError("SRT parsed empty")

    duration = probe_duration(assets.video) or cues[-1].end
    manifest = {
        "video_name": video_name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_video": str(assets.video),
        "source_srt": str(assets.srt),
        "youtube_meta": meta,
        "duration_sec": duration,
        "cue_count": len(cues),
        "pipeline": "stage-a",
        "candidate_mode": mode,
        "assets": assets.to_dict(),
    }
    write_json(out_dir / "source_manifest.json", manifest)

    candidates = discover_candidates(cues, duration, top_k=max(6, render_top + 2), mode=mode)
    cand_payload = [c.to_dict() for c in candidates]
    write_json(out_dir / "candidates.json", {"count": len(cand_payload), "items": cand_payload, "mode": mode})

    selected = [c for c in candidates if c.id != "clip_continuous_baseline"][: max(1, render_top)]
    if len(selected) < render_top:
        selected.extend(
            [c for c in candidates if c.id == "clip_continuous_baseline"][: render_top - len(selected)]
        )

    rendered = []
    for cand in selected:
        clip_dir = out_dir / cand.id
        clip_dir.mkdir(parents=True, exist_ok=True)

        segs = [
            {
                "source_start": s.source_start,
                "source_end": s.source_end,
                "role": s.role,
                "title": s.title,
                "reason": s.reason,
            }
            for s in cand.segments
        ]

        cursor = 0.0
        timeline_segs = []
        source_map = []
        for s in segs:
            dur = s["source_end"] - s["source_start"]
            timeline_segs.append(
                {
                    "source_start": s["source_start"],
                    "source_end": s["source_end"],
                    "timeline_start": round(cursor, 3),
                    "timeline_end": round(cursor + dur, 3),
                    "role": s["role"],
                    "title": s["title"],
                }
            )
            source_map.append(
                {
                    "timeline_start": round(cursor, 3),
                    "timeline_end": round(cursor + dur, 3),
                    "source_start": s["source_start"],
                    "source_end": s["source_end"],
                    "label": s["title"],
                }
            )
            cursor += dur

        edit_plan = {
            "clip_id": cand.id,
            "title": cand.title,
            "hook_type": cand.hook_type,
            "score": cand.score,
            "duration": cand.duration,
            "structure": cand.structure,
            "reasons": cand.reasons,
            "risks": cand.risks,
            "segments": timeline_segs,
            "layout_note": "Stage A: 9:16 letterbox; Stage B adds UI crop/zoom",
            "status": "pending_review",
        }
        write_json(clip_dir / "edit_plan.json", edit_plan)
        write_json(clip_dir / "source_map.json", {"clip_id": cand.id, "map": source_map})

        remapped = remap_cues_to_timeline(cues, timeline_segs)
        write_srt(clip_dir / "subtitle.srt", remapped)

        publish = build_publish_md(cand.to_dict(), meta)
        (clip_dir / "publish.md").write_text(publish, encoding="utf-8")

        preview_path = clip_dir / "preview.mp4"
        print(f"[render] {cand.id} score={cand.score} dur={cand.duration:.1f}s segs={len(segs)}")
        render_vertical_preview(assets.video, segs, preview_path)
        actual_dur = probe_duration(preview_path)
        rendered.append(
            {
                "id": cand.id,
                "title": cand.title,
                "score": cand.score,
                "planned_duration": cand.duration,
                "preview_duration": actual_dur,
                "preview": str(preview_path),
                "subtitle": str(clip_dir / "subtitle.srt"),
                "publish": str(clip_dir / "publish.md"),
            }
        )
        print(f"  -> {preview_path} ({actual_dur:.1f}s)")

    summary = {
        "video_name": video_name,
        "source_manifest": str(out_dir / "source_manifest.json"),
        "candidates": str(out_dir / "candidates.json"),
        "rendered": rendered,
        "acceptance_notes": {
            "target_candidates": ">=3",
            "rendered_count": len(rendered),
            "duration_window_sec": [30, 90],
            "traceable": True,
        },
    }
    write_json(out_dir / "run_summary.json", summary)
    print(f"\nDone. Outputs under: {out_dir}")
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Eianun ReCut Stage A runner")
    parser.add_argument("--episode-dir", type=Path, default=USER_ASSET_SOURCE)
    parser.add_argument("--output-root", type=Path, default=ROOT / "outputs")
    parser.add_argument("--video-name", default=None)
    parser.add_argument("--render-top", type=int, default=3)
    parser.add_argument(
        "--proxy",
        type=Path,
        default=USER_ASSET_SOURCE / "proxy.mp4",
    )
    parser.add_argument("--video", type=Path, default=None, help="Explicit source video")
    parser.add_argument("--srt", type=Path, default=None, help="Explicit SRT")
    parser.add_argument("--mode", choices=["auto", "seeds", "generic"], default="auto")
    args = parser.parse_args()
    run(
        args.episode_dir,
        args.output_root,
        args.video_name,
        args.render_top,
        args.proxy if args.proxy and args.proxy.exists() else None,
        mode=args.mode,
        explicit_video=args.video,
        explicit_srt=args.srt,
    )


if __name__ == "__main__":
    main()
