"""Build a coherence-first tutorial cut from the latest AI剪口播 transcript.

The source is a long screen-recorded tutorial.  This plan intentionally keeps
one source-order storyline instead of selecting isolated highlights:

    16亿免费额度 -> 实测一个平台 -> 导航库 -> 自建中转站 -> 选择建议

The result stays traceable/editable through edit_plan.json/source_map.json and
is rendered by the existing Stage-B vertical preview pipeline.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "eianun_recut"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from common import format_timecode, write_json  # noqa: E402
from run_stage_b import run_clip_b  # noqa: E402
from style_recipe import load_recipe, summarize_recipe  # noqa: E402


REFERENCE_RECIPE_ID = "reference_fast_explainer"


# Sentence ranges are inclusive. The ranges stay in source order and keep the
# connective sentences that explain why the next step follows. Visual shots
# are derived from these chapter ranges below, so the editor gets both a
# coherent story spine and frequent sentence-level changes.
CHAPTERS = [
    (3, 23, "结果承诺", "16亿免费额度：先说清楚能解决什么", "钩子"),
    (24, 52, "实测证明", "先看高强度使用和稳定返回", "验证"),
    (53, 68, "进入教程", "从实测转入申请、部署和汇聚流程", "过渡"),
    (69, 114, "服务器与 Node 前置", "准备 Linux 服务器并安装 Node 20", "步骤"),
    (115, 131, "克隆项目并安装依赖", "拉取 free-llm-api 并确认安装成功", "步骤"),
    (132, 163, "构建并启动面板", "构建前端、启动服务并添加 API Key", "操作"),
    (164, 219, "配置后台常驻", "让服务 24 小时运行并检查绿色状态", "验证"),
    (220, 249, "示范申请 Gemini API", "申请第一个 Key 并检查健康状态", "操作"),
    (250, 271, "第二个供应商", "继续申请并验证第二个 API", "操作"),
    (272, 320, "GitHub Models 接入", "创建 token、添加模型并接入面板", "操作"),
    (321, 354, "补充供应商入口", "说明其他免费渠道的申请入口", "步骤"),
    (355, 403, "NVIDIA API 验证", "申请 NVIDIA Key 并确认调用成功", "验证"),
    (404, 539, "其余供应商流程", "其余平台按同样的申请、添加、检查流程处理", "步骤"),
    (540, 604, "Fallback 排序", "把多个模型汇聚、排序并测试调用", "操作"),
    (605, 617, "准备接入智能体", "选择稳定模型并准备基础链接", "过渡"),
    (618, 728, "接入智能体并验证", "把聚合 API 接到智能体并确认返回", "操作"),
    (729, 773, "排查失败并调整", "关闭失败渠道、调整顺序并再次验证", "验证"),
    (774, 785, "总结与下一步", "免费 API 适合学习测试，生产环境选择付费模型", "CTA"),
]


def load_sentence_rows(transcript_dir: Path, analysis_dir: Path) -> list[dict]:
    words = json.loads((transcript_dir / "subtitles_words.json").read_text(encoding="utf-8"))
    sentence_map = json.loads((analysis_dir / "sentence_map.json").read_text(encoding="utf-8"))
    analysis_lines = (analysis_dir / "analysis.txt").read_text(encoding="utf-8").splitlines()
    rows: list[dict] = []
    for idx, mapping in enumerate(sentence_map):
        start_idx = int(mapping["startIdx"])
        end_idx = int(mapping["endIdx"])
        span = [w for w in words[start_idx : end_idx + 1] if not w.get("isGap") and w.get("text")]
        if not span:
            continue
        text = analysis_lines[idx].split(": ", 1)[1] if ": " in analysis_lines[idx] else ""
        rows.append({
            "index": idx,
            "start": float(span[0]["start"]),
            "end": float(span[-1]["end"]),
            "text": text,
        })
    return rows


def build_visual_segments(rows: list[dict], chapter_segments: list[dict], max_shot_sec: float) -> list[dict]:
    """Split each coherent chapter into short sentence-boundary shots.

    The source ranges stay contiguous inside a chapter, including the small
    gaps between subtitle sentences. This keeps audio and subtitle timing
    aligned while giving Stage B frequent visual change points.
    """
    by_index = {row["index"]: row for row in rows}
    shots: list[dict] = []
    for chapter in chapter_segments:
        chapter_rows = [
            by_index[index]
            for index in range(int(chapter["sentence_start"]), int(chapter["sentence_end"]) + 1)
            if index in by_index
        ]
        if not chapter_rows:
            continue
        cursor = float(chapter["timeline_start"])
        group: list[dict] = []

        def flush(next_start: float | None = None) -> None:
            nonlocal cursor, group
            if not group:
                return
            source_start = float(group[0]["start"])
            source_end = float(next_start if next_start is not None else group[-1]["end"])
            duration = max(0.01, source_end - source_start)
            shots.append({
                "source_start": round(source_start, 3),
                "source_end": round(source_end, 3),
                "timeline_start": round(cursor, 3),
                "timeline_end": round(cursor + duration, 3),
                "role": chapter["role"],
                "chapter": chapter["chapter"],
                "chapter_no": chapter["chapter_no"],
                "title": group[0]["text"],
                "sentence_start": group[0]["index"],
                "sentence_end": group[-1]["index"],
            })
            cursor += duration
            group = []

        for row in chapter_rows:
            if group and float(row["end"]) - float(group[0]["start"]) > max_shot_sec:
                # Include the gap before the next sentence in the preceding
                # shot, so the chapter duration and subtitle alignment remain
                # stable after splitting.
                flush(float(row["start"]))
            group.append(row)
        flush()
    return shots


def build_plan(rows: list[dict], clip_id: str, recipe: dict) -> tuple[dict, list[dict]]:
    by_index = {r["index"]: r for r in rows}
    chapter_segments: list[dict] = []
    cursor = 0.0
    selected_sentences: list[int] = []
    for chapter_no, (start_idx, end_idx, chapter, title, role) in enumerate(CHAPTERS, start=1):
        chosen = [by_index[i] for i in range(start_idx, end_idx + 1) if i in by_index]
        if not chosen:
            raise RuntimeError(f"no transcript rows for sentence range {start_idx}-{end_idx}")
        source_start = chosen[0]["start"]
        source_end = chosen[-1]["end"]
        duration = source_end - source_start
        chapter_segments.append({
            "source_start": round(source_start, 3),
            "source_end": round(source_end, 3),
            "timeline_start": round(cursor, 3),
            "timeline_end": round(cursor + duration, 3),
            "role": role,
            "chapter": chapter,
            "chapter_no": chapter_no,
            "title": title,
            "sentence_start": start_idx,
            "sentence_end": end_idx,
        })
        cursor += duration
        selected_sentences.extend(range(start_idx, end_idx + 1))

    pacing = recipe.get("pacing") or {}
    max_shot_sec = float(pacing.get("max_visual_change_sec") or 3.2)
    visual_segments = build_visual_segments(rows, chapter_segments, max_shot_sec)
    plan = {
        "clip_id": clip_id,
        "title": "免费 AI 资源怎么选：从实测到自建中转站",
        "hook_type": "操作闭环",
        "score": 0,
        "duration": round(cursor, 3),
        "segments": chapter_segments,
        "visual_segments": visual_segments,
        "structure": ["结果承诺", "实测证明", "部署前置", "配置面板", "多供应商", "Fallback", "智能体接入", "总结"],
        "reasons": [
            "先用16亿额度和高强度实测建立结果，再解释为什么要部署聚合 API",
            "按原教程顺序保留服务器、Node、项目、面板、Key、Fallback 和智能体接入的前置关系",
            f"章节内按完整句子拆成 {max_shot_sec:.1f}s 内的视觉段，避免只在章节级跳转",
        ],
        "risks": [
            "这是完整教程型版本，保留了多个供应商的重复申请流程；发布短视频时应从章节级再拆单集",
            "原视频中的平台额度和模型名称可能随时间变化，发布前建议复核字幕与页面信息",
        ],
        "transcript_preview": "16亿额度 → 稳定性实测 → 服务器部署 → 多供应商 Key → Fallback → 智能体接入 → 总结",
        "stage": "A",
        "style_id": "howto_steps",
        "recipe_id": REFERENCE_RECIPE_ID,
        "selection": {"sentence_ranges": [[a, b] for a, b, *_ in CHAPTERS], "sentence_count": len(selected_sentences)},
        "learning": {
            "source": recipe.get("source") or "本地参考节奏配方",
            "recipe_id": recipe.get("id") or REFERENCE_RECIPE_ID,
            "summary": summarize_recipe(recipe),
            "structure": recipe.get("structure") or [],
            "rules": {
                "avg_shot_sec": pacing.get("avg_shot_sec"),
                "max_visual_change_sec": pacing.get("max_visual_change_sec"),
                "action_feedback_max_sec": pacing.get("action_feedback_max_sec"),
                "dead_air_max_sec": pacing.get("dead_air_max_sec"),
            },
        },
    }
    return plan, chapter_segments


def write_timeline_subtitles(rows: list[dict], segments: list[dict], path: Path) -> None:
    by_index = {r["index"]: r for r in rows}
    blocks: list[str] = []
    cue_no = 1
    for seg in segments:
        offset = float(seg["timeline_start"]) - float(seg["source_start"])
        for idx in range(int(seg["sentence_start"]), int(seg["sentence_end"]) + 1):
            row = by_index.get(idx)
            if not row:
                continue
            start = float(row["start"]) + offset
            end = float(row["end"]) + offset
            blocks.append(
                f"{cue_no}\n{format_timecode(start)} --> {format_timecode(end)}\n{row['text']}"
            )
            cue_no += 1
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--transcript-dir", type=Path, required=True)
    parser.add_argument("--analysis-dir", type=Path, required=True)
    parser.add_argument("--clip-dir", type=Path, required=True)
    parser.add_argument("--stage-b-dir", type=Path, required=True)
    args = parser.parse_args()

    rows = load_sentence_rows(args.transcript_dir, args.analysis_dir)
    clip_id = args.clip_dir.name
    recipe = load_recipe(REFERENCE_RECIPE_ID)
    plan, segments = build_plan(rows, clip_id, recipe)
    args.clip_dir.mkdir(parents=True, exist_ok=True)
    write_json(args.clip_dir / "edit_plan.json", plan)
    write_timeline_subtitles(rows, plan["visual_segments"], args.clip_dir / "subtitle.srt")
    write_json(
        args.clip_dir / "source_map.json",
        {
            "clip_id": clip_id,
            "source_video": str(args.source),
            "transcript": str(args.transcript_dir / "subtitles_words.json"),
            "analysis": str(args.analysis_dir / "analysis.txt"),
            "strategy": "coherence_first_tutorial_chapters",
            "segments": segments,
            "visual_segments": plan["visual_segments"],
        },
    )
    (args.clip_dir / "publish.md").write_text(
        "# 免费 AI 资源怎么选：从实测到自建中转站\n\n"
        "这版按完整教程主线剪辑：16亿免费额度 → 硅基流动实测 → 资源导航库 → 自建中转站 → 选择建议。\n\n"
        f"自动剪辑读取参考节奏配方 `{recipe.get('id', REFERENCE_RECIPE_ID)}`：{summarize_recipe(recipe)}。\n\n"
        "发布前请复核平台额度、模型名称和页面信息。\n",
        encoding="utf-8",
    )
    run_clip_b(
        source_video=args.source,
        clip_dir=args.clip_dir,
        out_dir=args.stage_b_dir,
        # Keep the subtitle.srt/.ass editable; burning subtitles here would
        # fall back to a slow frame-by-frame PIL path on this machine.
        burn_subtitles=False,
        handoff=True,
        style_id="howto_steps",
        recipe_id=REFERENCE_RECIPE_ID,
    )
    # Keep the package self-contained and easy for the local review app to find.
    for name in ("preview.mp4", "subtitle.ass", "subtitle.srt", "cover.png", "visual_plan.json", "style_recipe.json", "stage_b_summary.json", "edit_plan.json", "publish.md", "source_map.json"):
        src = args.stage_b_dir / name
        if src.exists():
            dst = args.clip_dir / name
            dst.write_bytes(src.read_bytes())
    print(json.dumps({"clip_dir": str(args.clip_dir), "preview": str(args.clip_dir / "preview.mp4"), "duration": plan["duration"], "segments": len(segments)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
