"""Smoke tests — no long renders."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "eianun_recut"
sys.path.insert(0, str(SRC))

from common import parse_srt, remap_cues_to_timeline, format_timecode, parse_timecode  # noqa: E402
from styles import list_styles, pick_style_for_hook  # noqa: E402
from yamlutil import load_yaml  # noqa: E402
from feedback import load_weights  # noqa: E402
from jianying import build_timeline, build_proxy_draft  # noqa: E402


class SmokeTests(unittest.TestCase):
    def test_styles_three(self):
        styles = list_styles()
        self.assertGreaterEqual(len(styles), 3)
        self.assertEqual(pick_style_for_hook("结果前置").id, "result_first")
        self.assertEqual(pick_style_for_hook("操作闭环").id, "howto_steps")
        self.assertEqual(pick_style_for_hook("实测证明").id, "proof_demo")

    def test_weights_yaml(self):
        w = load_weights()
        self.assertIn("hooks", w)
        self.assertTrue(w["hooks"])

    def test_default_config(self):
        cfg = load_yaml(ROOT / "config" / "default.yaml")
        self.assertIn("video", cfg)

    def test_timecode_roundtrip(self):
        for s in (0, 1.5, 62.957, 402.26):
            tc = format_timecode(s)
            self.assertAlmostEqual(parse_timecode(tc), s, places=2)

    def test_srt_remap(self):
        cues = parse_srt(ROOT / "tests" / "fixtures" / "sample.srt")
        segs = [
            {"source_start": 55.453, "source_end": 62.957, "timeline_start": 0.0},
            {"source_start": 80.557, "source_end": 93.517, "timeline_start": 7.504},
        ]
        remapped = remap_cues_to_timeline(cues, segs)
        self.assertTrue(remapped)
        self.assertGreaterEqual(remapped[0].start, 0.0)

    def test_jianying_proxy(self):
        plan = {
            "clip_id": "clip_x",
            "title": "t",
            "duration": 10,
            "segments": [
                {
                    "source_start": 0,
                    "source_end": 5,
                    "timeline_start": 0,
                    "timeline_end": 5,
                    "role": "结果",
                    "title": "a",
                }
            ],
        }
        tl = build_timeline(plan)
        self.assertEqual(tl["canvas"]["width"], 1080)
        proxy = build_proxy_draft(plan, {"preview": "preview.mp4", "subtitle_srt": "subtitle.srt"})
        self.assertEqual(proxy["format"], "eianun.draft_proxy.v1")

    def test_generic_candidates_import(self):
        from candidates_generic import discover_generic_candidates
        from common import Cue
        cues = [
            Cue(1, 0, 2, "16亿免费额度测试"),
            Cue(2, 2, 5, "申请API并部署服务器"),
            Cue(3, 5, 9, "成功率100%几乎无感"),
            Cue(4, 9, 14, "GitHub自动切换负载均衡"),
            Cue(5, 14, 20, "关注完整版教程"),
        ]
        # expand fake denser cues
        more = []
        for i in range(20):
            more.append(Cue(10 + i, 20 + i * 3, 23 + i * 3, f"步骤{i} 配置面板 Token 免费"))
        cands = discover_generic_candidates(cues + more, 90, top_k=4)
        self.assertTrue(cands)


if __name__ == "__main__":
    unittest.main()
