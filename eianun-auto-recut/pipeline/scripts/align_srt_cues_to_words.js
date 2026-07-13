#!/usr/bin/env node
// Use corrected SRT cue boundaries to group a real word-level transcript.
const fs = require('fs');
const path = require('path');

const [, , srtFile, wordsFile, outDir] = process.argv;
if (!srtFile || !wordsFile || !outDir) {
  console.error('用法: node align_srt_cues_to_words.js <source.srt> <subtitles_words.json> <analysis_dir>');
  process.exit(1);
}
function seconds(value) {
  const m = value.trim().match(/^(\d+):(\d{2}):(\d{2})[,.](\d{3})$/);
  if (!m) throw new Error(`无法解析时间码: ${value}`);
  return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]) + Number(m[4]) / 1000;
}
const raw = fs.readFileSync(srtFile, 'utf8').replace(/^\uFEFF/, '').replace(/\r/g, '');
const cues = raw.split(/\n\s*\n/).map(block => {
  const lines = block.split('\n').map(s => s.trim()).filter(Boolean);
  const timeIndex = lines.findIndex(line => line.includes('-->'));
  if (timeIndex < 0) return null;
  const [startText, endText] = lines[timeIndex].split('-->').map(s => s.trim().split(/\s+/)[0]);
  return { start: seconds(startText), end: seconds(endText), text: lines.slice(timeIndex + 1).join('').replace(/\s+/g, '') };
}).filter(Boolean);
const words = JSON.parse(fs.readFileSync(wordsFile, 'utf8'));
const map = [];
const analysis = [];
for (const cue of cues) {
  const idxs = [];
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    if (w.isGap) continue;
    const midpoint = (Number(w.start) + Number(w.end)) / 2;
    if (midpoint >= cue.start && midpoint < cue.end) idxs.push(i);
  }
  if (!idxs.length) continue;
  map.push({ startIdx: idxs[0], endIdx: idxs[idxs.length - 1] });
  analysis.push(`${analysis.length}: ${idxs.map(i => words[i].text).join('') || cue.text}`);
}
const gaps = words.map((w, i) => w.isGap ? i : null).filter(i => i !== null);
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'sentence_map.json'), JSON.stringify(map, null, 2));
fs.writeFileSync(path.join(outDir, 'analysis.txt'), analysis.join('\n'));
fs.writeFileSync(path.join(outDir, 'auto_selected.json'), JSON.stringify(gaps, null, 2));
console.log(`按 SRT 对齐 ${cues.length} 条字幕 -> ${map.length} 条分析句、${gaps.length} 个静音段`);
