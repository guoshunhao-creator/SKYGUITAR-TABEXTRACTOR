"use strict";

const $ = (sel) => document.querySelector(sel);
const state = {
  tab: "channel",
  // 每个标签页各自的搜索内容与列表滚动位置
  searches: { channel: "", videos: "", scores: "", pairs: "" },
  scrolls: { channel: 0, videos: 0, scores: 0, pairs: 0 },
  restoreScroll: null,
  channel: null, // /api/channel 的结果
  videos: [], // 我的视频（已下载）
  scores: [], // 我的曲谱（已保存的 PDF）
  pairs: [], // 已连接的“视频 + 曲谱”
  currentScore: null,
  currentPair: null, // “视频+曲谱”里当前打开的曲谱 id
  current: null, // 当前视频 id
  detail: null, // /api/videos/{id} 的结果
  excluded: new Set(), // 当前视频被排除的谱面
  pollTimer: null,
  channelTimer: null,
  lastJobState: null,
};

// ------------------------------------------------------------ 工具

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch (_) { /* 非 JSON */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json();
}

function fmtDuration(sec) {
  if (!sec && sec !== 0) return "";
  sec = Math.round(sec);
  const m = Math.floor(sec / 60);
  const s = String(sec % 60).padStart(2, "0");
  return `${m}:${s}`;
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children) node.append(c);
  return node;
}

function excludedKey(id) {
  return `gte-excluded-${id}`;
}

// 排除状态与一次提取结果绑定：重新提取或去重算法更新后，回到自动去重的建议
function excludedSig(d) {
  const auto = d.sheet_auto;
  return `${d.extract ? d.extract.at : 0}|${auto ? auto.version : 0}|${d.sheets.length}`;
}
function autoExcluded(d) {
  return new Set(Object.keys((d.sheet_auto && d.sheet_auto.excluded) || {}).filter((n) => d.sheets.includes(n)));
}
function loadExcluded(d) {
  const sig = excludedSig(d);
  if (state.excludedSig === sig) return;
  state.excludedSig = sig;
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(excludedKey(d.id)) || "null"); } catch (_) { /* 忽略损坏的记录 */ }
  state.excluded = saved && saved.sig === sig ? new Set(saved.excluded) : autoExcluded(d);
}
function saveExcluded() {
  localStorage.setItem(excludedKey(state.current), JSON.stringify({ sig: state.excludedSig, excluded: [...state.excluded] }));
}

function renderJob(box, job) {
  if (!job) {
    box.classList.add("hidden");
    return;
  }
  const names = { download: "下载视频", extract: "提取谱面", pdf: "生成 PDF", refresh: "刷新频道列表" };
  const stateText = { running: "进行中", done: "完成", error: "失败" }[job.state] || job.state;
  box.className = `job ${job.state}`;
  box.innerHTML = "";
  box.append(el("div", { text: `${names[job.step] || job.step}：${stateText} — ${job.message || ""}` }));
  if (job.state === "running") {
    const bar = el("div", { class: "bar" }, [el("div")]);
    bar.firstChild.style.width = `${Math.round((job.progress || 0) * 100)}%`;
    box.append(bar);
  }
  if (job.log && job.log.length > 1) {
    box.append(el("pre", { text: job.log.join("\n") }));
  }
}

// ------------------------------------------------------------ 左侧列表

async function loadChannel() {
  state.channel = await api("/api/channel");
  const ch = state.channel;
  if (state.tab !== "channel") return;
  $("#channel-info").textContent = ch.fetched_at
    ? `${ch.channel || "频道"} · ${ch.videos.length} 首 · ${new Date(ch.fetched_at * 1000).toLocaleDateString()} 更新`
    : "尚未读取频道列表";
  renderJob($("#channel-job"), ch.job && (ch.job.state !== "done" || Date.now() / 1000 - ch.job.finished < 5) ? ch.job : null);
  clearTimeout(state.channelTimer);
  if (ch.job && ch.job.state === "running") {
    state.channelWasRunning = true;
    state.channelTimer = setTimeout(loadChannel, 1500);
  } else if (state.channelWasRunning) {
    // 刷新刚结束：再取一次以显示完成提示，几秒后提示自动消失
    state.channelWasRunning = false;
    state.channelTimer = setTimeout(loadChannel, 6000);
  }
  renderList();
}

async function loadVideos() {
  const r = await api("/api/downloads");
  state.videos = r.videos;
  if (state.tab === "videos") setSideInfo(`${r.videos.length} 个视频 · ${baseName(r.video_dir)}`, `保存在 ${r.video_dir}`);
  renderList();
}

async function loadScores() {
  const r = await api("/api/scores");
  state.scores = r.scores;
  if (state.tab === "scores") setSideInfo(`${r.scores.length} 份曲谱 · ${baseName(r.score_dir)}`, `保存在 ${r.score_dir}`);
  renderList();
}

function reloadCurrentTab() {
  if (state.tab === "videos") return loadVideos();
  if (state.tab === "scores") return loadScores();
  if (state.tab === "pairs") return loadPairs();
  return loadChannel();
}

function statusTags(st) {
  const tags = [];
  if (!st) return tags;
  if (st.pdf) tags.push(el("span", { class: "tag ok", text: "PDF 已生成" }));
  else if (st.sheets) tags.push(el("span", { class: "tag ok", text: `已提取 ${st.sheets} 行` }));
  else if (st.downloaded) tags.push(el("span", { class: "tag", text: "已下载" }));
  return tags;
}

