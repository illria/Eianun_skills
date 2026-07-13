"""Style recipe I/O — imitate structure/pacing, never copy content (Stage C)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from yamlutil import load_yaml

ROOT = Path(__file__).resolve().parents[2]
RECIPES_DIR = ROOT / "config" / "style_recipes"


def list_recipes() -> list[str]:
    if not RECIPES_DIR.exists():
        return []
    return sorted(p.stem for p in RECIPES_DIR.glob("*.yaml")) + sorted(
        p.stem for p in RECIPES_DIR.glob("*.json")
    )


def load_recipe(recipe_id: str = "douyin_tech_default") -> dict[str, Any]:
    yml = RECIPES_DIR / f"{recipe_id}.yaml"
    js = RECIPES_DIR / f"{recipe_id}.json"
    if yml.exists():
        data = load_yaml(yml)
        return data if isinstance(data, dict) else {"id": recipe_id, "raw": data}
    if js.exists():
        return json.loads(js.read_text(encoding="utf-8"))
    return {
        "id": recipe_id,
        "name": "fallback",
        "hook": {"type": "result_or_number_first", "first_3s_subtitle_chars": 10},
        "pacing": {"avg_shot_sec": 4.5},
        "subtitle": {"chars_per_screen": [8, 16]},
        "cta": {"form": "完整版引导", "last_sec": 5},
    }


def write_recipe(recipe: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def recipe_to_ass_params(recipe: dict[str, Any]) -> dict[str, Any]:
    sub = recipe.get("subtitle") or {}
    chars = sub.get("chars_per_screen") or [8, 16]
    if isinstance(chars, list) and len(chars) >= 2:
        max_chars = int((chars[0] + chars[1]) / 2)
    else:
        max_chars = 12
    return {
        "max_chars": max_chars,
        "font_size": 46,
        "margin_v": 180 if sub.get("position") == "bottom" else 160,
    }


def summarize_recipe(recipe: dict[str, Any]) -> str:
    hook = (recipe.get("hook") or {}).get("type", "?")
    avg = (recipe.get("pacing") or {}).get("avg_shot_sec", "?")
    cta = (recipe.get("cta") or {}).get("form", "?")
    return f"hook={hook}; avg_shot={avg}s; cta={cta}"
