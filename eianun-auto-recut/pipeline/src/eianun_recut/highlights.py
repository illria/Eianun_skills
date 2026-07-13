"""Candidate discovery and scoring for Chinese tech-tutorial long videos."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from common import Cue, cue_text_join, cues_in_range


HOOK_PATTERNS = [
    (r"16\s*亿|16亿|十六亿", 28, "巨额免费额度"),
    (r"16\s*个|16种|16个途径", 18, "多来源汇总"),
    (r"零成本|免费\s*API|免费额度|白嫖", 22, "零成本利益点"),
    (r"成功率|100%|百分之百|无感", 16, "稳定性结果"),
    (r"自动切换|负载均衡|聚合", 16, "工程能力"),
    (r"部署|服务器|自己的\s*API|专属", 14, "可落地部署"),
    (r"GitHub|github", 12, "可复用项目"),
    (r"实测|测试一下|高强度", 12, "实测证明"),
    (r"不需要.*本地|云端", 10, "降低门槛"),
    (r"注意|坑|禁止|别|千万", 10, "避坑冲突"),
]

FILLER_PATTERNS = [
    r"大家好",
    r"欢迎来到",
    r"我是小易",
    r"好接下来",
    r"耐心等待",
    r"回车",
    r"复制一下",
    r"点进来可以看到",
    r"这一步会比较久",
]

RESULT_PATTERNS = [
    r"16\s*亿|16亿",
    r"100%|成功率",
    r"健康|绿色",
    r"成功|完成|稳定",
    r"无感|很快",
    r"才使用的?1%",
]

PROBLEM_PATTERNS = [
    r"本地.*部署|小主机|成本|门槛|备份|备用",
    r"需要|麻烦|等待",
]

STEP_PATTERNS = [
    r"申请|创建|粘贴|添加|检查|部署|安装|拉取|克隆|配置|启动",
]


@dataclass
class Segment:
    source_start: float
    source_end: float
    role: str
    title: str
    reason: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.source_end - self.source_start)


@dataclass
class Candidate:
    id: str
    title: str
    hook_type: str
    score: float
    duration: float
    segments: list[Segment]
    reasons: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    transcript_preview: str = ""
    structure: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _count_hits(text: str, patterns: list[str]) -> int:
    return sum(1 for p in patterns if re.search(p, text, flags=re.I))


def _score_window(cues: list[Cue], start: float, end: float) -> tuple[float, list[str], dict[str, float]]:
    text = cue_text_join(cues, start, end)
    if not text:
        return 0.0, [], {}
    duration = end - start
    reasons: list[str] = []
    dims: dict[str, float] = {}

    hook_score = 0.0
    for pattern, weight, label in HOOK_PATTERNS:
        if re.search(pattern, text, flags=re.I):
            hook_score += weight
            reasons.append(f"命中钩子信号：{label}")
    dims["hook"] = min(40.0, hook_score)

    concrete = len(re.findall(r"API|Token|token|GitHub|服务器|模型|密钥|部署|额度|聚合", text, flags=re.I))
    dims["independence"] = min(18.0, concrete * 2.2)
    if concrete >= 4:
        reasons.append("信息具体，脱离长片也能看懂")

    result_hits = _count_hits(text, RESULT_PATTERNS)
    problem_hits = _count_hits(text, PROBLEM_PATTERNS)
    step_hits = _count_hits(text, STEP_PATTERNS)
    arc = 0.0
    if result_hits:
        arc += 10
    if problem_hits:
        arc += 6
    if step_hits:
        arc += 8
    if result_hits and (problem_hits or step_hits):
        arc += 6
        reasons.append("具备结果/问题/步骤结构")
    dims["arc"] = min(24.0, arc)

    number_hits = len(re.findall(r"\d+(?:\.\d+)?%?|亿|万", text))
    dims["specificity"] = min(14.0, number_hits * 2.5)
    if number_hits >= 2:
        reasons.append("含具体数字/对比")

    chars = len(re.sub(r"\s+", "", text))
    cps = chars / max(duration, 0.1)
    if 3.5 <= cps <= 11:
        dens = 12
        reasons.append(f"语速密度合适（约 {cps:.1f} 字/秒）")
    elif 2.5 <= cps < 3.5 or 11 < cps <= 13:
        dens = 7
    else:
        dens = 2
    dims["density"] = dens

    filler = _count_hits(text, FILLER_PATTERNS)
    dims["filler_penalty"] = -min(18.0, filler * 3.5)
    if filler:
        reasons.append(f"含寒暄/等待类填充 {filler} 处")

    if 30 <= duration <= 90:
        dims["duration"] = 10
    elif 20 <= duration < 30 or 90 < duration <= 110:
        dims["duration"] = 5
    else:
        dims["duration"] = -8

    return sum(dims.values()), reasons, dims


def _snap_to_cues(cues: list[Cue], start: float, end: float) -> tuple[float, float]:
    if not cues:
        return start, end
    in_range = cues_in_range(cues, start - 1.5, end + 1.5)
    if not in_range:
        return start, end
    start_candidates = sorted(in_range, key=lambda c: abs(c.start - start))
    end_candidates = sorted(in_range, key=lambda c: abs(c.end - end))
    s = start_candidates[0].start if abs(start_candidates[0].start - start) <= 1.5 else start
    e = end_candidates[0].end if abs(end_candidates[0].end - end) <= 1.5 else end
    if e <= s + 1.0:
        return start, end
    return s, e


def _pick_span(
    cues: list[Cue],
    prefer_start: float,
    prefer_end: float,
    video_duration: float,
    keywords: list[str] | None = None,
) -> tuple[float, float, list[str]]:
    """Prefer explicit source ranges from transcript audit; light keyword check only."""
    start = max(0.0, min(prefer_start, video_duration - 1.0))
    end = max(start + 3.0, min(prefer_end, video_duration))
    start, end = _snap_to_cues(cues, start, end)

    reasons: list[str] = []
    text = cue_text_join(cues, start, end)
    if keywords:
        hit_kw = [k for k in keywords if k.lower() in text.lower()]
        if hit_kw:
            reasons.append("关键词对齐：" + "、".join(hit_kw[:4]))
        else:
            reasons.append("结构位保留（关键词弱匹配）")

    sc, score_reasons, _ = _score_window(cues, start, end)
    reasons.extend(score_reasons[:3])
    if sc < 5:
        reasons.append("窗口信号偏弱，已保留结构位")
    return start, end, reasons



def build_seed_blueprints(video_duration: float) -> list[dict[str, Any]]:
    """Episode-17 structure seeds with explicit source ranges (seconds)."""
    _ = video_duration
    return [
        {
            "id": "clip_01",
            "title": "16亿免费额度先看结果",
            "hook_type": "结果前置",
            "structure": ["结果", "验证", "钩子", "方法", "CTA"],
            "segments": [
                {
                    "role": "结果",
                    "title": "先看16亿额度",
                    "start": 55.453,
                    "end": 62.957,
                    "keywords": ["16亿", "1%"],
                },
                {
                    "role": "验证",
                    "title": "稳定性实测",
                    "start": 80.557,
                    "end": 93.517,
                    "keywords": ["100%", "无感", "延迟"],
                },
                {
                    "role": "钩子",
                    "title": "16种免费来源",
                    "start": 8.873,
                    "end": 14.973,
                    "keywords": ["16", "零成本", "token"],
                },
                {
                    "role": "方法",
                    "title": "GitHub聚合切换",
                    "start": 21.133,
                    "end": 32.253,
                    "keywords": ["GitHub", "自动切换", "负载均衡"],
                },
                {
                    "role": "CTA",
                    "title": "部署自己的API",
                    "start": 32.253,
                    "end": 42.713,
                    "keywords": ["申请", "服务器", "专属"],
                },
            ],
        },
        {
            "id": "clip_02",
            "title": "Google Gemini 一分钟申请进面板",
            "hook_type": "操作闭环",
            "structure": ["钩子", "步骤", "结果", "CTA"],
            "segments": [
                {
                    "role": "钩子",
                    "title": "创建 API Key",
                    "start": 402.26,
                    "end": 417.24,
                    "keywords": ["API Key", "创建", "密钥"],
                },
                {
                    "role": "步骤",
                    "title": "粘贴到聚合面板",
                    "start": 421.10,
                    "end": 435.42,
                    "keywords": ["面板", "google", "添加"],
                },
                {
                    "role": "结果",
                    "title": "健康状态变绿",
                    "start": 438.82,
                    "end": 445.89,
                    "keywords": ["健康", "绿色", "GEMINI"],
                },
                {
                    "role": "CTA",
                    "title": "继续申请第二个",
                    "start": 445.89,
                    "end": 452.46,
                    "keywords": ["第二个", "稳定"],
                },
            ],
        },
        {
            "id": "clip_03",
            "title": "从零拉起 free-llm-api 服务",
            "hook_type": "部署路径",
            "structure": ["承诺", "步骤", "结果", "用途"],
            "segments": [
                {
                    "role": "承诺",
                    "title": "搭建 free-llm-api",
                    "start": 32.253,
                    "end": 42.713,
                    "keywords": ["free-llm-api", "服务器", "专属"],
                },
                {
                    "role": "步骤",
                    "title": "克隆与安装",
                    "start": 204.80,
                    "end": 232.49,
                    "keywords": ["克隆", "安装", "包"],
                },
                {
                    "role": "结果",
                    "title": "构建成功",
                    "start": 252.55,
                    "end": 258.68,
                    "keywords": ["构建成功", "黄色"],
                },
                {
                    "role": "用途",
                    "title": "启动服务面板",
                    "start": 258.68,
                    "end": 270.0,
                    "keywords": ["启动", "服务", "面板"],
                },

            ],
        },
        {
            "id": "clip_04",
            "title": "智谱/Ollama 备用源怎么补",
            "hook_type": "避坑补充",
            "structure": ["冲突", "建议", "操作"],
            "segments": [
                {
                    "role": "冲突",
                    "title": "国外站禁止反代",
                    "start": 833.13,
                    "end": 842.30,
                    "keywords": ["禁止", "国外"],
                },
                {
                    "role": "建议",
                    "title": "用国内站注册",
                    "start": 842.30,
                    "end": 849.62,
                    "keywords": ["国内", "智谱"],
                },
                {
                    "role": "操作",
                    "title": "Ollama 免费模型",
                    "start": 849.62,
                    "end": 860.35,
                    "keywords": ["Ollama", "免费", "密钥"],
                },
            ],
        },
        {
            "id": "clip_05",
            "title": "高强度使用仍几乎零延迟",
            "hook_type": "实测证明",
            "structure": ["场景", "结果", "对比", "验证"],
            "segments": [
                {
                    "role": "场景",
                    "title": "高强度使用状态",
                    "start": 49.13,
                    "end": 55.45,
                    "keywords": ["高强度", "使用"],
                },
                {
                    "role": "结果",
                    "title": "16亿只用1%",
                    "start": 55.45,
                    "end": 62.96,
                    "keywords": ["16亿", "1%"],
                },
                {
                    "role": "对比",
                    "title": "不必本地跑模型",
                    "start": 74.80,
                    "end": 80.56,
                    "keywords": ["本地", "云端"],
                },
                {
                    "role": "验证",
                    "title": "请求秒回",
                    "start": 80.56,
                    "end": 93.52,
                    "keywords": ["100%", "无感", "延迟"],
                },
            ],
        },
    ]


def assemble_candidate(cues: list[Cue], blueprint: dict[str, Any], video_duration: float) -> Candidate | None:
    segments: list[Segment] = []
    all_reasons: list[str] = []

    for spec in blueprint["segments"]:
        start, end, reasons = _pick_span(
            cues,
            prefer_start=float(spec["start"]),
            prefer_end=float(spec["end"]),
            video_duration=video_duration,
            keywords=list(spec.get("keywords") or []),
        )
        if end - start < 3.5:
            continue
        segments.append(
            Segment(
                source_start=round(start, 3),
                source_end=round(end, 3),
                role=spec["role"],
                title=spec["title"],
                reason="; ".join(reasons[:3]) if reasons else "结构位填充",
            )
        )
        all_reasons.extend(reasons[:2])

    if len(segments) < 3:
        return None

    total = sum(s.duration for s in segments)
    if total > 90:
        overflow = total - 88
        for seg in reversed(segments):
            if overflow <= 0:
                break
            shrink = min(overflow, max(0.0, seg.duration - 5.0))
            seg.source_end = round(seg.source_end - shrink, 3)
            overflow -= shrink
        segments = [s for s in segments if s.duration >= 3.5]
        total = sum(s.duration for s in segments)

    if total < 28 and segments:
        last = segments[-1]
        last.source_end = round(min(video_duration, last.source_end + (30 - total)), 3)

    window_scores = []
    for seg in segments:
        sc, rs, _ = _score_window(cues, seg.source_start, seg.source_end)
        window_scores.append(sc)
        all_reasons.extend(rs[:1])
    base = sum(window_scores) / max(1, len(window_scores))
    roles = {s.role for s in segments}
    structure_bonus = 12 if ("结果" in roles or "钩子" in roles) else 0
    reorder_bonus = 10 if len(segments) >= 4 else 6
    score = round(base + structure_bonus + reorder_bonus, 2)

    preview = " / ".join(
        cue_text_join(cues, s.source_start, s.source_end)[:28] for s in segments[:3]
    )
    risks = []
    total = sum(s.duration for s in segments)
    if total < 30:
        risks.append("时长略短于30秒，可再扩一步操作")
    if total > 90:
        risks.append("时长超过90秒，建议再砍寒暄")
    if any(s.role in {"步骤", "操作"} and s.duration > 25 for s in segments):
        risks.append("操作段偏长，竖屏时注意放大关键点击区")

    uniq_reasons: list[str] = []
    for r in all_reasons:
        if r not in uniq_reasons:
            uniq_reasons.append(r)

    return Candidate(
        id=blueprint["id"],
        title=blueprint["title"],
        hook_type=blueprint["hook_type"],
        score=score,
        duration=round(sum(s.duration for s in segments), 3),
        segments=segments,
        reasons=uniq_reasons[:8],
        risks=risks,
        transcript_preview=preview,
        structure=list(blueprint["structure"]),
    )


def discover_candidates(
    cues: list[Cue],
    video_duration: float,
    top_k: int = 5,
    *,
    use_seeds: bool = True,
    mode: str = "auto",
) -> list[Candidate]:
    """Discover short-form candidates.

    mode:
      - auto: use episode-17 seeds when they fit duration, else generic windows
      - seeds: force seed blueprints
      - generic: force sliding-window discovery
    """
    candidates: list[Candidate] = []
    use_seed_path = mode == "seeds" or (
        mode == "auto" and use_seeds and video_duration >= 200
    )
    if use_seed_path:
        blueprints = build_seed_blueprints(video_duration)
        # only keep segments that fit inside this video
        for bp in blueprints:
            segs = bp.get("segments") or []
            if segs and max(float(s.get("end") or 0) for s in segs) > video_duration + 5:
                continue
            cand = assemble_candidate(cues, bp, video_duration)
            if cand:
                candidates.append(cand)
    if mode == "generic" or (mode == "auto" and len(candidates) < 2):
        try:
            from candidates_generic import discover_generic_candidates
            generic = discover_generic_candidates(cues, video_duration, top_k=top_k)
            # merge, prefer existing ids
            have = {c.id for c in candidates}
            for g in generic:
                if g.id in have or g.id == "clip_continuous_baseline":
                    # still allow baseline later
                    if g.id == "clip_continuous_baseline" and g.id not in have:
                        candidates.append(g)
                    continue
                candidates.append(g)
                have.add(g.id)
        except Exception as exc:
            # keep seed-only path
            import sys
            print(f"[highlights] generic fallback failed: {exc}", file=sys.stderr)

    # continuous baseline (always)
    best_cont = (-1e9, 0.0, 0.0, [])
    step = 8.0
    for length in (45, 60, 75):
        t = 0.0
        while t + length <= video_duration:
            sc, rs, _ = _score_window(cues, t, t + length)
            if sc > best_cont[0]:
                best_cont = (sc, t, t + length, rs)
            t += step
    if best_cont[0] > 0:
        s, e = _snap_to_cues(cues, best_cont[1], best_cont[2])
        candidates.append(
            Candidate(
                id="clip_continuous_baseline",
                title="连续高分窗口（基线，未重排）",
                hook_type="连续截取",
                score=round(best_cont[0], 2),
                duration=round(e - s, 3),
                segments=[Segment(s, e, "连续", "高分连续段", "未做钩子重排")],
                reasons=best_cont[3][:6] or ["连续窗口基线"],
                risks=["未结果前置，开头可能偏慢"],
                transcript_preview=cue_text_join(cues, s, e)[:80],
                structure=["连续"],
            )
        )

    candidates.sort(key=lambda c: c.score, reverse=True)
    seen: set[str] = set()
    unique: list[Candidate] = []
    for c in candidates:
        if c.id in seen:
            continue
        seen.add(c.id)
        unique.append(c)
    return unique[:top_k]