// ------------------------------------------------------------ 排序（我的视频 / 我的曲谱 / 视频+曲谱，各自记住）

const SORT_TIME_LABEL = { videos: "下载时间", scores: "生成时间", pairs: "生成时间" };
const SORT_FIELDS = {
  videos: { time: (v) => v.downloaded_at || 0, title: (v) => v.title || v.id, views: (v) => v.views || 0 },
  scores: { time: (s) => s.saved_at || 0, title: (s) => s.title || s.id, views: (s) => s.views || 0 },
  pairs: { time: (p) => p.score.saved_at || 0, title: (p) => p.score.title || p.score.id, views: (p) => p.views || 0 },
};
const SORT_DEFAULT_DESC = { time: true, title: false, views: true }; // 时间新→旧，标题 A→Z，热度多→少
const titleCollator = new Intl.Collator("zh-CN", { numeric: true, sensitivity: "base" });

function sortLabel(tab, key) {
  return { time: SORT_TIME_LABEL[tab], title: "标题", views: "查看热度" }[key];
}
function sortArrow(key, desc) {
  if (key === "title") return desc ? "Z→A" : "A→Z";
  if (key === "views") return desc ? "多→少" : "少→多";
  return desc ? "新→旧" : "旧→新";
}
function readSortPrefs() {
  try { return JSON.parse(localStorage.getItem("gte-sort") || "{}"); } catch (_) { return {}; }
}
function sortPref(tab) {
  const p = readSortPrefs()[tab];
  return p && SORT_FIELDS[tab] && SORT_FIELDS[tab][p.key] ? p : { key: "time", desc: true };
}
function setSortPref(tab, pref) {
  const all = readSortPrefs();
  all[tab] = pref;
  localStorage.setItem("gte-sort", JSON.stringify(all));
}
function sortItems(tab, items) {
  const fields = SORT_FIELDS[tab];
  if (!fields) return items; // 频道曲目保持频道的发布顺序
  const { key, desc } = sortPref(tab);
  const get = fields[key];
  const byTitle = (a, b) => titleCollator.compare(fields.title(a), fields.title(b));
  const cmp = key === "title" ? byTitle : (a, b) => get(a) - get(b);
  return [...items].sort((a, b) => {
    const r = desc ? -cmp(a, b) : cmp(a, b);
    return r || byTitle(a, b); // 次数相同时按标题
  });
}
function renderSortBar() {
  const fields = SORT_FIELDS[state.tab];
  $("#sort-bar").classList.toggle("hidden", !fields);
  if (!fields) { closeSortMenu(); return; }
  const { key, desc } = sortPref(state.tab);
  $("#sort-btn").textContent = `排序：${sortLabel(state.tab, key)} ${sortArrow(key, desc)} ▾`;
}
function openSortMenu() {
  const menu = $("#sort-menu");
  const { key, desc } = sortPref(state.tab);
  menu.innerHTML = "";
  for (const k of ["time", "title", "views"]) {
    const on = k === key;
    const hint = k === "views" ? "（我打开的次数）" : "";
    menu.append(el("button", {
      role: "menuitemradio", "aria-checked": String(on), class: on ? "on" : "",
      // 选当前方式：反转方向；换一种方式：用它的默认方向
      onclick: () => pickSort({ key: k, desc: on ? !desc : SORT_DEFAULT_DESC[k] }),
    }, [
      el("span", { class: "ck", text: on ? "✓" : "" }),
      el("span", { text: `按${sortLabel(state.tab, k)}${hint}` }),
      el("span", { class: "dir", text: on ? sortArrow(k, desc) : "" }),
    ]));
  }
  menu.append(el("hr"));
  menu.append(el("button", { role: "menuitem", onclick: () => pickSort({ key, desc: !desc }) }, [
    el("span", { class: "ck", text: "⇅" }),
    el("span", { text: `反转顺序（改为 ${sortArrow(key, !desc)}）` }),
  ]));
  menu.classList.remove("hidden");
}
function closeSortMenu() {
  $("#sort-menu").classList.add("hidden");
}
function pickSort(pref) {
  setSortPref(state.tab, pref);
  closeSortMenu();
  renderList();
}
$("#sort-btn").addEventListener("click", (e) => {
  e.stopPropagation();
  if ($("#sort-menu").classList.contains("hidden")) openSortMenu();
  else closeSortMenu();
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#sort-bar")) closeSortMenu();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSortMenu(); });

// 在列表里打开一次，记一次“查看热度”（只在本机统计）
function countView(kind, id) {
  const list = { video: state.videos, score: state.scores, pair: state.pairs }[kind] || [];
  const item = list.find((x) => (kind === "pair" ? x.score.id : x.id) === id);
  if (item) item.views = (item.views || 0) + 1;
  api(`/api/views/${kind}/${encodeURIComponent(id)}`, { method: "POST" }).catch(() => { /* 统计失败不影响使用 */ });
}

function renderList() {
  renderSortBar();
  const q = (state.searches[state.tab] || "").trim().toLowerCase();
  const items = { channel: state.channel ? state.channel.videos : [], videos: state.videos, scores: state.scores, pairs: state.pairs }[state.tab];
  const words = q.split(/\s+/).filter(Boolean);
  const filtered = sortItems(state.tab, items.filter((v) => words.every((w) => (v.title || "").toLowerCase().includes(w))));
  const list = $("#video-list");
  // 重建列表前记下滚动位置；切换标签页时改用该标签页上次的位置
  const scrollTo = state.restoreScroll ?? list.scrollTop;
  state.restoreScroll = null;
  list.innerHTML = "";
  requestAnimationFrame(() => { list.scrollTop = scrollTo; });
  if (!filtered.length) {
    const empty = {
      channel: "点“刷新频道列表”读取曲目",
      videos: "还没有下载过视频",
      scores: "还没有保存曲谱：生成 PDF 后点“保存到我的曲谱”",
      pairs: "还没有连接的视频和曲谱：在“我的曲谱”或“我的视频”里点“连接”",
    };
    list.append(el("li", { class: "muted", text: items.length ? "没有匹配的曲目" : empty[state.tab] }));
    return;
  }
  if (state.tab === "pairs") {
    renderPairItems(filtered, list);
    return;
  }
  if (state.tab === "scores") {
    for (const sc of filtered) {
      const li = el("li", { onclick: () => { countView("score", sc.id); showScore(sc.id); } }, [
        el("img", { src: sc.thumbnail || `https://i.ytimg.com/vi/${sc.id}/mqdefault.jpg`, loading: "lazy", alt: "" }),
        el("div", {}, [
          el("div", { class: "t", text: sc.title }),
          el("div", { class: "m" }, [
            el("span", { text: sc.pages ? `${sc.pages} 页` : "" }),
            el("span", { text: new Date(sc.saved_at * 1000).toLocaleDateString() }),
          ]),
        ]),
      ]);
      if (sc.id === state.currentScore) li.classList.add("active");
      list.append(li);
    }
    return;
  }
  for (const v of filtered.slice(0, 500)) {
    const li = el("li", { onclick: () => { if (state.tab === "videos") countView("video", v.id); selectVideo(v.id); } }, [
      el("img", { src: v.thumbnail || `https://i.ytimg.com/vi/${v.id}/mqdefault.jpg`, loading: "lazy", alt: "" }),
      el("div", {}, [
        el("div", { class: "t", text: v.title || v.id }),
        el("div", { class: "m" }, [el("span", { text: fmtDuration(v.duration) }), ...statusTags(v.status)]),
      ]),
    ]);
    if (v.id === state.current && !state.currentScore) li.classList.add("active");
    list.append(li);
  }
}

// ------------------------------------------------------------ 工作区

async function selectVideo(id) {
  hidePair();
  state.current = id;
  state.currentScore = null;
  $("#score-view").classList.add("hidden");
  $("#sv-frame").removeAttribute("src");
  state.lastJobState = null;
  state.excluded = new Set();
  state.excludedSig = null; // 详情加载后由 loadExcluded 按提取结果恢复
  $("#empty").classList.add("hidden");
  $("#detail").classList.remove("hidden");
  $("#pdf-frame").classList.add("hidden");
  $("#o-title").value = "";
  $("#p-start").value = "";
  $("#p-end").value = "";
  renderList();
  await refreshDetail();
  if (state.detail && state.detail.pdf) showPdf();
}

async function refreshDetail() {
  const id = state.current;
  if (!id) return;
  const d = await api(`/api/videos/${id}`);
  if (id !== state.current) return;
  state.detail = d;
  renderDetail();

  clearTimeout(state.pollTimer);
  const job = d.job;
  if (job && job.state === "running") {
    state.pollTimer = setTimeout(refreshDetail, 1000);
  } else if (state.lastJobState === "running") {
    // 任务刚结束：刷新左侧状态
    reloadCurrentTab();
    if (job && job.step === "pdf" && job.state === "done") showPdf();
  }
  state.lastJobState = job ? job.state : null;
}

function setStep(id, { done, enabled, badge }) {
  const step = $(id);
  step.classList.toggle("done", !!done);
  step.classList.toggle("disabled", !enabled);
  step.querySelector(".badge").textContent = badge || "";
}

function renderDetail() {
  const d = state.detail;
  const running = d.job && d.job.state === "running";
  $("#d-thumb").src = d.thumbnail || "";
  $("#d-title").textContent = d.title || d.id;
  $("#d-duration").textContent = fmtDuration(d.duration);
  $("#d-link").href = d.url;
  renderVideoLink(d);
  renderJob($("#job"), d.job);

  // 1 下载
  const downloaded = !!d.video_file;
  setStep("#step-download", {
    done: downloaded,
    enabled: true,
    badge: downloaded ? `已下载 ${(d.video_size / 1e6).toFixed(1)} MB` : "",
  });
  $("#s1-info").textContent = downloaded
    ? `已保存：${d.video_dir}/${d.video_file}${d.resolution ? `（${d.resolution}）` : ""}。已下载的视频不会重复下载；谱面提取完成后可以删除视频节省空间。`
    : d.sheets.length
      ? "视频文件已删除，谱面仍保留；需要重新提取时再下载。"
      : `只下载画面，不含音频，通常几十 MB；按标题命名，保存到 ${d.video_dir}`;
  $("#btn-download").classList.toggle("hidden", downloaded);
  $("#btn-download").disabled = running;
  $("#btn-delete-video").classList.toggle("hidden", !downloaded);
  $("#btn-delete-video").disabled = running;

  setupMedia(d, downloaded);

  // 2 提取
  const ex = d.extract;
  setStep("#step-extract", {
    done: d.sheets.length > 0,
    enabled: downloaded || d.sheets.length > 0,
    badge: d.sheets.length ? `${d.sheets.length} 行` : "",
  });
  if (ex) {
    const det = ex.detection;
    $("#s2-info").textContent = det
      ? `自动识别：谱面区域 y=${det.box.top}–${det.box.bottom}（共 ${det.box.frame_h} 像素高），时间 ${ex.start.slice(0, 8)} ~ ${(ex.end || "").slice(0, 8)}，抽取 ${ex.raw_frames} 帧，保留 ${ex.sheets} 行。`
      : `手动裁切 ${ex.crop || "整个画面"}，抽取 ${ex.raw_frames} 帧，保留 ${ex.sheets} 行。`;
  } else {
    $("#s2-info").textContent = "自动识别乐谱面板的位置和出现时间，不会切掉顶部的速度、把位等记号；开头的红框指法图会自动去掉。";
  }
  $("#btn-extract").textContent = d.sheets.length ? "重新提取" : "提取";
  $("#btn-extract").disabled = running || !downloaded;

  // 3 检查
  loadExcluded(d);
  const sheetsBox = $("#sheets");
  const auto = d.sheet_auto || { excluded: {}, dup_of: {} };
  const autoSet = autoExcluded(d);
  const sameAsAuto = autoSet.size === state.excluded.size && [...autoSet].every((n) => state.excluded.has(n));
  const keep = d.sheets.filter((n) => !state.excluded.has(n));
  setStep("#step-sheets", {
    done: d.sheets.length > 0,
    enabled: d.sheets.length > 0,
    badge: d.sheets.length ? `保留 ${keep.length} / ${d.sheets.length}` : "",
  });
  let info = "提取后在这里检查每一行谱面。";
  if (d.sheets.length) {
    const nDup = Object.keys(auto.dup_of || {}).filter((n) => autoSet.has(n)).length;
    const nBlur = autoSet.size - nDup;
    const how = d.sheet_auto
      ? (auto.numbered ? "已按左上角小节号自动去重" : "谱面上没有找到小节号，只自动排除了模糊画面")
      : "没有自动去重";
    const parts = [];
    if (nDup) parts.push(`重复 ${nDup} 张`);
    if (nBlur) parts.push(`模糊 ${nBlur} 张`);
    info = `${how}${parts.length ? `（排除${parts.join("、")}）` : ""}${sameAsAuto ? "" : "，你已手动调整"}。点击某一行可排除/恢复。`;
  }
  $("#s3-info").textContent = info;
  $("#btn-auto").classList.toggle("hidden", !d.sheet_auto || sameAsAuto);
  const sig = d.sheets.join(",") + (ex ? ex.at : "") + "|" + excludedSig(d);
  if (sheetsBox.dataset.sig !== sig) {
    sheetsBox.dataset.sig = sig;
    sheetsBox.innerHTML = "";
    const bust = ex ? Math.round(ex.at) : 0;
    const rowNo = new Map(d.sheets.map((n, i) => [n, i + 1]));
    d.sheets.forEach((name, i) => {
      const why = auto.excluded && auto.excluded[name];
      const of = auto.dup_of && auto.dup_of[name];
      const reason = !why ? "已排除（点击恢复）"
        : of ? `自动排除：与第 ${rowNo.get(of)} 行重复（${why}）—— 点击恢复`
          : `自动排除：${why} —— 点击恢复`;
      const card = el("div", { class: "sheet", "data-name": name, "data-reason": reason, onclick: () => toggleSheet(name) }, [
        el("img", { src: `/api/videos/${d.id}/sheets/${name}?v=${bust}`, loading: "lazy", alt: name }),
        el("span", { class: "idx", text: `第 ${i + 1} 行` }),
      ]);
      sheetsBox.append(card);
    });
  }
  for (const card of sheetsBox.children) {
    card.classList.toggle("off", state.excluded.has(card.dataset.name));
  }

  // 4 PDF
  setStep("#step-pdf", { done: d.pdf, enabled: d.sheets.length > 0, badge: d.pdf ? "已生成" : "" });
  if (!$("#o-title").value) {
    $("#o-title").value = (d.pdf_info && d.pdf_info.params.title) || d.pdf_title_default || "";
  }
  $("#btn-pdf").disabled = running || keep.length === 0;
  $("#pdf-links").classList.toggle("hidden", !d.pdf);
  const scoreStatus = $("#score-status");
  const pdfAt = d.pdf_info ? d.pdf_info.at : 0;
  if (d.pdf && d.score) {
    const newer = d.score.saved_at >= pdfAt;
    scoreStatus.textContent = newer
      ? `已保存到我的曲谱：${d.score.file}`
      : `我的曲谱里是之前保存的版本（${new Date(d.score.saved_at * 1000).toLocaleString()}），点“保存到我的曲谱”可用当前 PDF 覆盖。`;
    scoreStatus.classList.remove("hidden");
    $("#btn-save-score").textContent = newer ? "重新保存" : "保存到我的曲谱（覆盖）";
  } else {
    scoreStatus.classList.add("hidden");
    $("#btn-save-score").textContent = "保存到我的曲谱";
  }
  $("#btn-save-score").disabled = running;
  if (d.pdf) {
    const v = d.pdf_info ? Math.round(d.pdf_info.at) : Date.now();
    $("#pdf-open").href = `/api/videos/${d.id}/pdf?v=${v}`;
    $("#pdf-download").href = `/api/videos/${d.id}/pdf?download=true&v=${v}`;
  }
}

// ------------------------------------------------------------ 播放器与试听

function fmtTime(sec) {
  if (!isFinite(sec) || sec < 0) return "";
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = (sec % 60).toFixed(1).padStart(4, "0");
  const mm = String(m).padStart(2, "0");
  return h ? `${h}:${mm}:${s}` : `${mm}:${s}`;
}

function parseTime(text) {
  if (!text || !text.trim()) return null;
  const parts = text.trim().split(":").map(Number);
  if (parts.some((p) => !isFinite(p))) return null;
  return parts.reduce((acc, p) => acc * 60 + p, 0);
}

function mediaDuration() {
  const a = $("#audio");
  if (a && isFinite(a.duration) && a.duration > 0) return a.duration;
  return (state.detail && state.detail.duration) || 0;
}

function setupMedia(d, downloaded) {
  const player = $("#player");
  const audio = $("#audio");
  const src = downloaded ? `/api/videos/${d.id}/media?f=${encodeURIComponent(d.video_file)}` : "";
  if (player.dataset.src !== src) {
    player.dataset.src = src;
    audio.dataset.src = src;
    player.pause();
    audio.pause();
    if (src) {
      player.src = src;
      audio.src = d.has_audio ? src : "";
    } else {
      player.removeAttribute("src");
      audio.removeAttribute("src");
      player.load();
    }
    const img = $("#wave-img");
    img.classList.add("hidden");
    $("#wave-msg").textContent = "";
    if (src && d.has_audio) {
      $("#wave-msg").textContent = "正在生成波形……";
      img.onload = () => { img.classList.remove("hidden"); $("#wave-msg").textContent = ""; };
      img.onerror = () => { $("#wave-msg").textContent = "波形生成失败（不影响试听）"; };
      img.src = `/api/videos/${d.id}/waveform?f=${encodeURIComponent(d.video_file)}`;
    }
  }
  player.classList.toggle("hidden", !downloaded);
  $("#audio-box").classList.toggle("hidden", !(downloaded && d.has_audio));
  $("#audio-missing").classList.toggle("hidden", !(downloaded && !d.has_audio));
  updateWaveMarks();
}

function updateWaveMarks() {
  const dur = mediaDuration();
  const sel = $("#wave-sel");
  const last = $("#wave-last");
  if (!dur) {
    sel.classList.add("hidden");
    last.classList.add("hidden");
    return;
  }
  const pct = (t) => `${Math.max(0, Math.min(100, (t / dur) * 100))}%`;
  const start = parseTime($("#p-start").value);
  const end = parseTime($("#p-end").value);
  if (start !== null || end !== null) {
    const s = start ?? 0;
    const e = end ?? dur;
    sel.style.left = pct(s);
    sel.style.width = `calc(${pct(Math.max(0, e - s))})`;
    sel.classList.remove("hidden");
  } else {
    sel.classList.add("hidden");
  }
  const ex = state.detail && state.detail.extract;
  const ls = ex && parseTime(ex.start);
  const le = ex && ex.end ? parseTime(ex.end) : dur;
  if (ex && ls !== null) {
    last.style.left = pct(ls);
    last.style.width = pct(Math.max(0, le - ls));
    last.classList.remove("hidden");
  } else {
    last.classList.add("hidden");
  }
}

function updateCursor() {
  const a = $("#audio");
  const dur = mediaDuration();
  $("#cur-time").textContent = fmtTime(a.currentTime || 0);
  $("#wave-cursor").style.left = dur ? `${(a.currentTime / dur) * 100}%` : "0";
}

$("#audio").addEventListener("timeupdate", updateCursor);
$("#audio").addEventListener("loadedmetadata", () => { updateWaveMarks(); updateCursor(); });
$("#wave").addEventListener("click", (e) => {
  const a = $("#audio");
  const dur = mediaDuration();
  if (!dur || !a.src) return;
  const rect = e.currentTarget.getBoundingClientRect();
  a.currentTime = ((e.clientX - rect.left) / rect.width) * dur;
  updateCursor();
});
// 两个播放器同时只播放一个
$("#audio").addEventListener("play", () => $("#player").pause());
$("#player").addEventListener("play", () => $("#audio").pause());
$("#btn-set-start").addEventListener("click", () => { $("#p-start").value = fmtTime($("#audio").currentTime); updateWaveMarks(); });
$("#btn-set-end").addEventListener("click", () => { $("#p-end").value = fmtTime($("#audio").currentTime); updateWaveMarks(); });
$("#btn-clear-range").addEventListener("click", () => { $("#p-start").value = ""; $("#p-end").value = ""; updateWaveMarks(); });
$("#p-start").addEventListener("input", updateWaveMarks);
$("#p-end").addEventListener("input", updateWaveMarks);

function toggleSheet(name) {
  if (state.excluded.has(name)) state.excluded.delete(name);
  else state.excluded.add(name);
  saveExcluded();
  renderDetail();
}

function showPdf() {
  const d = state.detail;
  if (!d || !d.pdf) return;
  const frame = $("#pdf-frame");
  frame.src = `/api/videos/${d.id}/pdf?v=${Date.now()}`;
  frame.classList.remove("hidden");
}

async function runAction(fn) {
  try {
    await fn();
    state.lastJobState = "running";
    await refreshDetail();
  } catch (err) {
    alert(err.message);
  }
}

// 侧栏提示只显示最后一级目录名，完整路径放在鼠标悬停提示里
function baseName(path) {
  return String(path || "").replace(/\/+$/, "").split("/").pop() || path;
}
function setSideInfo(text, tip = "") {
  $("#channel-info").textContent = text;
  $("#channel-info").title = tip;
}

function numberOf(sel) {
  return Number($(sel).value);
}

// ------------------------------------------------------------ PDF 排版默认值
function pdfOptions() {
  return {
    clean_highlight: $("#o-clean").checked,
    landscape: $("#o-landscape").checked,
    margin_top_mm: numberOf("#o-mt"),
    margin_bottom_mm: numberOf("#o-mb"),
    margin_mm: numberOf("#o-m"),
    gap_mm: numberOf("#o-gap"),
    per_page: numberOf("#o-per"),
    dpi: numberOf("#o-dpi"),
  };
}
function fillPdfOptions(o) {
  $("#o-clean").checked = !!o.clean_highlight;
  $("#o-landscape").checked = !!o.landscape;
  $("#o-mt").value = o.margin_top_mm;
  $("#o-mb").value = o.margin_bottom_mm;
  $("#o-m").value = o.margin_mm;
  $("#o-gap").value = o.gap_mm;
  $("#o-per").value = o.per_page;
  $("#o-dpi").value = o.dpi;
}
function pdfDefaultMsg(text) {
  $("#pdf-default-msg").textContent = text;
  clearTimeout(pdfDefaultMsg.timer);
  pdfDefaultMsg.timer = setTimeout(() => { $("#pdf-default-msg").textContent = ""; }, 3000);
}
async function loadPdfDefaults(msg) {
  try {
    const r = await api("/api/pdf-defaults");
    fillPdfOptions(r.defaults);
    if (msg) pdfDefaultMsg(msg);
  } catch (err) { pdfDefaultMsg(`读取默认值失败：${err.message}`); }
}
$("#btn-pdf-save-default").addEventListener("click", async () => {
  // 超出范围的数字（如上边距 999）先在输入框上提示，不提交
  for (const id of ["#o-mt", "#o-mb", "#o-m", "#o-gap", "#o-per", "#o-dpi"]) {
    if ($(id).value === "" || !$(id).reportValidity()) return;
  }
  try {
    const r = await api("/api/pdf-defaults", { method: "PUT", body: pdfOptions() });
    fillPdfOptions(r.defaults);
    pdfDefaultMsg("已保存为默认");
  } catch (err) { pdfDefaultMsg(`保存失败：${err.message}`); }
});
$("#btn-pdf-load-default").addEventListener("click", () => loadPdfDefaults("已恢复为保存的默认值"));
$("#btn-pdf-factory").addEventListener("click", async () => {
  if (!confirm("清除保存的默认值，回到出厂设置？")) return;
  try {
    const r = await api("/api/pdf-defaults", { method: "DELETE" });
    fillPdfOptions(r.defaults);
    pdfDefaultMsg("已恢复出厂设置");
  } catch (err) { pdfDefaultMsg(`操作失败：${err.message}`); }
});
loadPdfDefaults();

// ------------------------------------------------------------ 事件

$("#btn-download").addEventListener("click", () =>
  runAction(() => api(`/api/videos/${state.current}/download`, { method: "POST" })));

$("#btn-delete-video").addEventListener("click", async () => {
  if (!confirm("删除已下载的视频文件？谱面图片和 PDF 会保留。")) return;
  try {
    await api(`/api/videos/${state.current}/video`, { method: "DELETE" });
    await refreshDetail();
  } catch (err) { alert(err.message); }
});

$("#btn-extract").addEventListener("click", () => {
  localStorage.removeItem(excludedKey(state.current)); // 新的提取结果会用自动去重的建议
  $("#pdf-frame").classList.add("hidden");
  runAction(() => api(`/api/videos/${state.current}/extract`, {
    method: "POST",
    body: {
      fps: numberOf("#p-fps"),
      threshold: numberOf("#p-threshold"),
      start: $("#p-start").value || null,
      end: $("#p-end").value || null,
      crop: $("#p-crop").value || null,
    },
  }));
});

$("#btn-auto").addEventListener("click", () => {
  state.excluded = autoExcluded(state.detail);
  saveExcluded();
  renderDetail();
});
$("#btn-all").addEventListener("click", () => {
  state.excluded = new Set();
  saveExcluded();
  renderDetail();
});
$("#btn-none").addEventListener("click", () => {
  state.excluded = new Set(state.detail.sheets);
  saveExcluded();
  renderDetail();
});

$("#btn-pdf").addEventListener("click", () => {
  const d = state.detail;
  runAction(() => api(`/api/videos/${state.current}/pdf`, {
    method: "POST",
    body: {
      sheets: d.sheets.filter((n) => !state.excluded.has(n)),
      title: $("#o-title").value.trim() || null,
      ...pdfOptions(),
    },
  }));
});

$("#refresh-btn").addEventListener("click", async () => {
  try {
    const url = (state.channel && state.channel.channel_url) || undefined;
    await api("/api/channel/refresh", { method: "POST", body: url ? { channel_url: url } : {} });
    await loadChannel();
  } catch (err) { alert(err.message); }
});

$("#add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const url = $("#add-url").value.trim();
  if (!url) return;
  try {
    const r = await api("/api/videos", { method: "POST", body: { url } });
    $("#add-url").value = "";
    selectVideo(r.id);
  } catch (err) { alert(err.message); }
});

const SEARCH_PLACEHOLDER = {
  channel: "搜索频道曲目，如 canon、chopin……",
  videos: "搜索我的视频……",
  scores: "搜索我的曲谱……",
  pairs: "搜索视频或曲谱……",
};

$("#search").addEventListener("input", () => {
  state.searches[state.tab] = $("#search").value;
  $("#video-list").scrollTop = 0;
  renderList();
});

// ------------------------------------------------------------ 我的曲谱

$("#btn-save-score").addEventListener("click", async () => {
  try {
    await api(`/api/videos/${state.current}/save-score`, {
      method: "POST",
      body: { title: $("#o-title").value.trim() || null },
    });
    await refreshDetail();
    if (state.tab === "scores") loadScores();
  } catch (err) { alert(err.message); }
});

async function showScore(id) {
  await loadScores();
  const sc = state.scores.find((x) => x.id === id);
  if (!sc) return;
  hidePair();
  state.currentScore = id;
  clearTimeout(state.pollTimer);
  $("#empty").classList.add("hidden");
  $("#detail").classList.add("hidden");
  $("#player").pause();
  $("#audio").pause();
  $("#score-view").classList.remove("hidden");
  $("#sv-thumb").src = sc.thumbnail || "";
  $("#sv-title").textContent = sc.title;
  closeRename();
  $("#sv-info").textContent = [
    sc.pages ? `${sc.pages} 页` : "",
    `${(sc.size / 1e6).toFixed(1)} MB`,
    `保存于 ${new Date(sc.saved_at * 1000).toLocaleString()}`,
    sc.path,
  ].filter(Boolean).join(" · ");
  const v = `${Math.round(sc.saved_at)}-${encodeURIComponent(sc.file)}`;
  $("#sv-open").href = `/api/scores/${id}/pdf?v=${v}`;
  $("#sv-download").href = `/api/scores/${id}/pdf?download=true&v=${v}`;
  $("#sv-frame").src = `/api/scores/${id}/pdf?v=${v}`;
  $("#sv-video").textContent = id.startsWith("pdf_") ? "回到清晰化工具" : "打开对应视频";
  renderScoreLink(sc);
  renderList();
}

$("#sv-video").addEventListener("click", async () => {
  const id = state.currentScore;
  if (!id) return;
  if (!id.startsWith("pdf_")) return selectVideo(id);
  // 来自 PDF 清晰化工具：切换到工具页并打开对应的处理记录
  document.querySelector('.mode[data-mode="enhance"]').click();
  try { await openEnhance(id.slice(4)); } catch (err) { alert("处理记录已删除，只保留了保存的曲谱。"); }
});
// 重命名：改的是磁盘上 PDF 的真实文件名（扩展名固定为 .pdf）
function openRename() {
  const sc = state.scores.find((x) => x.id === state.currentScore);
  if (!sc) return;
  $("#sv-name").value = sc.file.replace(/\.pdf$/i, "");
  $("#sv-title").classList.add("hidden");
  $("#sv-rename").classList.remove("hidden");
  $("#sv-rename-err").classList.add("hidden");
  $("#sv-name").focus();
  $("#sv-name").select();
}
function closeRename() {
  $("#sv-rename").classList.add("hidden");
  $("#sv-rename-err").classList.add("hidden");
  $("#sv-title").classList.remove("hidden");
}
$("#sv-rename-btn").addEventListener("click", openRename);
$("#sv-title").addEventListener("dblclick", openRename);
$("#sv-rename-cancel").addEventListener("click", closeRename);
$("#sv-name").addEventListener("keydown", (e) => { if (e.key === "Escape") closeRename(); });
$("#sv-rename").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = state.currentScore;
  try {
    await api(`/api/scores/${id}/rename`, { method: "PUT", body: { name: $("#sv-name").value } });
    await showScore(id);
  } catch (err) {
    $("#sv-rename-err").textContent = err.message;
    $("#sv-rename-err").classList.remove("hidden");
    $("#sv-name").focus();
  }
});

