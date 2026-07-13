"""Style pack loader — 2–3 fixed short-video styles (Stage B goal 4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from yamlutil import load_yaml

ROOT = Path(__file__).resolve().parents[2]
STYLES_DIR = ROOT / "config" / "subtitle_styles"


@dataclass
class StylePack:
    id: str
    name: str
    description: str = ""
    structure: list[str] = field(default_factory=list)
    hook_type: str = ""
    visual_bias: str = "screen_zoom"
    cover_badge: str = "干货拆条"
    ass: dict[str, Any] = field(default_factory=dict)
    timing: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StylePack":
        return cls(
            id=str(data.get("id") or "result_first"),
            name=str(data.get("name") or data.get("id") or "default"),
            description=str(data.get("description") or ""),
            structure=list(data.get("structure") or []),
            hook_type=str(data.get("hook_type") or ""),
            visual_bias=str(data.get("visual_bias") or "screen_zoom"),
            cover_badge=str(data.get("cover_badge") or "干货拆条"),
            ass=dict(data.get("ass") or {}),
            timing=dict(data.get("timing") or {}),
            raw=data,
        )


def list_styles() -> list[str]:
    if not STYLES_DIR.exists():
        return ["result_first"]
    return sorted(p.stem for p in STYLES_DIR.glob("*.yaml"))


def load_style(style_id: str | None = None) -> StylePack:
    style_id = style_id or "result_first"
    path = STYLES_DIR / f"{style_id}.yaml"
    if not path.exists():
        # fallback: first available
        available = list_styles()
        if available:
            path = STYLES_DIR / f"{available[0]}.yaml"
        else:
            return StylePack(id="result_first", name="结果前置", cover_badge="先看结果")
    data = load_yaml(path) or {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("id", path.stem)
    return StylePack.from_dict(data)


def pick_style_for_hook(hook_type: str) -> StylePack:
    """Map candidate hook_type → fixed style pack."""
    mapping = {
        "结果前置": "result_first",
        "操作闭环": "howto_steps",
        "操作钩子": "howto_steps",
        "场景→结果": "proof_demo",
        "场景->结果": "proof_demo",
        "场景实测": "proof_demo",
        "实测证明": "proof_demo",
    }
    key = (hook_type or "").replace("->", "→")
    return load_style(mapping.get(key, "result_first"))
