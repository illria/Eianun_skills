"""Render the tutorial preview without cropping the source screen recording.

The standard Stage-B renderer uses a 9:16 crop for TikTok-style framing.  For
screen-recorded tutorials that crop can remove browser tabs, side panels, and
UI labels.  This preview keeps the whole source frame and pads it inside the
9:16 canvas so the ReCut review surface remains lossless.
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

from common import write_json  # noqa: E402
from renderer_b import render_stage_b_preview  # noqa: E402
from visual import plan_segment_layouts  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--visual-plan", type=Path, required=True)
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1280)
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    layouts = plan_segment_layouts(args.source, plan["segments"], samples_per_seg=3, visual_bias="blur_pad")
    for layout in layouts:
        # Force the lossless fit strategy even when a segment is classified as
        # UI-dense.  The source frame is scaled down and padded, never cropped.
        layout.strategy = "blur_pad"
        layout.crop = {"cx": 0.5, "cy": 0.5, "zoom": 1.0}
        layout.notes = (layout.notes + "; full_frame_fit=true").lstrip("; ")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    render_stage_b_preview(
        args.source,
        layouts,
        args.output,
        ass_path=None,
        burn_subtitles=False,
        width=args.width,
        height=args.height,
        crf=26,
        preset="ultrafast",
    )
    write_json(
        args.visual_plan,
        {
            "clip_id": plan.get("clip_id"),
            "mode": "full_frame_fit",
            "canvas": {"width": args.width, "height": args.height},
            "layouts": [l.to_dict() for l in layouts],
        },
    )
    print(f"preview={args.output}")


if __name__ == "__main__":
    main()
