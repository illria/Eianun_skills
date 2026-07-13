let state = {
  episodes: [],
  episode: null,
  data: null,
  clipId: null,
  styles: [],
};

const $ = (sel) => document.querySelector(sel);

function setStatus(msg, isError = false) {
  const el = $("#statusBar");
  el.textContent = msg;
  el.style.color = isError ? "var(--bad)" : "var(--muted)";
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (!res.ok) throw new Error(data.detail || data.message || res.statusText || "request failed");
  return data;
}

async function loadEpisodes() {
  const data = await api("/api/episodes");
  state.episodes = data.items || [];
  const sel = $("#episodeSelect");
  sel.innerHTML = "";
  if (!state.episodes.length) {
    sel.innerHTML = `<option value="">暂无输出，请先跑流水线</option>`;
    return;
  }
  for (const ep of state.episodes) {
    const opt = document.createElement("option");
    opt.value = ep.name;
    opt.textContent = `${ep.name} (${ep.clip_count})`;
    sel.appendChild(opt);
  }
  if (!state.episode) state.episode = state.episodes[0].name;
  sel.value = state.episode;
}

async function loadEpisode(name) {
  state.episode = name;
  setStatus(`加载 ${name}...`);
  state.data = await api(`/api/episodes/${encodeURIComponent(name)}`);
  state.styles = state.data.styles || [];
  const m = state.data.manifest || {};
  $("#episodeMeta").innerHTML = `
    <div>候选：<b>${(state.data.clips || []).length}</b></div>
    <div>源片：${(m.source_video || "").split("/").pop() || "-"}</div>
    <div>字幕：${(m.source_srt || "").split("/").pop() || "-"}</div>
  `;
  renderClipList();
  if (state.clipId) {
    const still = (state.data.clips || []).find((c) => c.id === state.clipId);
    if (still) await selectClip(state.clipId);
    else {
      state.clipId = null;
      $("#detail").innerHTML = `<div class="empty">选择左侧候选开始审核</div>`;
    }
  }
  setStatus(`已加载 ${name}`);
}

function markBadge(mark, status) {
  const m = mark || "none";
  const label = m === "keep" ? "保留" : m === "delete" ? "删除" : m === "regenerate" ? "重生成" : (status || "待审");
  return `<span class="badge ${m}">${label}</span>`;
}

function renderClipList() {
  const root = $("#clipList");
  const clips = state.data?.clips || [];
  if (!clips.length) {
    root.innerHTML = `<div class="empty">无候选</div>`;
    return;
  }
  root.innerHTML = clips.map((c) => `
    <div class="card ${c.id === state.clipId ? "active" : ""}" data-id="${c.id}">
      <h3>${escapeHtml(c.title || c.id)}</h3>
      <div class="row"><span>${c.id}</span>${markBadge(c.mark, c.status)}</div>
      <div class="row"><span>分 ${c.score ?? "-"}</span><span>${Number(c.duration || 0).toFixed(1)}s</span></div>
      <div class="row"><span>${escapeHtml(c.hook_type || "")}</span><span>${escapeHtml(c.style_id || "-")}</span></div>
    </div>
  `).join("");
  root.querySelectorAll(".card").forEach((el) => {
    el.addEventListener("click", () => selectClip(el.dataset.id));
  });
}

