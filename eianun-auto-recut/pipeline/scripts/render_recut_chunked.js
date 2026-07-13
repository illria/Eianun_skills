#!/usr/bin/env node
// Render a large FCPXML-derived plan in bounded source windows so ffmpeg's
// select expression stays small and the output remains chronological.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const [, , planFile, sourceVideo, outDir, chunkText] = process.argv;
if (!planFile || !sourceVideo || !outDir) {
  console.error('用法: node render_recut_chunked.js <edit_plan.json> <source.mov> <out_dir> [chunk_seconds]');
  process.exit(1);
}
const chunkSeconds = Number(chunkText || 300);
const plan = JSON.parse(fs.readFileSync(planFile, 'utf8'));
const segments = plan.segments || [];
const sourceDuration = Math.max(...segments.map(s => Number(s.source_end)));
fs.mkdirSync(outDir, { recursive: true });

const partFiles = [];
for (let start = 0, index = 0; start < sourceDuration; start += chunkSeconds, index += 1) {
  const end = Math.min(sourceDuration, start + chunkSeconds);
  const selected = segments.filter(s => Number(s.source_end) > start && Number(s.source_start) < end);
  if (!selected.length) continue;
  const expr = selected.map(s => {
    const a = Math.max(start, Number(s.source_start)) - start;
    const b = Math.min(end, Number(s.source_end)) - start;
    return `between(t,${a.toFixed(3)},${b.toFixed(3)})`;
  }).join('+');
  const filterFile = path.join(outDir, `part_${String(index).padStart(3, '0')}.txt`);
  const partFile = path.join(outDir, `part_${String(index).padStart(3, '0')}.mp4`);
  fs.writeFileSync(filterFile, `[0:v]select='${expr}',setpts=N/FRAME_RATE/TB,format=yuv420p[v];\n[0:a]aselect='${expr}',asetpts=N/SR/TB[a]\n`);
  console.log(`渲染分片 ${index + 1}: 源 ${start.toFixed(1)}–${end.toFixed(1)}s，保留 ${selected.length} 段`);
  const result = spawnSync('ffmpeg', [
    '-hide_banner', '-y', '-ss', String(start), '-t', String(end - start), '-i', sourceVideo,
    '-filter_complex_script', filterFile, '-map', '[v]', '-map', '[a]',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22',
    '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', partFile,
  ], { stdio: 'inherit' });
  if (result.status !== 0) process.exit(result.status || 1);
  partFiles.push(partFile);
}

const concatFile = path.join(outDir, 'parts.txt');
fs.writeFileSync(concatFile, partFiles.map(file => `file '${file.replace(/'/g, "'\\''")}'`).join('\n') + '\n');
const finalFile = path.join(outDir, 'preview.mp4');
const concat = spawnSync('ffmpeg', [
  '-hide_banner', '-y', '-f', 'concat', '-safe', '0', '-i', concatFile,
  '-c', 'copy', '-movflags', '+faststart', finalFile,
], { stdio: 'inherit' });
if (concat.status !== 0) process.exit(concat.status || 1);
fs.writeFileSync(path.join(outDir, 'parts_manifest.json'), JSON.stringify({ chunk_seconds: chunkSeconds, parts: partFiles, preview: finalFile }, null, 2));
console.log(`✅ 预览完成: ${finalFile}`);
