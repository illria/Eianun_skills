# 用户资产目录

这是 Eianun ReCut 的唯一用户资产入口。用户可在开始新项目之前把素材放在这里；系统运行期间只读取，不会在此目录新增、修改、改名、覆盖或删除文件，也不会删除 NAS 挂载路径中的文件。

## 目录约定

```text
assets/user_assets/
├── source/       # 当前要处理的原始视频、SRT、简介、封面
├── references/   # 用来学习节奏的爆款参考视频、音频或字幕
└── voice/        # 用户本人或已授权的声音参考音频
```

## 使用规则

- 原始视频和对应字幕放入 `source/`。
- 爆款视频不要和原始视频混放，放入 `references/`。
- 声音克隆只使用本人或已获得明确授权的音频，放入 `voice/`。
- `/Volumes/...` 是 NAS 挂载路径，只作为外部来源读取，不复制、不删除。
- 自动处理结果统一写入 `pipeline/outputs/<项目名>/`，不回写用户资产目录。

## 推荐命名

```text
source/
  episode-XX.mp4
  episode-XX.srt
  episode-XX.md

references/
  reference-01.mp4
  reference-01.srt       # 如果有

voice/
  voice-reference-01.wav
```

新一期开始时，由用户提前放入 `source/` 中的资产，并在任务清单中指定项目名；不要把生成的 preview、final 或缓存文件放回这里。
