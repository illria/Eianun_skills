"""Generic sliding-window candidate discovery for any episode.

Used when no seed blueprint is registered for the video.
Produces reordered hooks: result-ish → problem → steps → CTA when possible.
"""

from __future__ import annotations

import re
from typing import Any

from common import Cue, cue_text_join, cues_in_range
from highlights import (
    FILLER_PATTERNS,
    HOOK_PATTERNS,
    RESULT_PATTERNS,
    STEP_PATTERNS,
    PROBLEM_PATTERNS,
    Candidate,
    Segment,
    _score_window,
    _snap_to_cues,
)


def _find_best_windows(
    cues: list[Cue],
    video_duration: float,
    *,
    lengths: tuple[float, ...] = (20.0, 28.0, 36.0),
    step: float = 6.0,
    top_n: int = 12,
) -> list[tuple[float, float, float, list[str]]]:
    scored: list[tuple[float, float, float, list[str]]] = []
    for length in lengths:
        t = 0.0
        while t + length <= max(video_duration, length + 1):
            end = t + length
            sc, rs, _ = _score_window(cues, t, end)
            if sc > 8:
                scored.append((sc, t, end, rs))
            t += step
    scored.sort(key=lambda x: x[0], reverse=True)
    # NMS-ish: suppress heavy overlaps
    picked: list[tuple[float, float, float, list[str]]] = []
    for item in scored:
        sc, s, e, rs = item
        if any(not (e <= ps + 2 or s >= pe - 2) and min(e, pe) - max(s, ps) > 0.5 * (e - s) for _, ps, pe, _ in picked):
            continue
        picked.append(item)
        if len(picked) >= top_n:
            break
    return picked


def _classify_role(text: str) -> str:
    if _count(text, RESULT_PATTERNS) or re.search(r"\d+%|亿|成功|完成|健康|绿色", text):
        return "结果"
    if _count(text, STEP_PATTERNS):
        return "步骤"
    if _count(text, PROBLEM_PATTERNS) or re.search(r"麻烦|成本|门槛|本地|等待", text):
        return "问题"
    if re.search(r"关注|完整|评论|订阅|下一", text):
        return "CTA"
    if any(re.search(p, text, flags=re.I) for p, _, _ in HOOK_PATTERNS):
        return "钩子"
    return "方法"


def _count(text: str, patterns: list[str]) -> int:
    return sum(1 for p in patterns if re.search(p, text, flags=re.I))


def _title_from_text(text: str, fallback: str) -> str:
    text = re.sub(r"\s+", "", text)
    if not text:
        return fallback
    # prefer first ~12 chars with number if any
    m = re.search(r".{0,4}\d+[^，。]{0,10}", text)
    if m:
        return m.group(0)[:16]
    return text[:14]


