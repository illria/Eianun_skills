"""FastAPI local review UI for Eianun ReCut."""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

SRC = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[3]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from styles import list_styles, load_style  # noqa: E402
from web.finalize import finalize_episode  # noqa: E402
from web.review_store import (  # noqa: E402
    delete_segment,
    get_clip,
    list_clips,
    list_episodes,
    load_json,
    reorder_segments,
    trim_segment,
    update_review,
)

OUTPUTS = ROOT / "outputs"
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Eianun ReCut Review", version="1.0.0")
if STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


class MarkBody(BaseModel):
    mark: str = Field(..., description="keep | delete | regenerate | none")
    notes: str = ""


class StyleBody(BaseModel):
    style_id: str


class ReorderBody(BaseModel):
    order: list[int]


class TrimBody(BaseModel):
    index: int
    source_start: Optional[float] = None
    source_end: Optional[float] = None


class TitleBody(BaseModel):
    title: str


class FinalizeBody(BaseModel):
    only_kept: bool = True
    burn_subtitles: bool = True
    handoff: bool = True


class RerenderBody(BaseModel):
    burn_subtitles: bool = True
    style_id: Optional[str] = None


def _ep(name: str) -> Path:
    p = OUTPUTS / name
    if not p.exists():
        raise HTTPException(404, f"episode not found: {name}")
    return p


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    index_path = STATIC / "index.html"
    if index_path.exists():
        return HTMLResponse(index_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Eianun ReCut</h1><p>static/index.html missing</p>")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "outputs": str(OUTPUTS),
        "episodes": len(list_episodes(OUTPUTS)),
        "styles": list_styles(),
    }


@app.get("/api/episodes")
def api_episodes() -> dict[str, Any]:
    return {"items": list_episodes(OUTPUTS)}


@app.get("/api/styles")
def api_styles() -> dict[str, Any]:
    items = []
    for sid in list_styles():
        st = load_style(sid)
        items.append(
            {
                "id": st.id,
                "name": st.name,
                "description": st.description,
                "cover_badge": st.cover_badge,
                "hook_type": st.hook_type,
            }
        )
    return {"items": items}


@app.get("/api/episodes/{episode}")
def api_episode(episode: str) -> dict[str, Any]:
    ep = _ep(episode)
    manifest = load_json(ep / "source_manifest.json", {}) or {}
    summary = load_json(ep / "full_run_summary.json", {}) or load_json(ep / "run_summary.json", {}) or {}
    return {
        "name": episode,
        "path": str(ep),
        "manifest": manifest,
        "summary": summary,
        "clips": list_clips(ep),
        "styles": list_styles(),
    }


@app.get("/api/episodes/{episode}/clips/{clip_id}")
def api_clip(episode: str, clip_id: str) -> dict[str, Any]:
    try:
        return get_clip(_ep(episode), clip_id)
    except KeyError:
        raise HTTPException(404, f"clip not found: {clip_id}")


@app.post("/api/episodes/{episode}/clips/{clip_id}/mark")
def api_mark(episode: str, clip_id: str, body: MarkBody) -> dict[str, Any]:
    if body.mark not in {"keep", "delete", "regenerate", "none"}:
        raise HTTPException(400, "invalid mark")
    try:
        return update_review(_ep(episode), clip_id, mark=body.mark, notes=body.notes)
    except FileNotFoundError:
        raise HTTPException(404, clip_id)


@app.post("/api/episodes/{episode}/clips/{clip_id}/style")
def api_style(episode: str, clip_id: str, body: StyleBody) -> dict[str, Any]:
    if body.style_id not in list_styles():
        raise HTTPException(400, f"unknown style: {body.style_id}")
    return update_review(_ep(episode), clip_id, style_id=body.style_id)


@app.post("/api/episodes/{episode}/clips/{clip_id}/title")
def api_title(episode: str, clip_id: str, body: TitleBody) -> dict[str, Any]:
    return update_review(_ep(episode), clip_id, title=body.title.strip())


