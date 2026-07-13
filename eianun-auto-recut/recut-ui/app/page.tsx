"use client";

import {
  MouseEvent as ReactMouseEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

type SubtitleCue = {
  id: number;
  start: number;
  end: number;
  text: string;
};

type DraftClip = {
  id: string;
  title: string;
  sourceStart: number;
  sourceEnd: number;
  color: string;
  layout: string;
};

type SequenceClip = DraftClip & {
  timelineStart: number;
  timelineEnd: number;
  duration: number;
};

type SequenceCue = SubtitleCue & {
  timelineStart: number;
  timelineEnd: number;
  clipId: string;
};

type CanvasMode = "vertical" | "landscape" | "classic" | "square";

type CanvasOption = {
  id: CanvasMode;
  label: string;
  shortLabel: string;
  dimensions: string;
  description: string;
};

type OperationEvent = {
  id: string;
  type: string;
  details: string;
  at: string;
};

type DraftSnapshot = {
  candidateId: string;
  clips: DraftClip[];
  canvasMode: CanvasMode;
};

const CANVAS_OPTIONS: CanvasOption[] = [
  {
    id: "landscape",
    label: "16:9 横屏教学",
    shortLabel: "16:9 横屏",
    dimensions: "1280 × 720",
    description: "YouTube / 电脑教学",
  },
  {
    id: "classic",
    label: "4:3 传统讲解",
    shortLabel: "4:3 讲解",
    dimensions: "960 × 720",
    description: "录屏 / 课件",
  },
  {
    id: "square",
    label: "1:1 方形",
    shortLabel: "1:1 方形",
    dimensions: "720 × 720",
    description: "信息流卡片",
  },
  {
    id: "vertical",
    label: "9:16 竖屏适配",
    shortLabel: "9:16 竖屏",
    dimensions: "720 × 1280",
    description: "抖音 / Shorts",
  },
];

type ShortCandidate = {
  id: string;
  badge: string;
  title: string;
  score: number;
  label?: string;
  duration: number;
  videoSrc: string;
  subtitleSrc: string;
  planSrc: string;
  clips: DraftClip[];
  ratioVideoSrc?: Partial<Record<CanvasMode, string>>;
};

const SOURCE_DURATION = 1306.539;
const MIN_PX_PER_SECOND = 14;
const MAX_PX_PER_SECOND = 34;
const STORAGE_KEY = "eianun-recut-episode-17-short-draft-v7";
const OPERATION_LOG_KEY = "eianun-recut-operation-log-v1";

const DEFAULT_CLIPS: DraftClip[] = [
  {
    id: "result",
    title: "先看16亿额度",
    sourceStart: 55.453,
    sourceEnd: 62.957,
    color: "cyan",
    layout: "结果前置 · 放大额度",
  },
  {
    id: "proof",
    title: "稳定性实测",
    sourceStart: 80.557,
    sourceEnd: 93.517,
    color: "violet",
    layout: "放大响应 · 高亮100%",
  },
  {
    id: "hook",
    title: "16种免费来源",
    sourceStart: 8.873,
    sourceEnd: 14.973,
    color: "amber",
    layout: "大字钩子 · 16亿Token",
  },
  {
    id: "aggregate",
    title: "GitHub聚合与切换",
    sourceStart: 21.133,
    sourceEnd: 32.253,
    color: "rose",
    layout: "聚合逻辑 · 关键词标注",
  },
  {
    id: "promise",
    title: "部署自己的API",
    sourceStart: 32.253,
    sourceEnd: 42.713,
    color: "cyan",
    layout: "步骤预告 · 结尾承诺",
  },
];

const COHERENT_CLIPS: DraftClip[] = [
  {
    id: "coherent-overview",
    title: "16亿免费 API 怎么用",
    sourceStart: 4.253,
    sourceEnd: 62.957,
    color: "cyan",
    layout: "连续主线 · 概览与聚合逻辑",
  },
  {
    id: "coherent-proof",
    title: "聚合后直接看稳定性",
    sourceStart: 62.957,
    sourceEnd: 93.517,
    color: "violet",
    layout: "连续主线 · 使用状态与实测",
  },
];

const TUTORIAL_CLIPS: DraftClip[] = [
  { id: "tutorial-hook", title: "16个来源与16亿 Token", sourceStart: 4.253, sourceEnd: 14.973, color: "amber", layout: "开端主旨 · 先说结果" },
  { id: "tutorial-prereq", title: "Linux 服务器与 Node 环境", sourceStart: 116.817, sourceEnd: 130.526, color: "cyan", layout: "前置条件 · 准备环境" },
  { id: "tutorial-node", title: "安装 Node 20 并确认成功", sourceStart: 182.657, sourceEnd: 202.157, color: "violet", layout: "安装环境 · 命令与成功反馈" },
  { id: "tutorial-clone", title: "克隆项目并安装依赖", sourceStart: 202.157, sourceEnd: 229.973, color: "rose", layout: "拉取项目 · 安装依赖" },
  { id: "tutorial-build", title: "配置目录并构建前端", sourceStart: 232.493, sourceEnd: 256.673, color: "cyan", layout: "构建面板 · 等待成功" },
  { id: "tutorial-panel", title: "启动服务并准备 API Key", sourceStart: 256.673, sourceEnd: 276.167, color: "violet", layout: "启动面板 · 选择提供商" },
  { id: "tutorial-verify", title: "申请 Gemini Key、添加并验证绿色", sourceStart: 386.777, sourceEnd: 445.887, color: "amber", layout: "申请验证 · 健康状态" },
];

const AI_CUT_CLIPS: DraftClip[] = [
  { id: "ai-cut-0", title: "AI清理 · 00–05分钟", sourceStart: 0, sourceEnd: 282.602, color: "amber", layout: "原顺序 · 口癖和停顿清理" },
  { id: "ai-cut-1", title: "AI清理 · 05–10分钟", sourceStart: 282.602, sourceEnd: 558.47, color: "cyan", layout: "原顺序 · 保留教程连续性" },
  { id: "ai-cut-2", title: "AI清理 · 10–15分钟", sourceStart: 558.47, sourceEnd: 834.868, color: "violet", layout: "原顺序 · 保留操作步骤" },
  { id: "ai-cut-3", title: "AI清理 · 15–20分钟", sourceStart: 834.868, sourceEnd: 1109.899, color: "rose", layout: "原顺序 · 保留验证过程" },
  { id: "ai-cut-4", title: "AI清理 · 20分钟以后", sourceStart: 1109.899, sourceEnd: 1209.965, color: "cyan", layout: "原顺序 · 收尾片段" },
];

// Latest coherence-first tutorial draft.  The ReCut player uses the
// flattened preview's timeline coordinates here; original source coordinates
// remain traceable in recut_plan.json/source_map.json.
const LATEST_TUTORIAL_CLIPS: DraftClip[] = [
  { id: "latest-01", title: "16亿免费额度", sourceStart: 0, sourceEnd: 25.96, color: "amber", layout: "钩子 · 先说资源价值" },
  { id: "latest-02", title: "语音识别、OCR、生图", sourceStart: 25.96, sourceEnd: 37.91, color: "cyan", layout: "范围 · 明确本期主题" },
  { id: "latest-03", title: "硅基流动注册与接入", sourceStart: 37.91, sourceEnd: 68.27, color: "violet", layout: "步骤 · 注册额度与工作流" },
  { id: "latest-04", title: "轻量任务额度", sourceStart: 68.27, sourceEnd: 98.37, color: "rose", layout: "步骤 · 小模型先实用" },
  { id: "latest-05", title: "N8N稳定性实测", sourceStart: 98.37, sourceEnd: 165.92, color: "cyan", layout: "验证 · 失败率与调用成功" },
  { id: "latest-06", title: "OCR与语音识别", sourceStart: 165.92, sourceEnd: 194.02, color: "amber", layout: "结果 · 覆盖更多任务" },
  { id: "latest-07", title: "免费AI资源导航库", sourceStart: 194.02, sourceEnd: 227.73, color: "violet", layout: "步骤 · 找到资源总表" },
  { id: "latest-08", title: "按模型与供应商筛选", sourceStart: 227.73, sourceEnd: 263.61, color: "rose", layout: "步骤 · 公开模型与API" },
  { id: "latest-09", title: "添加第三方API", sourceStart: 263.61, sourceEnd: 307.49, color: "cyan", layout: "操作 · 自定义接入" },
  { id: "latest-10", title: "分类、排行与更新", sourceStart: 307.49, sourceEnd: 322.95, color: "amber", layout: "结果 · 持续维护" },
  { id: "latest-11", title: "为什么搭中转站", sourceStart: 322.95, sourceEnd: 356.98, color: "violet", layout: "步骤 · 统一管理" },
  { id: "latest-12", title: "统一接入免费渠道", sourceStart: 356.98, sourceEnd: 401.63, color: "rose", layout: "操作 · 实测后筛选" },
  { id: "latest-13", title: "Docker Compose部署", sourceStart: 401.63, sourceEnd: 432.4, color: "cyan", layout: "操作 · 按教程部署" },
  { id: "latest-14", title: "按用途选择资源", sourceStart: 432.4, sourceEnd: 476.21, color: "amber", layout: "结果 · 生图、编码、聊天" },
  { id: "latest-15", title: "长期跟踪与最终推荐", sourceStart: 476.21, sourceEnd: 518.68, color: "violet", layout: "收尾 · 导航库与实测结论" },
];

// Regenerated from the source transcript with the reference_fast_explainer
// recipe. These coordinates belong to the flattened preview, so each clip
// remains editable in ReCut without jumping back to unrelated source scenes.
const REFERENCE_TUTORIAL_CLIPS: DraftClip[] = [
  { id: "reference-01", title: "16亿免费额度，先说清楚能拿来做什么", sourceStart: 0, sourceEnd: 6.01, color: "amber", layout: "钩子 · 结果前置" },
  { id: "reference-02", title: "本期只讲语音识别、OCR 和生图", sourceStart: 6.01, sourceEnd: 19.88, color: "cyan", layout: "范围 · 明确主题" },
  { id: "reference-03", title: "硅基流动：注册即送额度并接入工作流", sourceStart: 19.88, sourceEnd: 43.95, color: "violet", layout: "步骤 · 注册与接入" },
  { id: "reference-04", title: "先用小模型做轻量任务", sourceStart: 43.95, sourceEnd: 61.41, color: "rose", layout: "步骤 · 先做轻量任务" },
  { id: "reference-05", title: "N8N 实测：失败率下降，调用更稳定", sourceStart: 61.41, sourceEnd: 98.17, color: "cyan", layout: "验证 · 稳定性反馈" },
  { id: "reference-06", title: "OCR、PDF 和语音识别也能覆盖", sourceStart: 98.17, sourceEnd: 122.53, color: "amber", layout: "结果 · 覆盖任务" },
  { id: "reference-07", title: "找到一份持续更新的免费 AI 资源导航库", sourceStart: 122.53, sourceEnd: 141.11, color: "violet", layout: "步骤 · 找到导航库" },
  { id: "reference-08", title: "按公开模型和 API 供应商筛选", sourceStart: 141.11, sourceEnd: 157.12, color: "rose", layout: "步骤 · 筛选资源" },
  { id: "reference-09", title: "把第三方 API 添加到自己的列表", sourceStart: 157.12, sourceEnd: 167.11, color: "cyan", layout: "操作 · 添加 API" },
  { id: "reference-10", title: "资源分类、排行和更新都在这里", sourceStart: 167.11, sourceEnd: 175.74, color: "amber", layout: "结果 · 资源反馈" },
  { id: "reference-11", title: "资源太分散，为什么要搭自己的中转站", sourceStart: 175.74, sourceEnd: 197.58, color: "violet", layout: "步骤 · 说明中转站" },
  { id: "reference-12", title: "统一接入多个免费渠道，先用实测结果筛选", sourceStart: 197.58, sourceEnd: 211.26, color: "rose", layout: "操作 · 统一接入" },
  { id: "reference-13", title: "按 Docker Compose 教程部署", sourceStart: 211.26, sourceEnd: 224.63, color: "cyan", layout: "操作 · 部署" },
  { id: "reference-14", title: "生图、编码、聊天分别怎么选", sourceStart: 224.63, sourceEnd: 264.34, color: "amber", layout: "结果 · 选择建议" },
  { id: "reference-15", title: "长期跟踪免费模型，给出最终推荐", sourceStart: 264.34, sourceEnd: 278.28, color: "violet", layout: "收尾 · 下一步" },
];

// Coherent full-tutorial regeneration. The video itself is made from
// sentence-level visual shots, while these 18 chapter clips expose the
// continuous tutorial spine for dragging and review in ReCut.
const REFERENCE_TUTORIAL_V3_CLIPS: DraftClip[] = [
  { id: "v3-01", title: "16亿免费额度：先说清楚能解决什么", sourceStart: 0, sourceEnd: 45.72, color: "amber", layout: "钩子 · 结果承诺" },
  { id: "v3-02", title: "先看高强度使用和稳定返回", sourceStart: 45.72, sourceEnd: 90.11, color: "cyan", layout: "验证 · 实测证明" },
  { id: "v3-03", title: "从实测转入申请、部署和汇聚流程", sourceStart: 90.11, sourceEnd: 116.23, color: "violet", layout: "过渡 · 进入教程" },
  { id: "v3-04", title: "准备 Linux 服务器并安装 Node 20", sourceStart: 116.23, sourceEnd: 198.75, color: "rose", layout: "步骤 · 服务器与 Node 前置" },
  { id: "v3-05", title: "拉取 free-llm-api 并确认安装成功", sourceStart: 198.75, sourceEnd: 229.08, color: "amber", layout: "步骤 · 克隆项目并安装依赖" },
  { id: "v3-06", title: "构建前端、启动服务并添加 API Key", sourceStart: 229.08, sourceEnd: 284.87, color: "cyan", layout: "操作 · 构建并启动面板" },
  { id: "v3-07", title: "让服务 24 小时运行并检查绿色状态", sourceStart: 284.87, sourceEnd: 383.37, color: "violet", layout: "验证 · 配置后台常驻" },
  { id: "v3-08", title: "申请第一个 Key 并检查健康状态", sourceStart: 383.37, sourceEnd: 442.48, color: "rose", layout: "操作 · 示范申请 Gemini API" },
  { id: "v3-09", title: "继续申请并验证第二个 API", sourceStart: 442.48, sourceEnd: 478.53, color: "amber", layout: "操作 · 第二个供应商" },
  { id: "v3-10", title: "创建 token、添加模型并接入面板", sourceStart: 478.53, sourceEnd: 560.87, color: "cyan", layout: "操作 · GitHub Models 接入" },
  { id: "v3-11", title: "说明其他免费渠道的申请入口", sourceStart: 560.87, sourceEnd: 609.56, color: "violet", layout: "步骤 · 补充供应商入口" },
  { id: "v3-12", title: "申请 NVIDIA Key 并确认调用成功", sourceStart: 609.56, sourceEnd: 680.44, color: "rose", layout: "验证 · NVIDIA API 验证" },
  { id: "v3-13", title: "其余平台按同样的申请、添加、检查流程处理", sourceStart: 680.44, sourceEnd: 878.37, color: "amber", layout: "步骤 · 其余供应商流程" },
  { id: "v3-14", title: "把多个模型汇聚、排序并测试调用", sourceStart: 878.37, sourceEnd: 989.75, color: "cyan", layout: "操作 · Fallback 排序" },
  { id: "v3-15", title: "选择稳定模型并准备基础链接", sourceStart: 989.75, sourceEnd: 1009.93, color: "violet", layout: "过渡 · 准备接入智能体" },
  { id: "v3-16", title: "把聚合 API 接到智能体并确认返回", sourceStart: 1009.93, sourceEnd: 1196.47, color: "rose", layout: "操作 · 接入智能体并验证" },
  { id: "v3-17", title: "关闭失败渠道、调整顺序并再次验证", sourceStart: 1196.47, sourceEnd: 1282.69, color: "amber", layout: "验证 · 排查失败并调整" },
  { id: "v3-18", title: "免费 API 适合学习测试，生产环境选择付费模型", sourceStart: 1282.69, sourceEnd: 1303.05, color: "cyan", layout: "CTA · 总结与下一步" },
];

const CANDIDATES: ShortCandidate[] = [
  {
    id: "tutorial_reference_v3",
    badge: "主线",
    title: "免费 AI 资源怎么选：连续完整教程",
    score: 0,
    label: "连贯版 · 21:43",
    duration: 1303.684,
    videoSrc: "/media/episode17-tutorial-reference-v3.mp4",
    subtitleSrc: "/media/episode17-tutorial-reference-v3.srt",
    planSrc: "/media/episode17-tutorial-reference-v3-plan.json",
    clips: REFERENCE_TUTORIAL_V3_CLIPS,
    ratioVideoSrc: {
      landscape: "/media/episode17-tutorial-reference-v3-16x9.mp4",
      vertical: "/media/episode17-tutorial-reference-v3.mp4",
    },
  },
  {
    id: "tutorial_reference_v2",
    badge: "新稿",
    title: "免费 AI 资源怎么选：参考节奏完整教程",
    score: 0,
    label: "参考配方 · 04:38",
    duration: 278.83,
    videoSrc: "/media/episode17-tutorial-reference-v2.mp4",
    subtitleSrc: "/media/episode17-tutorial-reference-v2.srt",
    planSrc: "/media/episode17-tutorial-reference-v2-plan.json",
    clips: REFERENCE_TUTORIAL_CLIPS,
    ratioVideoSrc: {
      landscape: "/media/episode17-tutorial-reference-v2-16x9.mp4",
      vertical: "/media/episode17-tutorial-reference-v2.mp4",
    },
  },
  {
    id: "tutorial_coherent_latest",
    badge: "新稿",
    title: "免费 AI 资源怎么选：从实测到自建中转站",
    score: 0,
    label: "完整教程 · 08:40",
    duration: 519.55,
    videoSrc: "/media/episode17-tutorial-coherent-latest.mp4",
    subtitleSrc: "/media/episode17-tutorial-coherent-latest.srt",
    planSrc: "/media/episode17-tutorial-coherent-latest-plan.json",
    clips: LATEST_TUTORIAL_CLIPS,
    ratioVideoSrc: {
      landscape: "/media/episode17-tutorial-coherent-latest-16x9.mp4",
      classic: "/media/episode17-tutorial-coherent-latest-4x3.mp4",
      square: "/media/episode17-tutorial-coherent-latest-1x1.mp4",
      vertical: "/media/episode17-tutorial-coherent-latest.mp4",
    },
  },
  {
    id: "ai_jian_koubo_soft",
    badge: "AI",
    title: "第17期 · AI剪口播清理导出（原顺序）",
    score: 0,
    label: "AI清理 · 20:10",
    duration: 1209.965,
    videoSrc: "/media/episode17-ai-jian-koubo-soft.mp4",
    subtitleSrc: "/media/episode17-ai-jian-koubo-soft.srt",
    planSrc: "/media/episode17-ai-jian-koubo-soft-plan.json",
    clips: AI_CUT_CLIPS,
  },
  {
    id: "tutorial_v1",
    badge: "教程",
    title: "16亿免费 API：从部署到验证的完整流程",
    score: 0,
    label: "教程闭环 · 175秒",
    duration: 174.5,
    videoSrc: "/media/episode17-tutorial-v1.mp4",
    subtitleSrc: "/media/episode17-tutorial-v1.srt",
    planSrc: "/media/episode17-tutorial-v1-plan.json",
    clips: TUTORIAL_CLIPS,
  },
  {
    id: "coherent_v2",
    badge: "主线",
    title: "16亿免费 API：从概览到实测",
    score: 0,
    label: "连续叙事",
    duration: 89.264,
    videoSrc: "/media/episode17-coherent-v2.mp4",
    subtitleSrc: "/media/episode17-coherent-v2.srt",
    planSrc: "/media/episode17-coherent-v2-plan.json",
    clips: COHERENT_CLIPS,
  },
  {
    id: "clip_02",
    badge: "02",
    title: "Google Gemini 一分钟申请进面板",
    score: 51.75,
    duration: 42.94,
    videoSrc: "/media/episode17-candidate-02.mp4",
    subtitleSrc: "/media/episode17-candidate-02.srt",
    planSrc: "/media/episode17-candidate-02-plan.json",
    clips: [
      { id: "gemini-key", title: "创建 API Key", sourceStart: 402.257, sourceEnd: 417.237, color: "amber", layout: "钩子 · 先看创建步骤" },
      { id: "gemini-panel", title: "粘贴到聚合面板", sourceStart: 421.097, sourceEnd: 435.417, color: "cyan", layout: "步骤 · 接入聚合面板" },
      { id: "gemini-health", title: "健康状态变绿", sourceStart: 438.817, sourceEnd: 445.887, color: "violet", layout: "结果 · 状态验证" },
      { id: "gemini-next", title: "继续申请第二个", sourceStart: 445.887, sourceEnd: 452.457, color: "rose", layout: "CTA · 继续扩展来源" },
    ],
  },
  {
    id: "clip_05",
    badge: "05",
    title: "高强度使用仍几乎零延迟",
    score: 58.15,
    duration: 32.544,
    videoSrc: "/media/episode17-candidate-05.mp4",
    subtitleSrc: "/media/episode17-candidate-05.srt",
    planSrc: "/media/episode17-candidate-05-plan.json",
    clips: [
      { id: "stress-scene", title: "高强度使用状态", sourceStart: 49.133, sourceEnd: 55.453, color: "cyan", layout: "场景 · 高强度使用" },
      { id: "stress-result", title: "16亿只用1%", sourceStart: 55.453, sourceEnd: 62.957, color: "violet", layout: "结果 · 额度对比" },
      { id: "stress-cloud", title: "不必本地跑模型", sourceStart: 74.797, sourceEnd: 80.557, color: "amber", layout: "对比 · 云端调用" },
      { id: "stress-proof", title: "请求秒回", sourceStart: 80.557, sourceEnd: 93.517, color: "rose", layout: "验证 · 稳定实测" },
    ],
  },
];

function parseTimecode(value: string) {
  const [hours, minutes, seconds] = value.replace(",", ".").split(":");
  return Number(hours) * 3600 + Number(minutes) * 60 + Number(seconds);
}

function parseSrt(source: string): SubtitleCue[] {
  return source
    .trim()
    .split(/\r?\n\s*\r?\n/)
    .map((block) => {
      const lines = block.split(/\r?\n/);
      const timing = lines[1]?.split(" --> ");
      if (!timing || timing.length !== 2) return null;
      return {
        id: Number(lines[0]),
        start: parseTimecode(timing[0]),
        end: parseTimecode(timing[1]),
        text: lines.slice(2).join(" ").trim(),
      };
    })
    .filter((cue): cue is SubtitleCue => Boolean(cue?.text));
}

function formatTime(seconds: number, compact = false) {
  const safe = Math.max(0, seconds || 0);
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const secs = Math.floor(safe % 60);
  const millis = Math.floor((safe % 1) * 10);
  if (compact) {
    return `${String(hours * 60 + minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${millis}`;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function buildSequence(clips: DraftClip[]): SequenceClip[] {
  let cursor = 0;
  return clips.map((clip) => {
    const duration = Math.max(0.5, clip.sourceEnd - clip.sourceStart);
    const item = {
      ...clip,
      duration,
      timelineStart: cursor,
      timelineEnd: cursor + duration,
    };
    cursor += duration;
    return item;
  });
}

export default function Home() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const timelineScrollRef = useRef<HTMLDivElement>(null);
  const subtitleListRef = useRef<HTMLDivElement>(null);
  const operationCounter = useRef(0);
  const [subtitles, setSubtitles] = useState<SubtitleCue[]>([]);
  const [candidateId, setCandidateId] = useState(CANDIDATES[0].id);
  const [clips, setClips] = useState<DraftClip[]>(CANDIDATES[0].clips);
  const [selectedClipId, setSelectedClipId] = useState(CANDIDATES[0].clips[0].id);
  const [currentSourceTime, setCurrentSourceTime] = useState(CANDIDATES[0].clips[0].sourceStart);
  const [currentSequenceTime, setCurrentSequenceTime] = useState(0);
  const [activeClipIndex, setActiveClipIndex] = useState<number | null>(0);
  const [sourceDuration, setSourceDuration] = useState(SOURCE_DURATION);
  const [playing, setPlaying] = useState(false);
  const [zoom, setZoom] = useState(21);
  const [canvasMode, setCanvasMode] = useState<CanvasMode>("landscape");
  const [mediaError, setMediaError] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [renderedOpen, setRenderedOpen] = useState(false);
  const [operationLog, setOperationLog] = useState<OperationEvent[]>([]);
  const undoStackRef = useRef<DraftSnapshot[]>([]);
  const redoStackRef = useRef<DraftSnapshot[]>([]);
  const [historyRevision, setHistoryRevision] = useState(0);

  useEffect(() => {
    const candidate = CANDIDATES.find((item) => item.id === candidateId) ?? CANDIDATES[0];
    fetch(candidate.subtitleSrc)
      .then((response) => response.text())
      .then((source) => setSubtitles(parseSrt(source)))
      .catch(() => setSubtitles([]));
  }, [candidateId]);

  useEffect(() => {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    const hydrate = () => {
    if (stored) {
      try {
        const parsed = JSON.parse(stored) as {
          candidateId?: string;
          clips?: DraftClip[];
          zoom?: number;
          canvasMode?: CanvasMode;
        };
        const storedCandidate = CANDIDATES.find((candidate) => candidate.id === parsed.candidateId);
        if (storedCandidate) {
          setCandidateId(storedCandidate.id);
          const storedClips = parsed.clips?.length ? parsed.clips : storedCandidate.clips;
          setClips(storedClips);
          setSelectedClipId(storedClips[0].id);
          setCurrentSourceTime(storedClips[0].sourceStart);
        }
        if (parsed.zoom) setZoom(parsed.zoom);
        if (parsed.canvasMode && CANVAS_OPTIONS.some((option) => option.id === parsed.canvasMode)) {
          setCanvasMode(parsed.canvasMode);
        }
      } catch {
        window.localStorage.removeItem(STORAGE_KEY);
      }
    }
    };
    const timer = window.setTimeout(hydrate, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const storedOperations = window.localStorage.getItem(OPERATION_LOG_KEY);
    const hydrate = () => {
      try {
        if (storedOperations) setOperationLog(JSON.parse(storedOperations) as OperationEvent[]);
      } catch {
        window.localStorage.removeItem(OPERATION_LOG_KEY);
      }
    };
    const timer = window.setTimeout(hydrate, 0);
    return () => window.clearTimeout(timer);
  }, []);

  const sequence = useMemo(() => buildSequence(clips), [clips]);
  const activeCandidate = CANDIDATES.find((candidate) => candidate.id === candidateId) ?? CANDIDATES[0];
  const activeCanvas = CANVAS_OPTIONS.find((option) => option.id === canvasMode) ?? CANVAS_OPTIONS[0];
  const activeVideoSrc = activeCandidate.ratioVideoSrc?.[canvasMode] ?? activeCandidate.videoSrc;
  const sequenceDuration = sequence.at(-1)?.timelineEnd ?? 0;
  const selectedClip = clips.find((clip) => clip.id === selectedClipId) ?? clips[0];
  const selectedIndex = clips.findIndex((clip) => clip.id === selectedClipId);
  const undoCount = undoStackRef.current.length;
  const redoCount = redoStackRef.current.length;

  const sequenceCues = useMemo<SequenceCue[]>(() => {
    return sequence.flatMap((clip) =>
      subtitles
        .filter((cue) => cue.end > clip.sourceStart && cue.start < clip.sourceEnd)
        .map((cue) => ({
          ...cue,
          clipId: clip.id,
          timelineStart: clip.timelineStart + Math.max(0, cue.start - clip.sourceStart),
          timelineEnd:
            clip.timelineStart + Math.min(clip.duration, cue.end - clip.sourceStart),
        })),
    );
  }, [sequence, subtitles]);

  const activeCue = useMemo(
    () => subtitles.find((cue) => currentSourceTime >= cue.start && currentSourceTime < cue.end),
    [currentSourceTime, subtitles],
  );

  const visibleSubtitles = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    if (!query) return subtitles;
    return subtitles.filter((cue) => cue.text.toLowerCase().includes(query));
  }, [searchQuery, subtitles]);

  useEffect(() => {
    if (!activeCue || !subtitleListRef.current || searchQuery) return;
    const element = subtitleListRef.current.querySelector<HTMLElement>(
      `[data-cue-id="${activeCue.id}"]`,
    );
    if (element) {
      subtitleListRef.current.scrollTo({
        top: element.offsetTop - subtitleListRef.current.clientHeight / 2 + element.offsetHeight / 2,
        behavior: "smooth",
      });
    }
  }, [activeCue, searchQuery]);

  const pxPerSecond = clamp(zoom, MIN_PX_PER_SECOND, MAX_PX_PER_SECOND);
  const timelineWidth = Math.max(1120, sequenceDuration * pxPerSecond + 40);
  const ticks = useMemo(
    () => Array.from({ length: Math.floor(sequenceDuration / 5) + 1 }, (_, index) => index * 5),
    [sequenceDuration],
  );

  function currentDraftSnapshot(): DraftSnapshot {
    return {
      candidateId,
      clips: clips.map((clip) => ({ ...clip })),
      canvasMode,
    };
  }

  function checkpointDraft() {
    undoStackRef.current = [...undoStackRef.current, currentDraftSnapshot()].slice(-80);
    redoStackRef.current = [];
    setHistoryRevision((value) => value + 1);
  }

  function restoreDraftSnapshot(snapshot: DraftSnapshot) {
    const nextCandidate = CANDIDATES.find((candidate) => candidate.id === snapshot.candidateId) ?? CANDIDATES[0];
    const nextClips = snapshot.clips.length ? snapshot.clips.map((clip) => ({ ...clip })) : nextCandidate.clips.map((clip) => ({ ...clip }));
    setCandidateId(nextCandidate.id);
    setClips(nextClips);
    setCanvasMode(snapshot.canvasMode);
    setSelectedClipId(nextClips[0]?.id ?? "");
    setCurrentSequenceTime(0);
    setActiveClipIndex(0);
    setCurrentSourceTime(nextClips[0]?.sourceStart ?? 0);
    setMediaError(false);
    if (videoRef.current) videoRef.current.currentTime = nextClips[0]?.sourceStart ?? 0;
    setHistoryRevision((value) => value + 1);
  }

  function undoDraft() {
    const previous = undoStackRef.current.pop();
    if (!previous) return;
    redoStackRef.current.push(currentDraftSnapshot());
    restoreDraftSnapshot(previous);
    recordOperation("undo", "撤销上一步剪辑操作");
  }

  function redoDraft() {
    const next = redoStackRef.current.pop();
    if (!next) return;
    undoStackRef.current.push(currentDraftSnapshot());
    restoreDraftSnapshot(next);
    recordOperation("redo", "恢复撤销的剪辑操作");
  }

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      const key = event.key.toLowerCase();
      const modifier = event.metaKey || event.ctrlKey;
      if (modifier && key === "z") {
        event.preventDefault();
        if (event.shiftKey) redoDraft();
        else undoDraft();
        return;
      }
      if (modifier && key === "y") {
        event.preventDefault();
        redoDraft();
        return;
      }
      if (event.code === "Space") {
        event.preventDefault();
        togglePlayback();
        return;
      }
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        seekSequence(currentSequenceTime - (event.shiftKey ? 1 : 0.25));
        return;
      }
      if (event.key === "ArrowRight") {
        event.preventDefault();
        seekSequence(currentSequenceTime + (event.shiftKey ? 1 : 0.25));
        return;
      }
      if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        deleteSelected();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [currentSequenceTime, selectedClipId, selectedIndex, clips.length, playing, sequenceDuration, historyRevision]);

  function recordOperation(type: string, details: string) {
    operationCounter.current += 1;
    const event: OperationEvent = {
      id: `op-${operationCounter.current}`,
      type,
      details,
      at: new Date().toISOString(),
    };
    setOperationLog((items) => {
      const next = [event, ...items].slice(0, 200);
      window.localStorage.setItem(OPERATION_LOG_KEY, JSON.stringify(next));
      return next;
    });
  }

  function selectCanvasMode(nextMode: CanvasMode) {
    if (nextMode === canvasMode) return;
    checkpointDraft();
    setCanvasMode(nextMode);
    recordOperation("ratio", CANVAS_OPTIONS.find((option) => option.id === nextMode)?.label ?? nextMode);
  }

  function openRenderPreview() {
    setRenderedOpen(true);
    recordOperation("export_preview", `${activeCandidate.title} · ${activeCanvas.shortLabel}`);
  }

  function seekSequence(seconds: number, autoPlay = false) {
    if (!sequence.length || !videoRef.current) return;
    const target = clamp(seconds, 0, Math.max(0, sequenceDuration - 0.01));
    const index = Math.max(
      0,
      sequence.findIndex((clip) => target >= clip.timelineStart && target < clip.timelineEnd),
    );
    const clip = sequence[index] ?? sequence[sequence.length - 1];
    const sourceTime = clip.sourceStart + (target - clip.timelineStart);
    setActiveClipIndex(index);
    setSelectedClipId(clip.id);
    setCurrentSequenceTime(target);
    setCurrentSourceTime(sourceTime);
    videoRef.current.currentTime = sourceTime;
    if (autoPlay) void videoRef.current.play();
  }

  function seekSource(seconds: number) {
    const target = clamp(seconds, 0, sourceDuration);
    setActiveClipIndex(null);
    setCurrentSourceTime(target);
    if (videoRef.current) videoRef.current.currentTime = target;
  }

  function togglePlayback() {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      if (currentSequenceTime >= sequenceDuration - 0.05) seekSequence(0, true);
      else seekSequence(currentSequenceTime, true);
    } else video.pause();
  }

  function handleVideoTimeUpdate() {
    const video = videoRef.current;
    if (!video) return;
    const sourceTime = video.currentTime;
    setCurrentSourceTime(sourceTime);
    if (activeClipIndex === null) return;
    const clip = sequence[activeClipIndex];
    if (!clip) return;
    if (sourceTime >= clip.sourceEnd - 0.04) {
      const next = sequence[activeClipIndex + 1];
      if (next) {
        setActiveClipIndex(activeClipIndex + 1);
        setSelectedClipId(next.id);
        setCurrentSequenceTime(next.timelineStart);
        video.currentTime = next.sourceStart;
      } else {
        video.pause();
        setCurrentSequenceTime(sequenceDuration);
      }
      return;
    }
    setCurrentSequenceTime(
      clamp(clip.timelineStart + sourceTime - clip.sourceStart, clip.timelineStart, clip.timelineEnd),
    );
  }

  function switchCandidate(nextId: string) {
    const nextCandidate = CANDIDATES.find((candidate) => candidate.id === nextId);
    if (!nextCandidate || nextCandidate.id === candidateId) return;
    checkpointDraft();
    const nextClips = nextCandidate.clips.map((clip) => ({ ...clip }));
    videoRef.current?.pause();
    setCandidateId(nextCandidate.id);
    setClips(nextClips);
    setSelectedClipId(nextClips[0].id);
    setCurrentSequenceTime(0);
    setCurrentSourceTime(nextClips[0].sourceStart);
    setActiveClipIndex(0);
    setMediaError(false);
    if (videoRef.current) videoRef.current.currentTime = nextClips[0].sourceStart;
    recordOperation("candidate", `${nextCandidate.badge} · ${nextCandidate.title}`);
  }

  function saveDraft() {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ candidateId, clips, zoom, canvasMode }));
    setSavedAt(new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }));
    recordOperation("save_draft", `${activeCandidate.title} · ${activeCanvas.shortLabel}`);
  }

  function resetDraft() {
    checkpointDraft();
    videoRef.current?.pause();
    setCandidateId(CANDIDATES[0].id);
    setClips(CANDIDATES[0].clips);
    setSelectedClipId(CANDIDATES[0].clips[0].id);
    setZoom(21);
    setCanvasMode("vertical");
    setCurrentSequenceTime(0);
    setActiveClipIndex(0);
    if (videoRef.current) videoRef.current.currentTime = CANDIDATES[0].clips[0].sourceStart;
    window.localStorage.removeItem(STORAGE_KEY);
    setSavedAt(null);
    recordOperation("reset_draft", "恢复默认 AI 初剪");
  }

  function updateClip(id: string, changes: Partial<DraftClip>) {
    setClips((items) => items.map((item) => (item.id === id ? { ...item, ...changes } : item)));
  }

  function moveClip(id: string, direction: -1 | 1) {
    checkpointDraft();
    setClips((items) => {
      const from = items.findIndex((item) => item.id === id);
      const to = clamp(from + direction, 0, items.length - 1);
      if (from === to) return items;
      const next = [...items];
      const [moved] = next.splice(from, 1);
      next.splice(to, 0, moved);
      return next;
    });
    videoRef.current?.pause();
    recordOperation("reorder", `${id} · ${direction < 0 ? "前移" : "后移"}`);
  }

  function deleteSelected() {
    if (!selectedClip || clips.length <= 1) return;
    checkpointDraft();
    const nextIndex = Math.max(0, selectedIndex - 1);
    const remaining = clips.filter((clip) => clip.id !== selectedClip.id);
    setClips(remaining);
    setSelectedClipId(remaining[nextIndex].id);
    setCurrentSequenceTime(0);
    setActiveClipIndex(0);
    if (videoRef.current) videoRef.current.currentTime = remaining[0].sourceStart;
    recordOperation("delete_clip", selectedClip.title);
  }

  function splitSelected() {
    if (!selectedClip) return;
    const splitAt = currentSourceTime;
    if (splitAt <= selectedClip.sourceStart + 0.7 || splitAt >= selectedClip.sourceEnd - 0.7) return;
    checkpointDraft();
    setClips((items) => {
      const index = items.findIndex((item) => item.id === selectedClip.id);
      const left = { ...selectedClip, id: `${selectedClip.id}-a-${Date.now()}`, sourceEnd: splitAt };
      const right = {
        ...selectedClip,
        id: `${selectedClip.id}-b-${Date.now()}`,
        title: `${selectedClip.title}（后段）`,
        sourceStart: splitAt,
      };
      const next = [...items];
      next.splice(index, 1, left, right);
      setSelectedClipId(right.id);
      return next;
    });
    recordOperation("split_clip", `${selectedClip.title} · ${formatTime(splitAt, true)}`);
  }

  function setBoundary(edge: "in" | "out") {
    if (!selectedClip) return;
    checkpointDraft();
    if (edge === "in" && currentSourceTime < selectedClip.sourceEnd - 0.5) {
      updateClip(selectedClip.id, { sourceStart: currentSourceTime });
    }
    if (edge === "out" && currentSourceTime > selectedClip.sourceStart + 0.5) {
      updateClip(selectedClip.id, { sourceEnd: currentSourceTime });
    }
    recordOperation("trim", `${selectedClip.title} · ${edge === "in" ? "入点" : "出点"}`);
  }

  function positionFromPointer(clientX: number) {
    const scroll = timelineScrollRef.current;
    if (!scroll) return currentSequenceTime;
    const bounds = scroll.getBoundingClientRect();
    return clamp((clientX - bounds.left + scroll.scrollLeft) / pxPerSecond, 0, sequenceDuration);
  }

  function handleRulerPointer(event: ReactMouseEvent<HTMLDivElement>) {
    seekSequence(positionFromPointer(event.clientX));
    const move = (moveEvent: MouseEvent) => seekSequence(positionFromPointer(moveEvent.clientX));
    const stop = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", stop);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
  }

  function handleReorderPointer(
    event: ReactMouseEvent<HTMLButtonElement>,
    clip: SequenceClip,
    fromIndex: number,
  ) {
    event.preventDefault();
    event.stopPropagation();
    const originX = event.clientX;
    let moved = false;
    const move = (moveEvent: MouseEvent) => {
      if (Math.abs(moveEvent.clientX - originX) > 5) moved = true;
    };
    const stop = (upEvent: MouseEvent) => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", stop);
      if (!moved) {
        seekSequence(clip.timelineStart);
        return;
      }
      checkpointDraft();
      const dropTime = positionFromPointer(upEvent.clientX);
      let targetIndex = sequence.findIndex(
        (item) => dropTime < item.timelineStart + item.duration / 2,
      );
      if (targetIndex < 0) targetIndex = sequence.length - 1;
      setClips((items) => {
        const next = [...items];
        const [dragged] = next.splice(fromIndex, 1);
        next.splice(targetIndex, 0, dragged);
        return next;
      });
      setSelectedClipId(clip.id);
      videoRef.current?.pause();
      recordOperation("drag_reorder", `${clip.title} · ${fromIndex + 1}→${targetIndex + 1}`);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
  }

  function handleTrimPointer(
    event: ReactMouseEvent<HTMLSpanElement>,
    clip: DraftClip,
    edge: "in" | "out",
  ) {
    event.preventDefault();
    event.stopPropagation();
    checkpointDraft();
    const originX = event.clientX;
    const originalStart = clip.sourceStart;
    const originalEnd = clip.sourceEnd;
    const move = (moveEvent: MouseEvent) => {
      const delta = (moveEvent.clientX - originX) / pxPerSecond;
      if (edge === "in") {
        updateClip(clip.id, {
          sourceStart: clamp(originalStart + delta, 0, originalEnd - 0.5),
        });
      } else {
        updateClip(clip.id, {
          sourceEnd: clamp(originalEnd + delta, originalStart + 0.5, sourceDuration),
        });
      }
    };
    const stop = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", stop);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
  }

  function seekSubtitle(cue: SubtitleCue) {
    const mapped = sequenceCues.find((item) => item.id === cue.id);
    if (mapped) seekSequence(mapped.timelineStart);
    else seekSource(cue.start);
  }

  return (
    <main className="editor-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <span className="brand-mark">E</span>
          <div>
            <strong>Eianun ReCut</strong>
            <span>第17期 · 片段裁切与重排</span>
          </div>
        </div>
        <div className="status-cluster">
          <span className="status-pill"><i /> 短片草稿 v3</span>
          <span className="asset-pill">{formatTime(sequenceDuration, true)}成片 · {activeCandidate.id === "tutorial_reference_v3" ? "连续完整教程" : activeCandidate.id === "tutorial_reference_v2" ? "参考配方完整版" : activeCandidate.id === "ai_jian_koubo_soft" ? "AI清理版" : activeCandidate.badge === "教程" ? "教程版" : activeCandidate.badge === "主线" ? "主线版" : `${activeCandidate.badge}号候选`} · {subtitles.length || 786}条字幕</span>
          <button className="render-button" onClick={openRenderPreview}>▶ 查看成片预览</button>
          <button className="ghost-button" onClick={resetDraft}>恢复AI初剪</button>
          <button className="primary-button" onClick={saveDraft}>保存草稿</button>
        </div>
      </header>

      <section className="workspace-grid">
        <aside className="assistant-panel panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">候选短片 · {activeCandidate.label ?? `${activeCandidate.score.toFixed(2)}分`}</span>
              <h2>{activeCandidate.title}</h2>
            </div>
            <span className="count-badge">{clips.length}段</span>
          </div>
          <div className="candidate-switcher" aria-label="候选短片">
            {CANDIDATES.map((candidate) => (
              <button
                key={candidate.id}
                className={`candidate-switch candidate-${candidate.id === "coherent_v2" ? "cyan" : candidate.id === "clip_02" ? "violet" : "amber"} ${candidate.id === candidateId ? "active" : ""}`}
                aria-label={`候选 ${candidate.badge} ${candidate.title} ${candidate.label ?? `${candidate.score.toFixed(2)}分`}`}
                onClick={() => switchCandidate(candidate.id)}
              >
                <span>{candidate.badge}</span>
                <strong>{formatTime(candidate.duration, true)}</strong>
                <small>{candidate.label ?? `${candidate.score.toFixed(0)}分`}</small>
              </button>
            ))}
          </div>
          <div className="duration-summary">
            <strong>{formatTime(sequenceDuration, true)}</strong>
            <span>{activeCandidate.id === "tutorial_reference_v3" ? "连续完整教程 · 18章可拖动 · 551个句子级画面段" : activeCandidate.id === "tutorial_reference_v2" ? "参考配方完整教程 · 15章可拖动" : activeCandidate.id === "tutorial_coherent_latest" ? "完整教程主线 · 章节可拖动" : activeCandidate.id === "ai_jian_koubo_soft" ? "AI清理版 · 原顺序 · 20:10" : activeCandidate.id === "tutorial_v1" ? "教程版 150–180 秒" : activeCandidate.id === "coherent_v2" ? "主线版 60–90 秒" : "目标 45–60 秒"}</span>
            <i style={{ width: `${Math.min(100, (sequenceDuration / 60) * 100)}%` }} />
          </div>
          <div className="sequence-list">
            {sequence.map((clip, index) => (
              <button
                className={`sequence-card candidate-${clip.color} ${selectedClipId === clip.id ? "active" : ""}`}
                key={clip.id}
                onClick={() => seekSequence(clip.timelineStart)}
              >
                <span className="candidate-index">{String(index + 1).padStart(2, "0")}</span>
                <span className="candidate-copy">
                  <strong>{clip.title}</strong>
                  <small>成片 {formatTime(clip.timelineStart, true)} · 源 {formatTime(clip.sourceStart, true)} · {clip.duration.toFixed(1)}秒</small>
                </span>
              </button>
            ))}
          </div>
          {selectedClip && (
            <div className="clip-inspector">
              <div className="inspector-title">
                <span>当前片段</span>
                <strong>{selectedClip.title}</strong>
              </div>
              <div className="boundary-grid">
                <button onClick={() => setBoundary("in")}><span>入点</span><strong>{formatTime(selectedClip.sourceStart, true)}</strong></button>
                <button onClick={() => setBoundary("out")}><span>出点</span><strong>{formatTime(selectedClip.sourceEnd, true)}</strong></button>
              </div>
              <div className="inspector-actions">
                <button disabled={selectedIndex <= 0} onClick={() => moveClip(selectedClip.id, -1)}>← 前移</button>
                <button disabled={selectedIndex >= clips.length - 1} onClick={() => moveClip(selectedClip.id, 1)}>后移 →</button>
                <button onClick={splitSelected}>在播放头拆分</button>
                <button className="danger" disabled={clips.length <= 1} onClick={deleteSelected}>删除</button>
              </div>
            </div>
          )}
        </aside>

        <section className="preview-panel panel">
          <div className="preview-toolbar">
            <div className="segmented-control ratio-control" aria-label="预览比例">
              {CANVAS_OPTIONS.map((option) => (
                <button
                  key={option.id}
                  className={canvasMode === option.id ? "active" : ""}
                  title={`${option.label} · ${option.description}`}
                  onClick={() => selectCanvasMode(option.id)}
                >
                  {option.shortLabel}
                </button>
              ))}
            </div>
            <span className="preview-label">{activeCanvas.label} · 源位置 {formatTime(currentSourceTime, true)}</span>
          </div>
          <div className={`video-stage ${canvasMode}`}>
            <div className="video-blur" aria-hidden="true" />
            <video
              ref={videoRef}
              src={activeVideoSrc}
              playsInline
              preload="metadata"
              onLoadedMetadata={(event) => {
                setSourceDuration(event.currentTarget.duration || SOURCE_DURATION);
                event.currentTarget.currentTime = clips[0]?.sourceStart ?? 0;
                setMediaError(false);
              }}
              onTimeUpdate={handleVideoTimeUpdate}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={() => setPlaying(false)}
              onError={() => setMediaError(true)}
            />
            {activeCue && !mediaError && <div className="preview-caption">{activeCue.text}</div>}
            <div className="sequence-chip">片段 {Math.max(1, (activeClipIndex ?? selectedIndex) + 1)} / {clips.length}</div>
            {mediaError && (
              <div className="media-error">
                <strong>代理视频暂时无法载入</strong>
                <span>时间线和校正字幕仍可操作。</span>
              </div>
            )}
          </div>
          <div className="transport">
            <button aria-label="后退1秒" onClick={() => seekSequence(currentSequenceTime - 1)}>−1</button>
            <button className="play-button" aria-label={playing ? "暂停短片" : "播放短片"} onClick={togglePlayback}>{playing ? "Ⅱ" : "▶"}</button>
            <button aria-label="前进1秒" onClick={() => seekSequence(currentSequenceTime + 1)}>+1</button>
            <span className="time-readout">{formatTime(currentSequenceTime)} <i>/</i> {formatTime(sequenceDuration)}</span>
            <input
              aria-label="短片进度"
              className="transport-range"
              type="range"
              min="0"
              max={sequenceDuration}
              step="0.05"
              value={Math.min(currentSequenceTime, sequenceDuration)}
              onChange={(event) => seekSequence(Number(event.target.value))}
            />
          </div>
        </section>

        <aside className="subtitle-panel panel">
          <div className="panel-heading subtitle-heading">
            <div>
              <span className="eyebrow">校正版转录</span>
              <h2>extracted_subtitles.fixed</h2>
            </div>
            <span className="count-badge">{subtitles.length || "…"}</span>
          </div>
          <div className="subtitle-search">
            <span>⌕</span>
            <input
              aria-label="搜索字幕"
              placeholder="搜索 API、GitHub、Token…"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
            />
          </div>
          <div className="subtitle-success">
            <span>✓</span>
            <p>已切换校正版：786条、无重叠、关键技术词明显修正。</p>
          </div>
          <div className="subtitle-list" ref={subtitleListRef}>
            {visibleSubtitles.map((cue) => (
              <button
                key={cue.id}
                data-cue-id={cue.id}
                className={activeCue?.id === cue.id ? "active" : ""}
                onClick={() => seekSubtitle(cue)}
              >
                <time>{formatTime(cue.start, true)}</time>
                <span>{cue.text}</span>
              </button>
            ))}
          </div>
        </aside>
      </section>

      <section className="timeline-panel panel">
        <div className="timeline-toolbar">
          <div className="timeline-title">
            <strong>短片时间线</strong>
            <span>拖动V1片段重排 · 拖动片段两端裁切 · 标尺按成片时间显示</span>
          </div>
          <div className="timeline-actions">
            <div className="history-actions" aria-label="编辑历史">
              <button disabled={!undoCount} title="撤销（⌘/Ctrl+Z）" onClick={undoDraft}>↶ 撤销{undoCount ? ` ${undoCount}` : ""}</button>
              <button disabled={!redoCount} title="重做（⌘/Ctrl+Shift+Z）" onClick={redoDraft}>↷ 重做{redoCount ? ` ${redoCount}` : ""}</button>
            </div>
            <label>
              <span>−</span>
              <input
                aria-label="时间线缩放"
                type="range"
                min={MIN_PX_PER_SECOND}
                max={MAX_PX_PER_SECOND}
                step="1"
                value={zoom}
                onChange={(event) => setZoom(Number(event.target.value))}
              />
              <span>＋</span>
            </label>
          </div>
        </div>
        <div className="timeline-body">
          <div className="track-labels" aria-hidden="true">
            <div className="ruler-spacer">轨道</div>
            <div><b>V1</b><span>短片编排</span></div>
            <div><b>V2</b><span>画面策略</span></div>
            <div><b>S1</b><span>校正字幕</span></div>
            <div><b>A1</b><span>同步原声</span></div>
          </div>
          <div className="timeline-scroll" ref={timelineScrollRef}>
            <div className="timeline-content" style={{ width: timelineWidth }}>
              <div className="time-ruler" onMouseDown={handleRulerPointer}>
                {ticks.map((tick) => (
                  <span key={tick} style={{ left: tick * pxPerSecond }}>
                    <i />{formatTime(tick, true)}
                  </span>
                ))}
              </div>
              <div className="track-row edit-track">
                {sequence.map((clip, index) => (
                  <button
                    key={clip.id}
                    className={`timeline-clip clip-${clip.color} ${selectedClipId === clip.id ? "selected" : ""}`}
                    style={{
                      left: clip.timelineStart * pxPerSecond,
                      width: Math.max(52, clip.duration * pxPerSecond),
                    }}
                    onMouseDown={(event) => handleReorderPointer(event, clip, index)}
                  >
                    <span className="trim-handle trim-in" onMouseDown={(event) => handleTrimPointer(event, clip, "in")} />
                    <strong>{index + 1}. {clip.title}</strong>
                    <small>源 {formatTime(clip.sourceStart, true)}–{formatTime(clip.sourceEnd, true)}</small>
                    <span className="trim-handle trim-out" onMouseDown={(event) => handleTrimPointer(event, clip, "out")} />
                  </button>
                ))}
              </div>
              <div className="track-row strategy-track">
                {sequence.map((clip) => (
                  <button
                    key={clip.id}
                    className={`strategy-clip strategy-${clip.color}`}
                    style={{ left: clip.timelineStart * pxPerSecond, width: clip.duration * pxPerSecond }}
                    onClick={() => seekSequence(clip.timelineStart)}
                  >
                    {clip.layout}
                  </button>
                ))}
              </div>
              <div className="track-row subtitle-track sequence-subtitles">
                {sequenceCues.map((cue) => (
                  <button
                    key={`${cue.clipId}-${cue.id}`}
                    title={cue.text}
                    className={activeCue?.id === cue.id ? "active" : ""}
                    style={{
                      left: cue.timelineStart * pxPerSecond,
                      width: Math.max(3, (cue.timelineEnd - cue.timelineStart) * pxPerSecond),
                    }}
                    onClick={() => seekSequence(cue.timelineStart)}
                  />
                ))}
              </div>
              <div className="track-row audio-track">
                {sequence.map((clip, clipIndex) => (
                  <button
                    key={clip.id}
                    className="sequence-audio"
                    style={{ left: clip.timelineStart * pxPerSecond, width: clip.duration * pxPerSecond }}
                    onClick={() => seekSequence(clip.timelineStart)}
                  >
                    {Array.from({ length: Math.max(6, Math.round(clip.duration * 2)) }, (_, index) => (
                      <i key={index} style={{ height: `${18 + (((index + clipIndex * 5) * 37) % 56)}%` }} />
                    ))}
                  </button>
                ))}
              </div>
              <div className="playhead" style={{ left: currentSequenceTime * pxPerSecond }}>
                <span />
              </div>
            </div>
          </div>
        </div>
      </section>

      {renderedOpen && (
        <div className="render-modal" role="dialog" aria-modal="true" aria-label="已渲染短视频预览">
          <button className="render-backdrop" aria-label="关闭成片预览" onClick={() => setRenderedOpen(false)} />
          <div className="render-dialog">
            <div className="render-dialog-header">
              <div>
                <span className="eyebrow">{activeCanvas.dimensions} · {formatTime(activeCandidate.duration, true)}</span>
                <strong>第17期 · {activeCandidate.title}</strong>
              </div>
              <button aria-label="关闭" onClick={() => setRenderedOpen(false)}>×</button>
            </div>
            <video src={activeVideoSrc} controls playsInline preload="metadata" />
            <div className="render-review-callout">
              <span>先在播放器检查主旨、画面连续性和教程完整度；文字反馈请直接发给 Codex。</span>
              <button onClick={() => setRenderedOpen(false)}>返回编辑器</button>
            </div>
            <div className="render-dialog-footer">
              <span>{clips.length}段重排 · 校正版字幕 · 可继续编辑</span>
              <div>
                <a href={activeCandidate.subtitleSrc} download>字幕 SRT</a>
                <a href={activeCandidate.planSrc} download>剪辑计划 JSON</a>
              </div>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
