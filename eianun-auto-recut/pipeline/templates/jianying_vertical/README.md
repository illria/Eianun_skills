# 剪映竖屏模板说明（阶段 C）
# 本仓库不绑定特定剪映版本；draft_handoff 输出可导入检查的交接包。

template_id: eianun_vertical_v1
canvas:
  width: 1080
  height: 1920
  fps: 30

tracks:
  - name: video_main
    type: video
  - name: subtitle
    type: text
  - name: cover_title
    type: text

import_steps:
  - 打开剪映，新建 9:16 草稿或复制本机模板
  - 将 preview.mp4 拖入主轨道（或按 segments 逐段替换）
  - 导入 subtitle.srt 或按 draft_content.proxy.json 文本轨对齐
  - 用 cover.png 做封面
  - 人工微调字幕位置与关键 UI 放大后导出

compat_note: >
  新版剪映草稿格式有版本风险，因此 draft_handoff 是可关闭附加能力，
  最终成片以 FFmpeg preview.mp4 为准。