def build_reordered_candidate(
    cues: list[Cue],
    windows: list[tuple[float, float, float, list[str]]],
    *,
    cand_id: str,
    video_duration: float,
) -> Candidate | None:
    if not windows:
        return None
    # take top windows and assign roles
    pieces: list[tuple[str, float, float, str, list[str]]] = []
    for sc, s, e, rs in windows[:6]:
        s, e = _snap_to_cues(cues, s, e)
        text = cue_text_join(cues, s, e)
        role = _classify_role(text)
        title = _title_from_text(text, role)
        pieces.append((role, s, e, title, rs))

    # reorder: 结果/钩子 first, then 问题, 步骤/方法, 验证-ish, CTA
    order_rank = {"结果": 0, "钩子": 1, "问题": 2, "步骤": 3, "方法": 4, "验证": 5, "CTA": 6}
    # ensure diversity of roles
    selected: list[tuple[str, float, float, str, list[str]]] = []
    used_roles: set[str] = set()
    for role, s, e, title, rs in sorted(pieces, key=lambda x: order_rank.get(x[0], 9)):
        if role in used_roles and role not in {"步骤", "方法"}:
            continue
        # skip near-duplicates in time
        if any(abs(s - ss) < 4 and abs(e - ee) < 4 for _, ss, ee, _, _ in selected):
            continue
        selected.append((role, s, e, title, rs))
        used_roles.add(role)
        if len(selected) >= 5:
            break
    if len(selected) < 2:
        # fallback: single best continuous
        sc, s, e, rs = windows[0]
        s, e = _snap_to_cues(cues, s, min(s + 60, e + 20, video_duration))
        selected = [("连续", s, e, "高分连续段", rs)]

    # trim total duration to 30-90
    segs = [
        Segment(round(s, 3), round(e, 3), role, title, "; ".join(rs[:2]) if rs else "")
        for role, s, e, title, rs in selected
    ]
    total = sum(s.duration for s in segs)
    if total > 90:
        overflow = total - 88
        for seg in reversed(segs):
            if overflow <= 0:
                break
            shrink = min(overflow, max(0.0, seg.duration - 5.0))
            seg.source_end = round(seg.source_end - shrink, 3)
            overflow -= shrink
        segs = [s for s in segs if s.duration >= 3.0]
        total = sum(s.duration for s in segs)
    if total < 28 and segs:
        last = segs[-1]
        last.source_end = round(min(video_duration, last.source_end + (30 - total)), 3)

    scores = []
    reasons: list[str] = []
    for seg in segs:
        sc, rs, _ = _score_window(cues, seg.source_start, seg.source_end)
        scores.append(sc)
        reasons.extend(rs[:1])
    base = sum(scores) / max(1, len(scores))
    roles = {s.role for s in segs}
    bonus = 8 if "结果" in roles else 0
    bonus += 6 if len(segs) >= 3 else 0
    score = round(base + bonus, 2)

    hook_type = "结果前置" if segs and segs[0].role == "结果" else (
        "操作闭环" if "步骤" in roles else "场景实测"
    )
    title = segs[0].title if segs else cand_id
    # enrich title
    full_text = " ".join(cue_text_join(cues, s.source_start, s.source_end) for s in segs[:2])
    if re.search(r"16\s*亿|16亿", full_text):
        title = "16亿免费额度先看结果"
    elif re.search(r"Gemini|API Key|密钥", full_text, flags=re.I):
        title = "一分钟申请 API 进面板"
    elif re.search(r"延迟|100%|高强度", full_text):
        title = "高强度使用稳定性实测"

    risks = []
    total = sum(s.duration for s in segs)
    if total < 30:
        risks.append("时长略短，可扩一步操作")
    if total > 90:
        risks.append("时长偏长，建议再砍填充")

    uniq = []
    for r in reasons:
        if r not in uniq:
            uniq.append(r)

    return Candidate(
        id=cand_id,
        title=title[:40],
        hook_type=hook_type,
        score=score,
        duration=round(sum(s.duration for s in segs), 3),
        segments=segs,
        reasons=uniq[:8] or ["通用滑动窗口候选"],
        risks=risks,
        transcript_preview=" / ".join(
            cue_text_join(cues, s.source_start, s.source_end)[:28] for s in segs[:3]
        ),
        structure=[s.role for s in segs],
    )


def discover_generic_candidates(
    cues: list[Cue],
    video_duration: float,
    top_k: int = 6,
) -> list[Candidate]:
    windows = _find_best_windows(cues, video_duration, top_n=16)
    candidates: list[Candidate] = []

    # Build multiple candidates from different window clusters
    clusters: list[list[tuple[float, float, float, list[str]]]] = []
    for item in windows:
        placed = False
        for cl in clusters:
            # same cluster if midpoints close
            mid = (item[1] + item[2]) / 2
            cm = sum((x[1] + x[2]) / 2 for x in cl) / len(cl)
            if abs(mid - cm) < 90:
                cl.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    for i, cl in enumerate(clusters[: max(3, top_k)]):
        cand = build_reordered_candidate(
            cues, cl, cand_id=f"clip_{i+1:02d}", video_duration=video_duration
        )
        if cand:
            candidates.append(cand)

    # continuous baseline
    if windows:
        sc, s, e, rs = max(windows, key=lambda x: x[0])
        # expand to ~60s
        mid = (s + e) / 2
        s2 = max(0.0, mid - 30)
        e2 = min(video_duration, mid + 30)
        s2, e2 = _snap_to_cues(cues, s2, e2)
        candidates.append(
            Candidate(
                id="clip_continuous_baseline",
                title="连续高分窗口（基线，未重排）",
                hook_type="连续截取",
                score=round(sc, 2),
                duration=round(e2 - s2, 3),
                segments=[Segment(s2, e2, "连续", "高分连续段", "未做钩子重排")],
                reasons=rs[:6] or ["连续窗口基线"],
                risks=["未结果前置，开头可能偏慢"],
                transcript_preview=cue_text_join(cues, s2, e2)[:80],
                structure=["连续"],
            )
        )

    candidates.sort(key=lambda c: c.score, reverse=True)
    seen = set()
    unique = []
    for c in candidates:
        if c.id in seen:
            continue
        seen.add(c.id)
        unique.append(c)
    # renumber non-baseline for stability
    out = []
    n = 1
    for c in unique:
        if c.id != "clip_continuous_baseline":
            c.id = f"clip_{n:02d}"
            n += 1
        out.append(c)
    return out[:top_k]
