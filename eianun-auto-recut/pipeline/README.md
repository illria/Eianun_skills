# Eianun ReCut — 完整产品

YouTube 长视频 → 抖音短视频候选。**Mac 本地半自动**：挑选、重排、竖屏重构、字幕、封面、审核、剪映交接。

## 一分钟上手

```bash
cd pipeline
python3 -m pip install -r requirements.txt

# 1) 把新一期原始资产放入 ../assets/user_assets/source/ 后运行
python3 src/eianun_recut/cli.py run --seed-feedback --adjust-weights

# 2) 打开审核台
python3 src/eianun_recut/cli.py review
# 浏览器打开 http://127.0.0.1:8765

# 3) 审核台里：保留/删除/调序/换样式/重渲染 → 确认导出 final/
# 或 CLI：
python3 src/eianun_recut/cli.py finalize --episode-out new_project --all
```

## 任意一期

把素材放进一个目录（至少：横屏视频 + SRT；可选简介 md）：

```bash
python3 src/eianun_recut/cli.py run \
  --episode-dir /path/to/我的第18期 \
  --output-root outputs \
  --video-name 第18期视频 \
  --render-top 3
```

候选发现：

- `auto`：有适配 seed 时用结构蓝图，否则通用滑动窗口 + 钩子重排
- Stage A：`--mode generic|seeds|auto`（见 `run_stage_a.py`）

## 审核台能力（方案 4.7）

| 能力 | 支持 |
| --- | --- |
| 播放 3 个候选 | ✅ |
| 入选理由 / 风险 | ✅ |
| 调整片段顺序 | ✅ 上移/下移 |
| 裁切入出点 | ✅ |
| 删除某段 | ✅ |
| 更换字幕样式包 | ✅ result_first / howto_steps / proof_demo |
| 保留 / 删除 / 重生成 | ✅ |
| 按计划重渲染 | ✅ |
| 确认后导出 final/ + 剪映交接 | ✅ |

## 标准输出

```text
outputs/<视频名>/
├── source_manifest.json
├── candidates.json
├── clip_01/
│   ├── preview.mp4
│   ├── subtitle.srt / subtitle.ass
│   ├── edit_plan.json / source_map.json
│   ├── publish.md / cover.png
│   ├── style_recipe.json / visual_plan.json
│   ├── review.json
│   └── draft_handoff/
└── final/                 # 审核确认后
    ├── clip_01/ ...
    ├── final_summary.json
    └── ALL_PUBLISH.md
```

## 模块

| 路径 | 作用 |
| --- | --- |
| `src/eianun_recut/ingest.py` | 通用资产发现 |
| `candidates_generic.py` | 通用滑动窗口候选 |
| `run_stage_a.py` / `run_stage_b.py` | A/B 阶段 |
| `web/` | FastAPI 审核台 |
| `jianying.py` | draft_handoff + 模板替换包 |
| `feedback.py` | 发布反馈反调权重 |
| `cli.py` | 统一命令行 |

## 测试

```bash
python3 -m unittest tests/test_smoke.py -v
```

## 明确不做（方案边界）

- 自动发布抖音
- 大规模 B-roll 素材库
- 完全无人审核
- 绑定特定剪映版本才能出成片（成片以 FFmpeg `preview.mp4` 为准）