async function selectClip(clipId) {
  state.clipId = clipId;
  renderClipList();
  setStatus(`加载 ${clipId}...`);
  const clip = await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clipId)}`);
  const styles = await api("/api/styles");
  renderDetail(clip, styles.items || []);
  setStatus(`${clipId} 就绪`);
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
}

function renderDetail(clip, styles) {
  const segs = clip.segments || [];
  const styleOpts = styles.map((s) =>
    `<option value="${s.id}" ${s.id === clip.style_id ? "selected" : ""}>${s.name} (${s.id})</option>`
  ).join("");
  $("#detail").innerHTML = `
    <div class="detail-grid">
      <div>
        <div class="player-wrap">
          <video id="player" controls playsinline src="${clip.paths.preview}?t=${Date.now()}"></video>
        </div>
        ${clip.files.cover ? `<img src="${clip.paths.cover}?t=${Date.now()}" alt="cover" style="width:100%;margin-top:12px;border-radius:12px;border:1px solid var(--border)" />` : ""}
      </div>
      <div class="panel">
        <h2>${escapeHtml(clip.title)}</h2>
        <div class="kv">
          <span>ID</span><div>${clip.id}</div>
          <span>分数</span><div>${clip.score ?? "-"}</div>
          <span>时长</span><div>${Number(clip.duration || 0).toFixed(2)}s</div>
          <span>钩子</span><div>${escapeHtml(clip.hook_type || "")}</div>
          <span>状态</span><div>${markBadge(clip.mark, clip.status)}</div>
        </div>

        <div class="actions">
          <button class="btn good" data-act="keep">保留</button>
          <button class="btn bad" data-act="delete">删除</button>
          <button class="btn warn" data-act="regenerate">标记重生成</button>
          <button class="btn primary" data-act="rerender">按当前计划重渲染</button>
        </div>

        <h4>标题</h4>
        <div class="actions">
          <input id="titleInput" style="flex:1" value="${escapeHtml(clip.title || "")}" />
          <button class="btn" data-act="saveTitle">保存标题</button>
        </div>

        <h4>字幕样式包</h4>
        <div class="actions">
          <select id="styleSelect" style="flex:1">${styleOpts}</select>
          <button class="btn" data-act="saveStyle">应用样式</button>
        </div>

        <h4>入选理由</h4>
        <ul class="reasons">${(clip.reasons || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("") || "<li>无</li>"}</ul>
        <h4>风险提示</h4>
        <ul class="risks">${(clip.risks || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("") || "<li>无明显风险</li>"}</ul>

        <h4>片段顺序（可上移/下移/删段）</h4>
        <div class="list" id="segList">
          ${segs.map((s, i) => `
            <div class="seg" data-i="${i}">
              <div>${i + 1}</div>
              <div>
                <div class="t">${escapeHtml(s.role || "")} · ${escapeHtml(s.title || "")}</div>
                <div class="s">源 ${Number(s.source_start).toFixed(2)} → ${Number(s.source_end).toFixed(2)} · 时线 ${Number(s.timeline_start).toFixed(2)}–${Number(s.timeline_end).toFixed(2)}</div>
              </div>
              <div class="actions" style="margin:0">
                <button class="btn ghost" data-seg="up" data-i="${i}" title="上移">↑</button>
                <button class="btn ghost" data-seg="down" data-i="${i}" title="下移">↓</button>
                <button class="btn bad" data-seg="del" data-i="${i}" title="删除段">删</button>
              </div>
            </div>
          `).join("")}
        </div>

        <h4>微调入点/出点（秒）</h4>
        <div class="actions">
          <input id="trimIndex" type="number" min="0" value="0" style="width:70px" title="段序号从0开始" />
          <input id="trimStart" type="number" step="0.1" placeholder="source_start" style="width:120px" />
          <input id="trimEnd" type="number" step="0.1" placeholder="source_end" style="width:120px" />
          <button class="btn" data-act="trim">应用裁切</button>
        </div>

        <h4>发布文案</h4>
        <pre class="publish">${escapeHtml(clip.publish_md || "")}</pre>

        <h4>备注</h4>
        <textarea id="notesInput" rows="3" style="width:100%">${escapeHtml(clip.notes || "")}</textarea>
      </div>
    </div>
  `;

  $("#detail").querySelectorAll("[data-act]").forEach((btn) => {
    btn.addEventListener("click", () => onAction(btn.dataset.act, clip));
  });
  $("#detail").querySelectorAll("[data-seg]").forEach((btn) => {
    btn.addEventListener("click", () => onSeg(btn.dataset.seg, Number(btn.dataset.i), clip));
  });
}

async function onAction(act, clip) {
  try {
    if (act === "keep" || act === "delete" || act === "regenerate") {
      const notes = $("#notesInput")?.value || "";
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/mark`, {
        method: "POST",
        body: JSON.stringify({ mark: act, notes }),
      });
      await loadEpisode(state.episode);
      await selectClip(clip.id);
      setStatus(`${clip.id} → ${act}`);
    } else if (act === "saveTitle") {
      const title = $("#titleInput").value.trim();
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/title`, {
        method: "POST",
        body: JSON.stringify({ title }),
      });
      await loadEpisode(state.episode);
      await selectClip(clip.id);
    } else if (act === "saveStyle") {
      const style_id = $("#styleSelect").value;
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/style`, {
        method: "POST",
        body: JSON.stringify({ style_id }),
      });
      await loadEpisode(state.episode);
      await selectClip(clip.id);
      setStatus(`样式 → ${style_id}`);
    } else if (act === "trim") {
      const index = Number($("#trimIndex").value);
      const source_start = $("#trimStart").value === "" ? null : Number($("#trimStart").value);
      const source_end = $("#trimEnd").value === "" ? null : Number($("#trimEnd").value);
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/trim`, {
        method: "POST",
        body: JSON.stringify({ index, source_start, source_end }),
      });
      await loadEpisode(state.episode);
      await selectClip(clip.id);
      setStatus("已裁切，记得重渲染");
    } else if (act === "rerender") {
      setStatus("重渲染中（可能需1–3分钟）...");
      $("#detail").querySelector('[data-act="rerender"]').disabled = true;
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/rerender`, {
        method: "POST",
        body: JSON.stringify({ burn_subtitles: true, style_id: $("#styleSelect")?.value || null }),
      });
      await loadEpisode(state.episode);
      await selectClip(clip.id);
      setStatus(`${clip.id} 重渲染完成`);
    }
  } catch (e) {
    console.error(e);
    setStatus(String(e.message || e), true);
  }
}

