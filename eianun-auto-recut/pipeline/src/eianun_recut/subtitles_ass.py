"""Douyin-style ASS subtitle generation for Stage B."""

from __future__ import annotations

import re
from pathlib import Path

from common import Cue, parse_srt


DEFAULT_FONTS = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
]

HIGHLIGHT_PATTERNS = [
    r"16\s*亿|16亿",
    r"1%",
    r"100%",
    r"零成本",
    r"免费",
    r"GitHub",
    r"Token|token",
    r"API",
    r"负载均衡",
    r"自动切换",
    r"专属",
    r"服务器",
    r"部署",
    r"Gemini|GEMINI",
    r"健康",
]


def resolve_font() -> str:
    for p in DEFAULT_FONTS:
        if Path(p).exists():
            return p
    return "PingFang SC"


def resolve_fonts_dir() -> str:
    font = resolve_font()
    parent = str(Path(font).parent)
    if Path(parent).exists():
        return parent
    return "/System/Library/Fonts"


def font_family_name(font_path: str) -> str:
    if "Hiragino" in font_path:
        return "Hiragino Sans GB"
    if "Arial Unicode" in font_path:
        return "Arial Unicode MS"
    if "Songti" in font_path:
        return "Songti SC"
    if "Noto" in font_path:
        return "Noto Sans CJK SC"
    if "Droid" in font_path:
        return "Droid Sans Fallback"
    if "STHeiti" in font_path:
        return "STHeiti"
    return "PingFang SC"


def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs == 100:
        s += 1
        cs = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\n", "\\N")
    )


def _highlight(text: str) -> str:
    out = text
    for pat in HIGHLIGHT_PATTERNS:

        def repl(m: re.Match) -> str:
            return r"{\c&H0000FFFF&\b1}" + m.group(0) + r"{\c&H00FFFFFF&\b0}"

        out = re.sub(pat, repl, out, flags=re.I)
    return out


def _wrap_chinese(text: str, max_chars: int = 12) -> str:
    text = re.sub(r"\s+", "", text)
    if len(text) <= max_chars:
        return text
    mid = len(text) // 2
    for off in range(0, max_chars // 2 + 1):
        for idx in (mid + off, mid - off):
            if 0 < idx < len(text) and text[idx - 1] in "，。！？、；：,.!?":
                return text[:idx] + "\\N" + text[idx:]
    lines = [text[i : i + max_chars] for i in range(0, len(text), max_chars)]
    return "\\N".join(lines[:3])


def build_ass(
    cues: list[Cue],
    *,
    play_res_x: int = 720,
    play_res_y: int = 1280,
    font_path: str | None = None,
    font_size: int = 48,
    margin_v: int = 160,
    max_chars: int = 12,
    highlight: bool = True,
) -> str:
    font = font_path or resolve_font()
    font_name = font_family_name(font)

    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {play_res_x}
PlayResY: {play_res_y}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Douyin,{font_name},{font_size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,40,40,{margin_v},1
Style: SafeTop,{font_name},{font_size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,8,40,40,120,1
Style: AvoidUI,{font_name},{font_size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,40,40,{max(margin_v, 240)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for cue in cues:
        if cue.end - cue.start < 0.05:
            continue
        body = _wrap_chinese(cue.text, max_chars=max_chars)
        body = _escape_ass(body)
        if highlight:
            body = _highlight(body)
        text = r"{\fad(80,60)\fscx105\fscy105\t(0,120,\fscx100\fscy100)}" + body
        style = "Douyin"
        if re.search(r"按钮|点击|面板|申请|创建|粘贴|配置|部署|绿色|健康", cue.text):
            style = "AvoidUI"
        events.append(
            f"Dialogue: 0,{_ass_time(cue.start)},{_ass_time(cue.end)},{style},,0,0,0,,{text}"
        )
    return header + "\n".join(events) + "\n"


def srt_to_ass(srt_path: Path, ass_path: Path, **kwargs) -> Path:
    cues = parse_srt(srt_path)
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(build_ass(cues, **kwargs), encoding="utf-8")
    return ass_path


def write_ass_from_cues(cues: list[Cue], ass_path: Path, **kwargs) -> Path:
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(build_ass(cues, **kwargs), encoding="utf-8")
    return ass_path
