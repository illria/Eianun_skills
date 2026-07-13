"""Jianying (CapCut CN) draft handoff — version-agnostic package (Stage C).

Does NOT depend on a specific Jianying build. Outputs:
  draft_handoff/
    README.md
    timeline.json          # canonical timeline for any importer
    draft_content.proxy.json  # pyJianYingDraft-like lightweight proxy
    media_links.json       # relative paths to preview / srt / cover
    import_checklist.md
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_timeline(edit_plan: dict[str, Any], source_map: dict[str, Any] | None = None) -> dict[str, Any]:
    segments = edit_plan.get("segments") or []
    tracks = {
        "video": [],
        "subtitle": [],
        "audio": [],
    }
    for i, seg in enumerate(segments):
        tracks["video"].append(
            {
                "index": i,
                "role": seg.get("role"),
                "title": seg.get("title"),
                "timeline_start": seg.get("timeline_start"),
                "timeline_end": seg.get("timeline_end"),
                "source_start": seg.get("source_start"),
                "source_end": seg.get("source_end"),
            }
        )
    return {
        "clip_id": edit_plan.get("clip_id"),
        "title": edit_plan.get("title"),
        "duration": edit_plan.get("duration"),
        "canvas": {"width": 1080, "height": 1920, "fps": 30},
        "tracks": tracks,
        "source_map": (source_map or {}).get("map") if source_map else None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def build_proxy_draft(edit_plan: dict[str, Any], media: dict[str, str]) -> dict[str, Any]:
    """Lightweight draft proxy inspired by pyJianYingDraft track layout."""
    segs = edit_plan.get("segments") or []
    materials = {
        "videos": [
            {
                "id": "vid_main",
                "path": media.get("preview", "preview.mp4"),
                "duration": edit_plan.get("duration"),
            }
        ],
        "texts": [
            {
                "id": "title_cover",
                "content": edit_plan.get("title") or "",
                "path": media.get("cover", "cover.png"),
            }
        ],
        "subtitles": [
            {
                "id": "sub_main",
                "path": media.get("subtitle_srt", "subtitle.srt"),
                "ass": media.get("subtitle_ass", "subtitle.ass"),
            }
        ],
    }
    video_segments = []
    for i, seg in enumerate(segs):
        video_segments.append(
            {
                "material_id": "vid_main",
                "target_timerange": {
                    "start": seg.get("timeline_start"),
                    "end": seg.get("timeline_end"),
                },
                "source_timerange": {
                    "start": seg.get("source_start"),
                    "end": seg.get("source_end"),
                },
                "meta": {"role": seg.get("role"), "title": seg.get("title"), "index": i},
            }
        )
    return {
        "format": "eianun.draft_proxy.v1",
        "compatible_with": ["pyJianYingDraft", "manual_jianying_import"],
        "canvas_config": {"width": 1080, "height": 1920, "fps": 30},
        "materials": materials,
        "tracks": [
            {"type": "video", "name": "main", "segments": video_segments},
            {
                "type": "text",
                "name": "subtitle",
                "segments": [
                    {
                        "material_id": "sub_main",
                        "target_timerange": {
                            "start": 0,
                            "end": edit_plan.get("duration"),
                        },
                    }
                ],
            },
        ],
        "extra": {
            "hook_type": edit_plan.get("hook_type"),
            "style": edit_plan.get("style_id"),
            "note": "打开剪映后按 import_checklist.md 手工对齐；预览成片以 preview.mp4 为准。",
        },
    }


def write_draft_handoff(
    clip_dir: Path,
    *,
    edit_plan: dict[str, Any] | None = None,
    copy_media: bool = False,
) -> Path:
    """Create draft_handoff/ under clip_dir (or use existing stage-B outputs)."""
    clip_dir = clip_dir.resolve()
    out = clip_dir / "draft_handoff"
    out.mkdir(parents=True, exist_ok=True)

    if edit_plan is None:
        plan_path = clip_dir / "edit_plan.json"
        if not plan_path.exists():
            raise FileNotFoundError(plan_path)
        edit_plan = json.loads(plan_path.read_text(encoding="utf-8"))

    source_map = None
    sm_path = clip_dir / "source_map.json"
    if sm_path.exists():
        source_map = json.loads(sm_path.read_text(encoding="utf-8"))

    media = {
        "preview": "preview.mp4" if (clip_dir / "preview.mp4").exists() else "",
        "subtitle_srt": "subtitle.srt" if (clip_dir / "subtitle.srt").exists() else "",
        "subtitle_ass": "subtitle.ass" if (clip_dir / "subtitle.ass").exists() else "",
        "cover": "cover.png" if (clip_dir / "cover.png").exists() else "",
        "publish": "publish.md" if (clip_dir / "publish.md").exists() else "",
    }

    timeline = build_timeline(edit_plan, source_map)
    proxy = build_proxy_draft(edit_plan, media)

    _write_json(out / "timeline.json", timeline)
    _write_json(out / "draft_content.proxy.json", proxy)
    _write_json(
        out / "media_links.json",
        {
            "clip_dir": str(clip_dir),
            "relative": media,
            "absolute": {
                k: str((clip_dir / v).resolve()) if v else ""
                for k, v in media.items()
            },
        },
    )

    if copy_media:
        for key, rel in media.items():
            if not rel:
                continue
            src = clip_dir / rel
            if src.exists() and src.is_file():
                shutil.copy2(src, out / rel)

    checklist = f"""# 剪映导入检查清单 — {edit_plan.get('clip_id')}

