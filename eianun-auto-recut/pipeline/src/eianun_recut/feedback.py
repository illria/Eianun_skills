"""Publish-feedback → scoring weight adjustment (Stage C goal 4)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from yamlutil import dump_yaml, load_yaml

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS_PATH = ROOT / "config" / "scoring" / "weights.yaml"
FEEDBACK_LOG = ROOT / "config" / "scoring" / "publish_feedback.jsonl"


def load_weights(path: Path | None = None) -> dict[str, Any]:
    path = path or WEIGHTS_PATH
    if not path.exists():
        return {
            "version": 1,
            "dimensions": {},
            "hooks": {},
            "feedback": {"alpha": 0.15, "min_weight": 6, "max_weight": 40},
        }
    data = load_yaml(path)
    return data if isinstance(data, dict) else {}


def append_feedback(
    *,
    clip_id: str,
    title: str,
    hook_labels: list[str],
    rating: int,
    notes: str = "",
    play_count: int | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """rating: 1–5 (5=发布后表现好 / 人工满意)."""
    log_path = log_path or FEEDBACK_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "clip_id": clip_id,
        "title": title,
        "hook_labels": hook_labels,
        "rating": int(rating),
        "notes": notes,
        "play_count": play_count,
    }
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def read_feedback(log_path: Path | None = None) -> list[dict[str, Any]]:
    log_path = log_path or FEEDBACK_LOG
    if not log_path.exists():
        return []
    rows = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def adjust_weights_from_feedback(
    *,
    weights_path: Path | None = None,
    log_path: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Bump hook weights that appear in high-rated clips; decay low-rated.

    rating >= 4 → +alpha * base; rating <= 2 → -alpha * base.
    """
    weights_path = weights_path or WEIGHTS_PATH
    weights = load_weights(weights_path)
    hooks: dict[str, float] = {
        str(k): float(v) for k, v in (weights.get("hooks") or {}).items()
    }
    fb_cfg = weights.get("feedback") or {}
    alpha = float(fb_cfg.get("alpha") or 0.15)
    lo = float(fb_cfg.get("min_weight") or 6)
    hi = float(fb_cfg.get("max_weight") or 40)

    rows = read_feedback(log_path)
    if not rows:
        return {"updated": False, "reason": "no feedback rows", "hooks": hooks}

    deltas: dict[str, float] = {}
    for row in rows:
        rating = int(row.get("rating") or 3)
        labels = row.get("hook_labels") or []
        if rating >= 4:
            sign = 1.0
        elif rating <= 2:
            sign = -1.0
        else:
            continue
        for lab in labels:
            lab = str(lab)
            base = hooks.get(lab, 12.0)
            deltas[lab] = deltas.get(lab, 0.0) + sign * alpha * base

    # average if multiple
    # apply once per label (already summed)
    applied = {}
    for lab, delta in deltas.items():
        old = hooks.get(lab, 12.0)
        new = max(lo, min(hi, old + delta))
        hooks[lab] = round(new, 2)
        applied[lab] = {"old": old, "delta": round(delta, 3), "new": hooks[lab]}

    weights["hooks"] = hooks
    weights["updated_from_feedback"] = True
    weights["version"] = int(weights.get("version") or 1) + 1
    weights["last_feedback_adjust"] = {
        "rows": len(rows),
        "applied": applied,
        "ts": datetime.now(timezone.utc).isoformat(),
    }

    if not dry_run:
        dump_yaml(weights, weights_path)

    return {"updated": True, "applied": applied, "hooks": hooks, "path": str(weights_path)}
