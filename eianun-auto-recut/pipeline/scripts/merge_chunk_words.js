#!/usr/bin/env node
// Merge AI剪口播 word JSON files from fixed-duration chunks.
const fs = require('fs');
const path = require('path');

const [, , chunksDir, segmentSecondsText, outFile] = process.argv;
if (!chunksDir || !segmentSecondsText || !outFile) {
  console.error('用法: node merge_chunk_words.js <chunks_dir> <segment_seconds> <out.json>');
  process.exit(1);
}
const segmentSeconds = Number(segmentSecondsText);
const files = fs.readdirSync(chunksDir)
  .filter(name => /^chunk_\d{3}$/.test(name))
  .sort()
  .map(name => path.join(chunksDir, name, 'subtitles_words.json'))
  .filter(file => fs.existsSync(file));
if (!files.length) throw new Error('没有找到分段 subtitles_words.json');

const merged = [];
files.forEach((file, chunkIndex) => {
  const offset = chunkIndex * segmentSeconds;
  const words = JSON.parse(fs.readFileSync(file, 'utf8'));
  for (const word of words) {
    merged.push({
      text: word.text || '',
      start: Math.round((Number(word.start) + offset) * 100) / 100,
      end: Math.round((Number(word.end) + offset) * 100) / 100,
      isGap: Boolean(word.isGap),
    });
  }
});

fs.mkdirSync(path.dirname(outFile), { recursive: true });
fs.writeFileSync(outFile, JSON.stringify(merged, null, 2));
console.log(`合并 ${files.length} 段 -> ${merged.filter(w => !w.isGap).length} 字、${merged.filter(w => w.isGap).length} 个静音段`);