$("#sv-delete").addEventListener("click", async () => {
  const id = state.currentScore;
  if (!id || !confirm("删除这份曲谱？PDF 文件也会被删除（视频和提取的谱面不受影响）。")) return;
  try {
    await api(`/api/scores/${id}`, { method: "DELETE" });
    state.currentScore = null;
    $("#score-view").classList.add("hidden");
    $("#sv-frame").removeAttribute("src");
    $("#empty").classList.remove("hidden");
    await loadScores();
  } catch (err) { alert(err.message); }
});

// ------------------------------------------------------------ 设置

async function openSettings() {
  try {
    const st = await api("/api/settings");
    const sel = $("#set-resolution");
    sel.innerHTML = "";
    for (const o of st.resolution_options) {
      sel.append(el("option", { value: o.value, text: o.label }));
    }
    sel.value = st.resolution;
    $("#set-video-dir").value = st.video_dir === st.default_video_dir ? "" : st.video_dir;
    $("#set-default-dir").textContent = st.default_video_dir;
    $("#set-score-dir").value = st.score_dir === st.default_score_dir ? "" : st.score_dir;
    $("#set-default-score-dir").textContent = st.default_score_dir;
    $("#set-dl-dir").value = st.dl_dir === st.default_dl_dir ? "" : st.dl_dir;
    $("#set-default-dl-dir").textContent = st.default_dl_dir;
    $("#set-sub-dir").value = st.sub_dir === st.default_sub_dir ? "" : st.sub_dir;
    $("#set-default-sub-dir").textContent = st.default_sub_dir;
    const ae = $("#set-asr-engine");
    ae.innerHTML = "";
    for (const o of st.asr_engine_options) ae.append(el("option", { value: o.value, text: o.label }));
    ae.value = st.asr_engine;
    const lm = $("#set-local-asr");
    lm.innerHTML = "";
    for (const o of st.local_asr_model_options) lm.append(el("option", { value: o.value, text: o.label }));
    lm.value = st.local_asr_model;
    $("#set-local-asr-row").classList.toggle("hidden", ae.value !== "local");
    const llm = st.llm;
    $("#set-groq-key").value = "";
    $("#set-groq-key").placeholder = llm.configured ? `已设置（${llm.key_hint}），留空保持不变` : "gsk_…";
    $("#set-groq-clear").checked = false;
    $("#set-groq-clear-row").classList.toggle("hidden", !llm.configured || llm.key_from_env);
    $("#set-llm-info").textContent = llm.key_from_env
      ? " 当前使用环境变量 GROQ_API_KEY，以它为准。"
      : llm.configured ? ` 翻译模型：${llm.models.join("、")}（依次尝试）。` : " 还没有设置。";
    $("#set-llm-result").textContent = "";
    $("#set-port").value = st.port;
    const ck = $("#set-cookies");
    ck.innerHTML = "";
    for (const o of st.cookies_options) ck.append(el("option", { value: o.value, text: o.label }));
    ck.value = st.cookies_browser;
    $("#set-cookies-cli").textContent = st.cookies_cli ? `当前服务启动时用了 --cookies-from-browser ${st.cookies_cli}，以它为准。` : "";
    $("#set-cookies-cli").classList.toggle("hidden", !st.cookies_cli);
    $("#set-default-port").textContent = st.default_port;
    $("#set-running-port").textContent = st.running_port || location.port || "-";
    $("#set-error").classList.add("hidden");
    $("#settings-dlg").showModal();
  } catch (err) { alert(err.message); }
}

