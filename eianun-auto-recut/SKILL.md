---
name: eianun-auto-recut
description: 可复刻的 YouTube 长视频到抖音短视频自动剪辑中心规范。读取只读用户资产，学习参考视频音频与文案结构，重写教程文案，调用授权声音服务，按句匹配原画面，生成 ReCut 审核草稿和最终交付物。用于自动剪辑、爆款视频学习、教程重写、授权配音、ReCut 审核和个性化剪辑流程。
---

# Eianun ReCut 项目 Skill 协议

这个文件是项目的可复刻入口，不是要求用户现在安装的 Codex 插件。任何人复制本目录后，都应按照这里的工作流、目录和产物契约运行。

## 1. 固定目录契约

```text
eianun-auto-recut/
├── assets/user_assets/
│   ├── source/       # 用户原始资产，只读
│   ├── references/   # 爆款参考视频/音频/字幕
│   └── voice/        # 用户本人或已授权声音样本
├── pipeline/
│   ├── config/       # 评分、字幕、风格配方
│   ├── modal/        # 云端声音合成适配器
│   ├── src/          # 自动处理引擎
│   └── outputs/      # 每个任务的独立产物
└── recut-ui/         # 浏览器审核与时间线工作台
```

硬性规则：`assets/user_assets/source/` 只读。流水线不得在其中新增、修改、改名、覆盖或删除文件；NAS `/Volumes/...` 也只读。

## 2. 标准工作流

按顺序执行，不跳阶段：

1. **资产接入**：发现视频、SRT、简介和封面，生成 `source_manifest.json`。
2. **参考学习**：提取参考视频音频，转写带时间轴文本，分析钩子、信息密度、句长、镜头变化和教程推进方式；只学习结构，不复制内容。
3. **文案重写**：根据原视频事实生成“结果/收益 → 问题 → 操作步骤 → 画面验证 → 总结 CTA”的完整短视频稿。
4. **声音生成**：只有用户本人或明确授权的参考音频才能进入 Modal/CosyVoice3；先试听，再生成整段旁白。
5. **时间对齐**：把新旁白拆成句子，建立“新文案句子 → 原 SRT 句子 → 原视频时间段 → 画面策略 → 新音频时间段”的映射。
6. **画面重构**：依据映射裁切和重排；教程步骤必须保持前置关系，禁止无依据的随机拼接。
7. **审核草稿**：生成字幕、比例、剪辑计划和预览视频，由 `recut-ui` 展示播放器、字幕面板和四条轨道。
8. **用户审核**：用户可以播放、拖动、裁切、重排、删除、换比例并保存草稿；所有 UI 操作写入操作日志。
9. **最终交付**：审核确认后写入 `pipeline/outputs/<project>/final/`，输出视频、SRT、剪辑计划、封面、发布文案和剪映交接包。
10. **个性化学习**：对比 AI 初稿与用户实际操作，更新个人剪辑偏好；不新增一个必须用户操作的“学习模块”。

## 3. 产物契约

每个任务必须可追溯：

```text
pipeline/outputs/<project>/
├── source_manifest.json
├── reference_learning/
│   ├── transcript.srt
│   ├── transcript.json
│   ├── analysis.md
│   └── style_recipe.json
├── rewrite/
│   ├── script.srt
│   ├── script.md
│   └── source_map.json
├── voice/
│   ├── preview.wav
│   └── narration.wav
├── candidates/
├── recut_plan.json
├── preview/
├── review.json
└── final/
```

没有 `source_map`、字幕时间轴或审核记录，不得标记为最终成片。

## 4. 运行入口

默认从统一用户资产目录读取，不把结果写回 `source/`：

```bash
cd pipeline
python3 src/eianun_recut/cli.py run \
  --episode-dir ../assets/user_assets/source \
  --output-root outputs \
  --video-name <project-name>

python3 src/eianun_recut/cli.py review
python3 src/eianun_recut/cli.py finalize --episode-out <project-name> --all
```

`recut-ui/` 是可选的浏览器时间线审核前端；先启动 `pipeline` 生成草稿和预览，再在该前端加载对应任务产物。

声音生成必须使用 `modal/` 中的适配器，并通过环境变量或 Modal Secret 提供密钥；不得把密钥写入仓库或日志。

## 5. 复刻验收标准

其他人复制项目后，至少应能验证：

- 输入一条横屏视频和对应 SRT，生成 `source_manifest.json`。
- 输入一条参考视频，生成带时间轴的转写和风格配方。
- 生成的新文案不引入原视频不存在的事实。
- 每句新旁白都有可追溯的原视频画面映射。
- ReCut 可以加载预览、字幕和四条轨道。
- 用户审核操作可以被记录并用于下一次剪辑。
- 最终输出与用户源资产隔离，NAS 和 `source/` 均未被修改。