@app.post("/api/episodes/{episode}/clips/{clip_id}/reorder")
def api_reorder(episode: str, clip_id: str, body: ReorderBody) -> dict[str, Any]:
    try:
        return reorder_segments(_ep(episode), clip_id, body.order)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{episode}/clips/{clip_id}/trim")
def api_trim(episode: str, clip_id: str, body: TrimBody) -> dict[str, Any]:
    try:
        return trim_segment(
            _ep(episode),
            clip_id,
            body.index,
            source_start=body.source_start,
            source_end=body.source_end,
        )
    except (IndexError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{episode}/clips/{clip_id}/delete-segment")
def api_del_seg(episode: str, clip_id: str, index: int = Query(...)) -> dict[str, Any]:
    try:
        return delete_segment(_ep(episode), clip_id, index)
    except (IndexError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{episode}/clips/{clip_id}/rerender")
def api_rerender(episode: str, clip_id: str, body: RerenderBody) -> dict[str, Any]:
    """Re-run Stage B for one clip after review edits."""
    ep = _ep(episode)
    clip_dir = ep / clip_id
    if not clip_dir.exists():
        raise HTTPException(404, clip_id)
    try:
        from web.finalize import resolve_source_video, refresh_clip_subtitles
        from run_stage_b import run_clip_b

        refresh_clip_subtitles(ep, clip_id)
        source = resolve_source_video(ep)
        plan = load_json(clip_dir / "edit_plan.json", {}) or {}
        style_id = body.style_id or plan.get("style_id")
        out_dir = ep / f"{clip_id}_stage_b"
        run_clip_b(
            source_video=source,
            clip_dir=clip_dir,
            out_dir=out_dir,
            burn_subtitles=body.burn_subtitles,
            handoff=True,
            style_id=style_id,
        )
        # promote
        for name in (
            "preview.mp4",
            "subtitle.ass",
            "cover.png",
            "visual_plan.json",
            "style_recipe.json",
            "stage_b_summary.json",
            "edit_plan.json",
        ):
            src = out_dir / name
            if src.exists():
                if name == "preview.mp4" and (clip_dir / "preview.mp4").exists():
                    # keep previous as bak once
                    bak = clip_dir / "preview_before_rerender.mp4"
                    if not bak.exists():
                        (clip_dir / "preview.mp4").replace(bak)
                (clip_dir / name).write_bytes(src.read_bytes())
        from jianying import write_draft_handoff

        write_draft_handoff(clip_dir)
        update_review(ep, clip_id, status="reviewed", mark="keep")
        return get_clip(ep, clip_id)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, str(e))


@app.post("/api/episodes/{episode}/finalize")
def api_finalize(episode: str, body: FinalizeBody) -> dict[str, Any]:
    try:
        return finalize_episode(
            _ep(episode),
            only_kept=body.only_kept,
            burn_subtitles=body.burn_subtitles,
            handoff=body.handoff,
        )
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, str(e))


@app.get("/media/{episode}/{clip_id}/{filename}")
def media(episode: str, clip_id: str, filename: str):
    # prevent path traversal
    if ".." in episode or ".." in clip_id or ".." in filename or "/" in filename:
        raise HTTPException(400, "bad path")
    path = OUTPUTS / episode / clip_id / filename
    if not path.exists() and filename == "preview.mp4":
        # fallback stage_b
        alt = OUTPUTS / episode / f"{clip_id}_stage_b" / "preview.mp4"
        if alt.exists():
            path = alt
    if not path.exists() and filename == "cover.png":
        alt = OUTPUTS / episode / f"{clip_id}_stage_b" / "cover.png"
        if alt.exists():
            path = alt
    if not path.exists():
        raise HTTPException(404, f"missing {filename}")
    return FileResponse(path)


def main() -> None:
    import uvicorn

    uvicorn.run(
        "web.app:app",
        host="127.0.0.1",
        port=8765,
        reload=False,
        app_dir=str(SRC),
    )


if __name__ == "__main__":
    # allow: python3 web/app.py from package dir
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765)