## 素材

- 预览成片：`../preview.mp4`（最终以 FFmpeg 成片为准）
- 字幕：`../subtitle.srt`（可编辑） / `../subtitle.ass`（样式参考）
- 封面：`../cover.png`
- 时间线：`timeline.json`
- 代理草稿：`draft_content.proxy.json`

## 步骤

1. 打开剪映 → 新建 **9:16 / 1080×1920** 草稿（或复制本机 `eianun_vertical_v1` 模板）。
2. 将 `preview.mp4` 拖入主视频轨；若需逐段替换，按 `timeline.json` 的 source 时间从原片剪切。
3. 导入 `subtitle.srt`，检查关键词高亮与底部安全区（UI 重段落上移）。
4. 用 `cover.png` 设为封面。
5. 对照 `publish.md` 填写标题、话题、置顶评论。
6. 人工确认关键按钮/命令未被裁切后导出。

## 兼容说明

剪映草稿格式随版本变化，**本交接包不保证一键打开**。
`draft_content.proxy.json` 可供 pyJianYingDraft 或自研导入器映射轨道。
关闭交接：流水线加 `--no-handoff` 即可，不影响 preview.mp4 产出。
"""
    _write(out / "import_checklist.md", checklist)

    readme = f"""# draft_handoff — {edit_plan.get('title')}

- clip: `{edit_plan.get('clip_id')}`
- duration: {edit_plan.get('duration')}s
- hook: {edit_plan.get('hook_type')}
- generated: {datetime.now(timezone.utc).isoformat()}

详见 `import_checklist.md`。
"""
    _write(out / "README.md", readme)
    try:
        copy_template_and_replace(clip_dir, out_dir=out / "template_copy")
    except Exception:
        pass
    return out



def copy_template_and_replace(
    clip_dir: Path,
    *,
    template_dir: Path | None = None,
    out_dir: Path | None = None,
) -> Path | None:
    """If user provides a Jianying template folder, copy it and write replace map.

    This does NOT reverse-engineer proprietary draft binaries. It prepares a
    side-by-side package the user (or a future importer) can apply:
      template_copy/
        REPLACE_MAP.json
        media/  (preview, srt, cover)
        README.md
    """
    root = Path(__file__).resolve().parents[2]
    template_dir = template_dir or (root / "templates" / "jianying_vertical" / "user_template")
    if not template_dir.exists():
        return None
    out_dir = out_dir or (clip_dir / "draft_handoff" / "template_copy")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(template_dir, out_dir)
    media_dir = out_dir / "media"
    media_dir.mkdir(exist_ok=True)
    copied = {}
    for name in ("preview.mp4", "subtitle.srt", "subtitle.ass", "cover.png", "publish.md"):
        src = clip_dir / name
        if src.exists():
            shutil.copy2(src, media_dir / name)
            copied[name] = f"media/{name}"
    plan = {}
    plan_path = clip_dir / "edit_plan.json"
    if plan_path.exists():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    replace_map = {
        "template_id": "eianun_vertical_v1",
        "clip_id": plan.get("clip_id"),
        "title": plan.get("title"),
        "replace": {
            "main_video": copied.get("preview.mp4"),
            "subtitle": copied.get("subtitle.srt"),
            "cover": copied.get("cover.png"),
            "title_text": plan.get("title"),
        },
        "note": "将 media/ 中文件替换模板内对应素材；文本轨用 title_text。",
    }
    _write_json(out_dir / "REPLACE_MAP.json", replace_map)
    _write(
        out_dir / "APPLY.md",
        "# 模板替换说明\n\n"
        "1. 用剪映打开本模板副本（若模板是你本机草稿目录的拷贝）。\n"
        "2. 按 REPLACE_MAP.json 把主视频/字幕/封面替换为 media/ 下文件。\n"
        "3. 标题文本替换为 title_text。\n"
        "4. 检查后导出。\n",
    )
    return out_dir
