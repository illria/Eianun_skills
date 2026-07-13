#!/usr/bin/env bash
# Chunk a long talking-head video before sending audio to AI剪口播.
# Usage: run_transcribe_chunked.sh <video> <base_dir> [segment_seconds]
set -euo pipefail

VIDEO_PATH="${1:?video path required}"
BASE_DIR="${2:?base output dir required}"
SEGMENT_SECONDS="${3:-300}"
SKILL_DIR="${SKILL_DIR:-/Users/wenruo/.codex/skills/AI剪口播}"

if [[ ! -f "$VIDEO_PATH" ]]; then
  echo "视频不存在: $VIDEO_PATH" >&2
  exit 1
fi

TRANSCRIBE_DIR="$BASE_DIR/1_转录"
CHUNKS_DIR="$TRANSCRIBE_DIR/chunks"
mkdir -p "$CHUNKS_DIR"

echo "📦 提取完整音频..."
ffmpeg -i "file:$VIDEO_PATH" -vn -ac 1 -ar 16000 -c:a libmp3lame -b:a 64k -y "$TRANSCRIBE_DIR/audio.mp3" >/dev/null 2>&1

echo "✂️ 按 ${SEGMENT_SECONDS}s 切分音频..."
rm -f "$CHUNKS_DIR"/chunk_*.mp3
ffmpeg -i "$TRANSCRIBE_DIR/audio.mp3" -f segment -segment_time "$SEGMENT_SECONDS" -reset_timestamps 1 -c copy -y "$CHUNKS_DIR/chunk_%03d.mp3" >/dev/null 2>&1

index=0
for chunk in "$CHUNKS_DIR"/chunk_*.mp3; do
  [[ -f "$chunk" ]] || continue
  out="$CHUNKS_DIR/$(basename "${chunk%.mp3}")"
  mkdir -p "$out"
  echo "🎤 转录 $(basename "$chunk")（起点 $((index * SEGMENT_SECONDS))s）..."
  bash "$SKILL_DIR/scripts/volcengine_flash_transcribe.sh" "$chunk" "$out"
  node "$SKILL_DIR/scripts/generate_subtitles.js" "$out/volcengine_v3_result.json" "" "$out"
  index=$((index + 1))
done

node "$(cd "$(dirname "$0")" && pwd)/merge_chunk_words.js" "$CHUNKS_DIR" "$SEGMENT_SECONDS" "$TRANSCRIBE_DIR/subtitles_words.json"
printf '{"segment_seconds":%s,"chunks":%s}\n' "$SEGMENT_SECONDS" "$index" > "$TRANSCRIBE_DIR/chunks_manifest.json"
echo "✅ 分段转录完成：${index} 段"