$("#btn-settings").addEventListener("click", openSettings);
$("#set-asr-engine").addEventListener("change", () => {
  $("#set-local-asr-row").classList.toggle("hidden", $("#set-asr-engine").value !== "local");
});
$("#set-llm-test").addEventListener("click", async () => {
  const out = $("#set-llm-result");
  if ($("#set-groq-key").value.trim()) { out.textContent = "请先点“保存”，再打开设置测试。"; return; }
  out.textContent = "测试中……";
  try {
    const r = await api("/api/sub-llm/test", { method: "POST" });
    out.textContent = `可用：“Let's play this song slowly first.” → “${r.result}”`;
  } catch (err) {
    out.textContent = `失败：${err.message}`;
  }
});
$("#set-cancel").addEventListener("click", () => $("#settings-dlg").close());
$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#set-save").disabled = true;
  try {
    const saved = await api("/api/settings", {
      method: "PUT",
      body: {
        resolution: $("#set-resolution").value,
        video_dir: $("#set-video-dir").value.trim() || null,
        score_dir: $("#set-score-dir").value.trim() || null,
        dl_dir: $("#set-dl-dir").value.trim() || null,
        sub_dir: $("#set-sub-dir").value.trim() || null,
        asr_engine: $("#set-asr-engine").value,
        local_asr_model: $("#set-local-asr").value,
        groq_api_key: $("#set-groq-key").value.trim() || null,
        groq_api_key_clear: $("#set-groq-clear").checked,
        port: $("#set-port").value ? Number($("#set-port").value) : null,
        cookies_browser: $("#set-cookies").value,
      },
    });
    $("#settings-dlg").close();
    const running = Number(saved.running_port || location.port);
    if (saved.port !== running) {
      alert(`端口已改为 ${saved.port}，重启服务后生效。\n之后请访问：http://${location.hostname}:${saved.port}`);
    }
    if (state.current) refreshDetail();
    if (state.tab !== "channel") reloadCurrentTab();
  } catch (err) {
    $("#set-error").textContent = err.message;
    $("#set-error").classList.remove("hidden");
  } finally {
    $("#set-save").disabled = false;
  }
});