async function onSeg(act, index, clip) {
  try {
    const n = (clip.segments || []).length;
    if (act === "up" || act === "down") {
      if (act === "up" && index === 0) return;
      if (act === "down" && index >= n - 1) return;
      const order = [...Array(n).keys()];
      const j = act === "up" ? index - 1 : index + 1;
      [order[index], order[j]] = [order[j], order[index]];
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/reorder`, {
        method: "POST",
        body: JSON.stringify({ order }),
      });
    } else if (act === "del") {
      if (!confirm(`删除第 ${index + 1} 段？`)) return;
      await api(`/api/episodes/${encodeURIComponent(state.episode)}/clips/${encodeURIComponent(clip.id)}/delete-segment?index=${index}`, {
        method: "POST",
      });
    }
    await loadEpisode(state.episode);
    await selectClip(clip.id);
    setStatus("片段已更新，记得重渲染");
  } catch (e) {
    setStatus(String(e.message || e), true);
  }
}

async function finalize() {
  if (!state.episode) return;
  if (!confirm("将按「保留」标记导出 final/（若无保留标记则导出全部未删除项）。继续？")) return;
  try {
    setStatus("导出 final/ 中...");
    $("#btnFinalize").disabled = true;
    const res = await api(`/api/episodes/${encodeURIComponent(state.episode)}/finalize`, {
      method: "POST",
      body: JSON.stringify({ only_kept: true, burn_subtitles: true, handoff: true }),
    });
    setStatus(`导出完成：${res.count} 条 → outputs/${state.episode}/final/`);
    alert(`导出完成 ${res.count} 条\n目录：outputs/${state.episode}/final/`);
  } catch (e) {
    setStatus(String(e.message || e), true);
  } finally {
    $("#btnFinalize").disabled = false;
  }
}

async function boot() {
  try {
    await loadEpisodes();
    $("#episodeSelect").addEventListener("change", (e) => loadEpisode(e.target.value));
    $("#btnRefresh").addEventListener("click", async () => {
      await loadEpisodes();
      if (state.episode) await loadEpisode(state.episode);
    });
    $("#btnFinalize").addEventListener("click", finalize);
    if (state.episode) await loadEpisode(state.episode);
    const health = await api("/api/health");
    setStatus(`服务正常 · 样式 ${health.styles.join(", ")}`);
  } catch (e) {
    setStatus(String(e.message || e), true);
  }
}

boot();
