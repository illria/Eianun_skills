#!/usr/bin/env node
// Convert an existing SRT into the word-level shape expected by AI剪口播.
// When a real ASR response is unavailable, each subtitle cue is split into
// characters and given an even share of the cue duration. This keeps the
// original timing and makes the local filler/semantic review tools usable.

const fs = require('fs');
const path = require('path');

const [, , srtFile, outFile, analysisDir] = process.argv;
if (!srtFile || !outFile) {
  console.error('用法: node srt_to_ai_jian_words.js <input.srt> <output.json>');
  process.exit(1);
}

function toSeconds(value) {
  const m = value.trim().match(/^(\d+):(\d{2}):(\d{2})[,.](\d{3})$/);
  if (!m) throw new Error(`无法解析时间码: ${value}`);
  return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]) + Number(m[4]) / 1000;
}

const raw = fs.readFileSync(srtFile, 'utf8').replace(/^\uFEFF/, '').replace(/\r/g, '');
const blocks = raw.split(/\n\s*\n/);
const words = [];
let lastEnd = 0;
let cueCount = 0;
const sentenceMap = [];
const analysisLines = [];

for (const block of blocks) {
  const lines = block.split('\n').map(s => s.trim()).filter(Boolean);
  const timeIndex = lines.findIndex(line => line.includes('-->'));
  if (timeIndex < 0) continue;
  const [startText, endText] = lines[timeIndex].split('-->').map(s => s.trim().split(/\s+/)[0]);
  const start = toSeconds(startText);
  const end = toSeconds(endText);
  const text = lines.slice(timeIndex + 1).join('').replace(/\s+/g, '');
  if (!text || end <= start) continue;
  cueCount += 1;

  const gap = start - lastEnd;
  if (gap >= 0.2) {
    words.push({ text: '', start: Math.round(lastEnd * 100) / 100, end: Math.round(start * 100) / 100, isGap: true });
  }

  const chars = Array.from(text);
  const sentenceStartIdx = words.length;
  const step = (end - start) / chars.length;
  chars.forEach((char, index) => {
    const charStart = start + step * index;
    const charEnd = index === chars.length - 1 ? end : start + step * (index + 1);
    words.push({
      text: char,
      start: Math.round(charStart * 100) / 100,
      end: Math.round(charEnd * 100) / 100,
      isGap: false,
    });
  });
  sentenceMap.push({ startIdx: sentenceStartIdx, endIdx: words.length - 1 });
  analysisLines.push(`${sentenceMap.length - 1}: ${text}`);
  lastEnd = end;
}

if (!words.length) throw new Error('SRT 没有可用字幕');
fs.mkdirSync(path.dirname(outFile), { recursive: true });
fs.writeFileSync(outFile, JSON.stringify(words, null, 2));
if (analysisDir) {
  fs.mkdirSync(analysisDir, { recursive: true });
  fs.writeFileSync(path.join(analysisDir, 'sentence_map.json'), JSON.stringify(sentenceMap, null, 2));
  fs.writeFileSync(path.join(analysisDir, 'analysis.txt'), analysisLines.join('\n'));
  fs.writeFileSync(path.join(analysisDir, 'auto_selected.json'), JSON.stringify(words.map((w, i) => w.isGap ? i : null).filter(i => i !== null), null, 2));
}
console.log(`已转换 ${cueCount} 条字幕 -> ${words.filter(w => !w.isGap).length} 字、${words.filter(w => w.isGap).length} 个静音段`);
if (analysisDir) console.log(`已按字幕屏生成 ${sentenceMap.length} 条分析句`);
console.log(outFile);