document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => {
  if (btn.dataset.tab === state.tab) return;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
  state.scrolls[state.tab] = $("#video-list").scrollTop;
  state.tab = btn.dataset.tab;
  $("#search").value = state.searches[state.tab];
  $("#search").placeholder = SEARCH_PLACEHOLDER[state.tab];
  state.restoreScroll = state.scrolls[state.tab];
  // 刷新频道列表、按链接添加只在“频道曲目”里显示
  $("#refresh-btn").classList.toggle("hidden", state.tab !== "channel");
  document.querySelector(".add-url").classList.toggle("hidden", state.tab !== "channel");
  $("#channel-job").classList.toggle("hidden", state.tab !== "channel");
  setSideInfo("");
  reloadCurrentTab().catch((err) => alert(err.message));
}));

// ------------------------------------------------------------ 收起 / 展开左侧列表（记住上次的状态）

function applySidebar(collapsed) {
  $("#video-mode").classList.toggle("side-collapsed", collapsed);
  const tip = collapsed ? "展开左侧列表" : "收起左侧列表";
  $("#side-toggle").textContent = collapsed ? "›" : "‹";
  $("#side-toggle").title = tip;
  $("#side-toggle").setAttribute("aria-label", tip);
}
$("#side-toggle").addEventListener("click", () => {
  const collapsed = !$("#video-mode").classList.contains("side-collapsed");
  localStorage.setItem("gte-side-collapsed", collapsed ? "1" : "0");
  applySidebar(collapsed);
});
applySidebar(localStorage.getItem("gte-side-collapsed") === "1");

api("/api/version").then((v) => {
  if (v.version) { $("#app-version").textContent = v.version; $("#app-version").title = `当前版本 ${v.version}`; }
}).catch(() => {});
loadChannel().catch((err) => { $("#channel-info").textContent = `读取失败：${err.message}`; });
