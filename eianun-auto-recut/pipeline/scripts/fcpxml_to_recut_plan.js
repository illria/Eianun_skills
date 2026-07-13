#!/usr/bin/env node
// Convert AI剪口播's exported FCPXML into an editable ReCut plan and a
// single ffmpeg filter graph for a chronological preview render.
const fs = require('fs');
const path = require('path');

const [, , fcpxmlFile, sourceSrt, outDir, mergeGapText] = process.argv;
if (!fcpxmlFile || !sourceSrt || !outDir) {
  console.error('用法: node fcpxml_to_recut_plan.js <cut.fcpxml> <source.srt> <out_dir>');
  process.exit(1);
}

function attr(tag, name) {
  const match = tag.match(new RegExp(`${name}="([^"]*)"`));
  return match ? match[1] : '';
}
function time(value) {
  const text = String(value).replace(/s$/, '');
  if (text.includes('/')) {
    const [n, d] = text.split('/').map(Number);
    return n / d;
  }
  return Number(text);
}
function tc(seconds) {
  const total = Math.max(0, Math.round(seconds * 1000));
  const h = Math.floor(total / 3600000);
  const m = Math.floor((total % 3600000) / 60000);
  const s = Math.floor((total % 60000) / 1000);
  const ms = total % 1000;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')},${String(ms).padStart(3, '0')}`;
}
function parseSrt(text) {
  return text.replace(/^\uFEFF/, '').replace(/\r/g, '').split(/\n\s*\n/).flatMap(block => {
    const lines = block.split('\n').map(s => s.trim()).filter(Boolean);
    const ti = lines.findIndex(line => line.includes('-->'));
    if (ti < 0) return [];
    const [a, b] = lines[ti].split('-->').map(s => s.trim().split(/\s+/)[0]);
    const parse = value => { const m = value.match(/^(\d+):(\d{2}):(\d{2})[,.](\d{3})$/); return Number(m[1])*3600+Number(m[2])*60+Number(m[3])+Number(m[4])/1000; };
    return [{ start: parse(a), end: parse(b), text: lines.slice(ti + 1).join('') }];
  });
}

const xml = fs.readFileSync(fcpxmlFile, 'utf8');
const sequenceMatch = xml.match(/<sequence\b[^>]*duration="([^"]+)"/);
const sequenceDuration = sequenceMatch ? time(sequenceMatch[1]) : 0;
const rawSegments = [...xml.matchAll(/<asset-clip\b[^>]*>/g)].map((m, index) => {
  const tag = m[0];
  const timelineStart = time(attr(tag, 'offset'));
  const sourceStart = time(attr(tag, 'start'));
  const duration = time(attr(tag, 'duration'));
  return {
    id: `ai-cut-${String(index + 1).padStart(3, '0')}`,
    source_start: Number(sourceStart.toFixed(3)),
    source_end: Number((sourceStart + duration).toFixed(3)),
    timeline_start: Number(timelineStart.toFixed(3)),
    timeline_end: Number((timelineStart + duration).toFixed(3)),
    role: 'AI剪口播保留片段',
    title: `保留片段 ${index + 1}`,
  };
});
if (!rawSegments.length) throw new Error('FCPXML 中没有 asset-clip');

const mergeGap = Number.isFinite(Number(mergeGapText)) ? Number(mergeGapText) : 0;
const sourceSegments = [];
for (const segment of rawSegments) {
  const previous = sourceSegments[sourceSegments.length - 1];
  if (previous && segment.source_start - previous.source_end <= mergeGap) {
    previous.source_end = segment.source_end;
  } else {
    sourceSegments.push({ ...segment });
  }
}
let cursor = 0;
const segments = sourceSegments.map((segment, index) => {
  const duration = segment.source_end - segment.source_start;
  const output = {
    ...segment,
    id: `ai-cut-${String(index + 1).padStart(3, '0')}`,
    timeline_start: Number(cursor.toFixed(3)),
    timeline_end: Number((cursor + duration).toFixed(3)),
  };
  cursor += duration;
  return output;
});
if (mergeGap > 0) console.log(`软化碎片：${rawSegments.length} -> ${segments.length} 个片段，恢复间隙上限 ${mergeGap}s`);

const output = {
  clip_id: 'ai_jian_koubo_export',
  title: 'AI剪口播审核导出（原顺序）',
  hook_type: '口播清理',
  duration: Number(cursor.toFixed(3)),
  segments,
  structure: ['原始教程顺序', '逐字口癖清理', '停顿清理'],
  reasons: ['读取用户导出的 FCPXML', '只保留 FCPXML 中确认后的连续片段', '不跨主题重排'],
  risks: ['这是口播清理版，不是最终抖音节奏版；需要继续按教程骨干做章节级压缩'],
  stage: 'A',
  source: 'AI剪口播 FCPXML',
  export_duration: Number(sequenceDuration.toFixed(3)),
  softening_gap_max: mergeGap,
};
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'edit_plan.json'), JSON.stringify(output, null, 2));
fs.writeFileSync(path.join(outDir, 'source_map.json'), JSON.stringify({ source_fcpxml: fcpxmlFile, source_srt: sourceSrt, segments }, null, 2));

// Keep subtitle cues editable and remap them to the exported timeline.
const cues = parseSrt(fs.readFileSync(sourceSrt, 'utf8'));
const remapped = [];
for (const cue of cues) {
  for (const seg of segments) {
    if (cue.end <= seg.source_start || cue.start >= seg.source_end) continue;
    const start = Math.max(cue.start, seg.source_start);
    const end = Math.min(cue.end, seg.source_end);
    if (end - start < 0.03) continue;
    remapped.push({ start: seg.timeline_start + start - seg.source_start, end: seg.timeline_start + end - seg.source_start, text: cue.text });
  }
}
fs.writeFileSync(path.join(outDir, 'subtitle.srt'), remapped.map((cue, i) => `${i + 1}\n${tc(cue.start)} --> ${tc(cue.end)}\n${cue.text}`).join('\n\n') + '\n');

// One filter graph avoids launching one ffmpeg process per tiny edit.
const selectExpr = segments.map(s => `between(t,${s.source_start.toFixed(3)},${s.source_end.toFixed(3)})`).join('+');
fs.writeFileSync(path.join(outDir, 'filter_complex.txt'), `[0:v]select='${selectExpr}',setpts=N/FRAME_RATE/TB,format=yuv420p[v];\n[0:a]aselect='${selectExpr}',asetpts=N/SR/TB[a]\n`);
console.log(`解析 FCPXML：${segments.length} 个保留片段，输出时长 ${output.duration}s`);
