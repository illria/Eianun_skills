"""Stage B runner: reframe + ASS + cover + draft handoff for Stage A clips."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
USER_ASSET_SOURCE = ROOT.parent / "assets" / "user_assets" / "source"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common import parse_srt, write_json  # noqa: E402
from cover import make_vertical_cover  # noqa: E402
from jianying import write_draft_handoff  # noqa: E402
from renderer_b import probe_duration, render_stage_b_preview  # noqa: E402
from style_recipe import load_recipe, recipe_to_ass_params, write_recipe  # noqa: E402
from styles import pick_style_for_hook  # noqa: E402
from subtitles_ass import write_ass_from_cues  # noqa: E402
from visual import plan_segment_layouts  # noqa: E402


def run_clip_b(
    *,
    source_video: Path,
    clip_dir: Path,
    out_dir: Path,
    burn_subtitles: bool = True,
    handoff: bool = True,
    style_id: str | None = None,
    recipe_id: str | None = None,
) -> Path:
    clip_dir = clip_dir.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = json.loads((clip_dir / "edit_plan.json").read_text(encoding="utf-8"))
    srt_path = clip_dir / "subtitle.srt"
    if not srt_path.exists():
        raise FileNotFoundError(srt_path)

    recipe_id = recipe_id or plan.get("recipe_id") or "douyin_tech_default"
    style = pick_style_for_hook(plan.get("hook_type") or "")
    if style_id:
        from styles import load_style
        style = load_style(style_id)
    recipe = load_recipe(recipe_id)
    recipe_ass = recipe_to_ass_params(recipe)

    segments = plan["segments"]
    render_segments = plan.get("visual_segments") or segments
    print(f"[B] {plan['clip_id']} style={style.id} chapters={len(segments)} shots={len(render_segments)}")
    layouts = plan_segment_layouts(
        source_video,
        render_segments,
        samples_per_seg=5,
        visual_bias=style.visual_bias,
    )
    layout_payload = [lay.to_dict() for lay in layouts]
    write_json(out_dir / "visual_plan.json", {"clip_id": plan["clip_id"], "style_id": style.id, "layouts": layout_payload})

    for lay in layouts:
        print(
            f"  - [{lay.role}] {lay.kind}/{lay.strategy} "
            f"zoom={lay.crop['zoom']} cx={lay.crop['cx']} cy={lay.crop['cy']}  {lay.title}"
        )

    cues = parse_srt(srt_path)
    ass_path = out_dir / "subtitle.ass"
    margin_v = int(style.ass.get("margin_v") or recipe_ass.get("margin_v") or 160)
    if layouts and layouts[0].strategy == "screen_zoom":
        margin_v = max(margin_v, 200)
    font_size = int(style.ass.get("font_size") or recipe_ass.get("font_size") or 46)
    max_chars = int(style.ass.get("max_chars") or recipe_ass.get("max_chars") or 12)
    highlight = bool(style.ass.get("highlight", True))
    write_ass_from_cues(
        cues,
        ass_path,
        margin_v=margin_v,
        font_size=font_size,
        max_chars=max_chars,
        highlight=highlight,
    )
    (out_dir / "subtitle.srt").write_text(srt_path.read_text(encoding="utf-8"), encoding="utf-8")

    result_seg = next((s for s in segments if s.get("role") in {"钩子", "结果", "验证"}), segments[0])
    cover_t = (float(result_seg["source_start"]) + float(result_seg["source_end"])) / 2
    cover_layout = next((l for l in layouts if l.role == result_seg.get("role")), layouts[0])
    cover_path = out_dir / "cover.png"
    make_vertical_cover(
        source_video,
        cover_path,
        title=plan.get("title") or "短视频候选",
        badge=style.cover_badge or ("先看结果" if plan.get("hook_type") == "结果前置" else "干货拆条"),
        t=cover_t,
        crop_cx=cover_layout.crop["cx"],
        crop_cy=cover_layout.crop["cy"],
        zoom=max(1.2, cover_layout.crop["zoom"]),
    )
    print(f"[B] cover -> {cover_path}")

    preview_path = out_dir / "preview.mp4"
    print(f"[B] rendering preview (burn_subs={burn_subtitles})...")
    render_stage_b_preview(
        source_video,
        layouts,
        preview_path,
        ass_path=ass_path,
        burn_subtitles=burn_subtitles,
    )
    dur = probe_duration(preview_path)
    print(f"[B] preview -> {preview_path} ({dur:.1f}s)")

    b_plan = dict(plan)
    b_plan["stage"] = "B"
    b_plan["style_id"] = style.id
    b_plan["style_name"] = style.name
    b_plan["recipe_id"] = recipe_id
    b_plan["layout_note"] = "Stage B: screen reframe + ASS burn-in + cover + style pack"
    b_plan["visual_layouts"] = layout_payload
    b_plan["created_at"] = datetime.now(timezone.utc).isoformat()
    write_json(out_dir / "edit_plan.json", b_plan)

    for name in ("publish.md", "source_map.json"):
        src = clip_dir / name
        if src.exists():
            (out_dir / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    # attach style recipe copy into clip
    write_recipe(recipe, out_dir / "style_recipe.json")

    handoff_dir = None
    if handoff:
        handoff_dir = write_draft_handoff(out_dir, edit_plan=b_plan)
        print(f"[B] draft_handoff -> {handoff_dir}")

    summary = {
        "stage": "B",
        "clip_id": plan["clip_id"],
        "title": plan.get("title"),
        "style_id": style.id,
        "recipe_id": recipe_id,
        "preview": str(preview_path),
        "preview_duration": dur,
        "ass": str(ass_path),
        "cover": str(cover_path),
        "visual_plan": str(out_dir / "visual_plan.json"),
        "draft_handoff": str(handoff_dir) if handoff_dir else None,
        "layouts": [
            {"role": l.role, "kind": l.kind, "strategy": l.strategy, "crop": l.crop}
            for l in layouts
        ],
    }
    write_json(out_dir / "stage_b_summary.json", summary)
    return out_dir


def run_batch(
    *,
    source_video: Path,
    episode_out: Path,
    clip_ids: list[str] | None = None,
    burn_subtitles: bool = True,
    handoff: bool = True,
    recipe_id: str | None = None,
) -> list[Path]:
    episode_out = episode_out.resolve()
    if clip_ids is None:
        # discover stage-A clip dirs
        clip_ids = sorted(
            p.name
            for p in episode_out.iterdir()
            if p.is_dir() and p.name.startswith("clip_") and (p / "edit_plan.json").exists()
            and not p.name.endswith("_stage_b")
            and "stage_b" not in p.name
        )
    results = []
    for cid in clip_ids:
        clip_dir = episode_out / cid
        if not (clip_dir / "edit_plan.json").exists():
            print(f"[B] skip missing {clip_dir}")
            continue
        out_dir = episode_out / f"{cid}_stage_b"
        # also write final pack into clip_dir itself for standard output layout
        run_clip_b(
            source_video=source_video,
            clip_dir=clip_dir,
            out_dir=out_dir,
            burn_subtitles=burn_subtitles,
            handoff=handoff,
            recipe_id=recipe_id,
        )
        # promote key stage-B artifacts into standard clip folder for final delivery
        for name in (
            "preview.mp4",
            "subtitle.ass",
            "cover.png",
            "visual_plan.json",
            "style_recipe.json",
            "stage_b_summary.json",
        ):
            src = out_dir / name
            if src.exists():
                if name == "preview.mp4":
                    # keep stage-A preview as preview_stage_a.mp4 if present
                    a_prev = clip_dir / "preview.mp4"
                    if a_prev.exists() and not (clip_dir / "preview_stage_a.mp4").exists():
                        a_prev.replace(clip_dir / "preview_stage_a.mp4")
                (clip_dir / name).write_bytes(src.read_bytes())
        # rewrite edit_plan in clip_dir with stage B
        if (out_dir / "edit_plan.json").exists():
            (clip_dir / "edit_plan.json").write_text(
                (out_dir / "edit_plan.json").read_text(encoding="utf-8"), encoding="utf-8"
            )
        if handoff:
            write_draft_handoff(clip_dir)
        results.append(out_dir)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Eianun ReCut Stage B")
    parser.add_argument(
        "--source",
        type=Path,
        default=USER_ASSET_SOURCE / "proxy.mp4",
    )
    parser.add_argument(
        "--clip-dir",
        type=Path,
        default=None,
        help="Single Stage A clip dir; omit with --batch",
    )
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument(
        "--episode-out",
        type=Path,
        default=ROOT / "outputs" / "new_project",
        help="Episode output root for --batch",
    )
    parser.add_argument("--batch", action="store_true", help="Process all clip_* under episode-out")
    parser.add_argument("--clips", nargs="*", default=None, help="Clip ids for batch")
    parser.add_argument("--no-burn", action="store_true")
    parser.add_argument("--no-handoff", action="store_true")
    parser.add_argument("--style", default=None)
    parser.add_argument("--recipe", default=None, help="Override the recipe; otherwise read recipe_id from edit_plan.json")
    args = parser.parse_args()

    if args.batch or args.clip_dir is None:
        run_batch(
            source_video=args.source,
            episode_out=args.episode_out,
            clip_ids=args.clips,
            burn_subtitles=not args.no_burn,
            handoff=not args.no_handoff,
            recipe_id=args.recipe,
        )
    else:
        out = args.out_dir or (args.clip_dir.parent / f"{args.clip_dir.name}_stage_b")
        run_clip_b(
            source_video=args.source,
            clip_dir=args.clip_dir,
            out_dir=out,
            burn_subtitles=not args.no_burn,
            handoff=not args.no_handoff,
            style_id=args.style,
            recipe_id=args.recipe,
        )


if __name__ == "__main__":
    main()
