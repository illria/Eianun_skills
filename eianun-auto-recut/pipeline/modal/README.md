# Modal 云端声音合成

本目录把 Chatterbox Multilingual V3 和 Fun-CosyVoice3 放到 Modal GPU 运行。Mac 只上传用户明确授权的短参考音频和文字稿，模型权重缓存到 Modal Volume；不要把 API key、Modal token 或用户媒体提交到 Git。

## 准备

```bash
python3 -m pip install modal
modal setup
modal volume create eianun-chatterbox-hf-cache
```

声音参考必须来自用户本人或明确授权的说话人，并放在 `../assets/user_assets/voice/`。正式运行前先生成试听，确认语速、英文读法和断句，再生成整段旁白。

## Chatterbox 试听

```bash
cd pipeline
modal run modal/chatterbox_v3_tts.py \
  --reference-audio ../assets/user_assets/voice/reference.wav \
  --script-file outputs/<project>/rewrite/script.srt \
  --preview-seconds 10 \
  --output outputs/<project>/voice/preview_chatterbox_v3.wav
```

脚本会优先尝试 V3；不支持 V3 参数时自动回退到 Multilingual V2。试听确认后去掉 `--preview-seconds` 生成整段旁白。

## CosyVoice3 试听

```bash
cd pipeline
modal run modal/cosyvoice3_tts.py \
  --reference-audio ../assets/user_assets/voice/reference.wav \
  --prompt-text "这里填写参考音频对应的逐字文本" \
  --script-file outputs/<project>/rewrite/script.srt \
  --preview-seconds 10 \
  --speed 1.0 \
  --output outputs/<project>/voice/preview_cosyvoice3.wav
```

首次运行会构建镜像并下载模型到 Modal Volume，后续任务复用权重。所有密钥通过 Modal Secret 或环境变量注入，不写入脚本和产物日志。
