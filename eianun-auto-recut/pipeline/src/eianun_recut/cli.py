#!/usr/bin/env python3
"""Eianun ReCut unified CLI."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
USER_ASSET_SOURCE = ROOT.parent / "assets" / "user_assets" / "source"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def cmd_run(args: argparse.Namespace) -> None:
    from run_all import main as _  # type: ignore
    # rebuild argv for run_all
    argv = [
        "run_all.py",
        "--episode-dir", str(args.episode_dir),
        "--output-root", str(args.output_root),
        "--render-top", str(args.render_top),
    ]
    if args.video_name:
        argv += ["--video-name", args.video_name]
    if args.proxy:
        argv += ["--proxy", str(args.proxy)]
    if args.skip_a:
        argv.append("--skip-a")
    if args.skip_b:
        argv.append("--skip-b")
    if args.no_burn:
        argv.append("--no-burn")
    if args.no_handoff:
        argv.append("--no-handoff")
    if args.recipe:
        argv += ["--recipe", args.recipe]
    if args.seed_feedback:
        argv.append("--seed-feedback")
    if args.adjust_weights:
        argv.append("--adjust-weights")
    sys.argv = argv
    from run_all import main
    main()


def cmd_review(args: argparse.Namespace) -> None:
    import uvicorn
    # ensure imports resolve
    sys.path.insert(0, str(SRC))
    print(f"Eianun ReCut 审核台 → http://{args.host}:{args.port}")
    print(f"outputs: {ROOT / 'outputs'}")
    uvicorn.run("web.app:app", host=args.host, port=args.port, app_dir=str(SRC), reload=False)


def cmd_finalize(args: argparse.Namespace) -> None:
    from web.finalize import finalize_episode
    ep = Path(args.episode_out)
    if not ep.is_absolute():
        ep = (ROOT / "outputs" / args.episode_out).resolve()
    summary = finalize_episode(
        ep,
        only_kept=not args.all,
        burn_subtitles=not args.no_burn,
        handoff=not args.no_handoff,
    )
    print(summary)


def cmd_feedback(args: argparse.Namespace) -> None:
    from feedback import append_feedback, adjust_weights_from_feedback
    if args.clip_id:
        append_feedback(
            clip_id=args.clip_id,
            title=args.title or args.clip_id,
            hook_labels=[x for x in (args.hooks or "").split(",") if x.strip()],
            rating=args.rating,
            notes=args.notes or "",
            play_count=args.plays,
        )
        print("feedback appended")
    if args.adjust:
        print(adjust_weights_from_feedback())


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="eianun-recut", description="Eianun ReCut CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="Run full or partial pipeline")
    r.add_argument("--episode-dir", type=Path, default=USER_ASSET_SOURCE)
    r.add_argument("--output-root", type=Path, default=ROOT / "outputs")
    r.add_argument("--video-name", default=None)
    r.add_argument("--render-top", type=int, default=3)
    r.add_argument("--proxy", type=Path, default=USER_ASSET_SOURCE / "proxy.mp4")
    r.add_argument("--skip-a", action="store_true")
    r.add_argument("--skip-b", action="store_true")
    r.add_argument("--no-burn", action="store_true")
    r.add_argument("--no-handoff", action="store_true")
    r.add_argument("--recipe", default="reference_fast_explainer")
    r.add_argument("--seed-feedback", action="store_true")
    r.add_argument("--adjust-weights", action="store_true")
    r.set_defaults(func=cmd_run)

    rev = sub.add_parser("review", help="Start local review UI")
    rev.add_argument("--host", default="127.0.0.1")
    rev.add_argument("--port", type=int, default=8765)
    rev.set_defaults(func=cmd_review)

    f = sub.add_parser("finalize", help="Export final/ from review marks")
    f.add_argument("--episode-out", default="new_project", help="Episode output folder name or path")
    f.add_argument("--all", action="store_true", help="Export all non-deleted")
    f.add_argument("--no-burn", action="store_true")
    f.add_argument("--no-handoff", action="store_true")
    f.set_defaults(func=cmd_finalize)

    fb = sub.add_parser("feedback", help="Append publish feedback / adjust weights")
    fb.add_argument("--clip-id")
    fb.add_argument("--title")
    fb.add_argument("--hooks", help="comma-separated hook labels")
    fb.add_argument("--rating", type=int, default=4)
    fb.add_argument("--notes", default="")
    fb.add_argument("--plays", type=int, default=None)
    fb.add_argument("--adjust", action="store_true")
    fb.set_defaults(func=cmd_feedback)

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
