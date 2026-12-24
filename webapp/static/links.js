"use strict";
// 曲谱 ↔ 视频的一对一连接，以及“视频+曲谱”标签页（一边看视频一边看谱）。
// 依赖 app.js 中的 $、el、api、state、showScore、selectVideo、refreshDetail、reloadCurrentTab。

// ------------------------------------------------------------ “视频+曲谱”列表

async function loadPairs() {
  const r = await api("/api/links");
  // title 用于左侧搜索：曲谱名和视频名都能搜到
  state.pairs = r.pairs.map((p) => ({ ...p, id: p.score.id, title: `${p.score.title} ${p.video.title}` }));
  if (state.tab === "pairs") $("#channel-info").textContent = `${r.pairs.length} 组已连接的视频和曲谱`;
  renderList();
}

function renderPairItems(items, list) {
  for (const p of items) {
    const li = el("li", { onclick: () => { countView("pair", p.score.id); showPair(p.score.id); } }, [
      el("img", { src: p.video.thumbnail, loading: "lazy", alt: "" }),
      el("div", {}, [
        el("div", { class: "t", text: p.score.title }),
        el("div", { class: "m" }, [
          el("span", { text: `🎬 ${p.video.title}` }),
          ...(p.video.downloaded ? [] : [el("span", { class: "tag", text: "视频未下载" })]),
        ]),
      ]),
    ]);
    if (p.score.id === state.currentPair) li.classList.add("active");
    list.append(li);
  }
}

// ------------------------------------------------------------ “视频+曲谱”页面

function hidePair() {
  if (!state.currentPair && $("#pair-view").classList.contains("hidden")) return;
  state.currentPair = null;
  const v = $("#pv-player");
  v.pause();
  v.removeAttribute("src");
  v.load();
  $("#pv-frame").removeAttribute("src");
  $("#pair-view").classList.add("hidden");
}

async function showPair(scoreId) {
  if (!state.pairs.some((p) => p.score.id === scoreId)) await loadPairs();
  const p = state.pairs.find((x) => x.score.id === scoreId);
  if (!p) return;
  const same = state.currentPair === scoreId;
  // 关掉其他视图
  clearTimeout(state.pollTimer);
  state.current = null;
  state.currentScore = null;
  $("#player").pause();
  $("#audio").pause();
  ["#empty", "#detail", "#score-view"].forEach((s) => $(s).classList.add("hidden"));
  $("#sv-frame").removeAttribute("src");

  state.currentPair = scoreId;
  $("#pair-view").classList.remove("hidden");
  $("#pv-title").textContent = p.score.title;
  $("#pv-sub").textContent = `🎬 ${p.video.title}${p.score.pages ? ` · 曲谱 ${p.score.pages} 页` : ""}`;
  if (!same) {
    const v = $("#pv-player");
    if (p.video.downloaded) {
      v.src = `/api/videos/${p.video.id}/media`;
      v.playbackRate = Number($("#pv-rate").value);
      v.classList.remove("hidden");
      $("#pv-novideo").classList.add("hidden");
    } else {
      v.removeAttribute("src");
      v.load();
      v.classList.add("hidden");
      $("#pv-novideo").classList.remove("hidden");
    }
    // view=FitH：Chrome 等内置 PDF 阅读器按宽度显示
    $("#pv-frame").src = `/api/scores/${p.score.id}/pdf?v=${Math.round(p.score.saved_at)}-${encodeURIComponent(p.score.file)}#view=FitH`;
  }
  renderList();
}

function switchTab(tab) {
  const btn = document.querySelector(`.tab[data-tab="${tab}"]`);
  if (btn && state.tab !== tab) btn.click();
}

function currentPairInfo() {
  return state.pairs.find((x) => x.score.id === state.currentPair);
}

$("#pv-rate").addEventListener("change", () => { $("#pv-player").playbackRate = Number($("#pv-rate").value); });

function applyPairLayout() {
  const stacked = localStorage.getItem("gte-pair-layout") === "stack";
  $("#pv-body").classList.toggle("stack", stacked);
  $("#pv-layout").textContent = stacked ? "左右排列" : "上下排列";
}
$("#pv-layout").addEventListener("click", () => {
  const stacked = !$("#pv-body").classList.contains("stack");
  localStorage.setItem("gte-pair-layout", stacked ? "stack" : "side");
  applyPairLayout();
});
applyPairLayout();

$("#pv-open-score").addEventListener("click", () => {
  const p = currentPairInfo();
  if (!p) return;
  switchTab("scores");
  showScore(p.score.id);
});
$("#pv-open-video").addEventListener("click", () => {
  const p = currentPairInfo();
  if (!p) return;
  switchTab("videos");
  selectVideo(p.video.id);
});
$("#pv-goto-download").addEventListener("click", () => {
  const p = currentPairInfo();
  if (p) selectVideo(p.video.id);
});
$("#pv-unlink").addEventListener("click", async () => {
  const p = currentPairInfo();
  if (!p || !confirm(`解除“${p.score.title}”与视频“${p.video.title}”的连接？曲谱和视频本身都不会被删除。`)) return;
  try {
    await api("/api/links", { method: "PUT", body: { score_id: p.score.id, video_id: null } });
    hidePair();
    $("#empty").classList.remove("hidden");
    await loadPairs();
  } catch (err) { alert(err.message); }
});

// 切到“PDF 清晰化”时暂停播放
document.querySelectorAll(".mode").forEach((b) => b.addEventListener("click", () => $("#pv-player").pause()));

// ------------------------------------------------------------ 曲谱页 / 视频页里的“连接”栏

function linkRowButtons(box, { label, linkedTitle, linkedNote, onWatch, onPick, onUnlink, disabledHint }) {
  box.innerHTML = "";
  if (linkedTitle) {
    box.append(
      el("span", { class: "link-label", text: `🔗 ${label}：` }),
      el("b", { text: linkedTitle }),
      ...(linkedNote ? [el("span", { class: "tag", text: linkedNote })] : []),
      el("button", { class: "small", text: "▶ 边看视频边看谱", onclick: onWatch }),
      el("button", { class: "small ghost", text: "更换", onclick: onPick }),
      el("button", { class: "small ghost", text: "解除连接", onclick: onUnlink }),
    );
  } else if (disabledHint) {
    box.append(el("span", { class: "muted", text: disabledHint }));
  } else {
    box.append(
      el("span", { class: "muted", text: `未连接${label.replace("已连接", "")}` }),
      el("button", { class: "small ghost", text: `🔗 连接${label.replace("已连接", "")}…`, onclick: onPick }),
    );
  }
}

async function watchPair(scoreId) {
  switchTab("pairs");
  await loadPairs();
  showPair(scoreId);
}

async function afterLinkChange() {
  if (state.currentScore) await showScore(state.currentScore);
  else if (state.current) await refreshDetail();
  await reloadCurrentTab();
}

async function unlink(scoreId, desc) {
  if (!confirm(`解除${desc}的连接？曲谱和视频本身都不会被删除。`)) return;
  try {
    await api("/api/links", { method: "PUT", body: { score_id: scoreId, video_id: null } });
    await afterLinkChange();
  } catch (err) { alert(err.message); }
}

// 曲谱页：连接到“我的视频”中的某个视频
function renderScoreLink(sc) {
  const lv = sc.linked_video;
  linkRowButtons($("#sv-link"), {
    label: "已连接视频",
    linkedTitle: lv && lv.title,
    linkedNote: lv && !lv.downloaded ? "视频未下载" : "",
    onWatch: () => watchPair(sc.id),
    onPick: () => openPicker("video", sc),
    onUnlink: () => unlink(sc.id, `曲谱“${sc.title}”与视频“${lv && lv.title}”`),
  });
}

// 视频页：连接到“我的曲谱”中的某份曲谱
function renderVideoLink(d) {
  const ls = d.linked_score;
  linkRowButtons($("#d-link-row"), {
    label: "已连接曲谱",
    linkedTitle: ls && ls.title,
    onWatch: () => watchPair(ls.id),
    onPick: () => openPicker("score", d),
    onUnlink: () => unlink(ls.id, `视频与曲谱“${ls && ls.title}”`),
    disabledHint: !ls && !d.video_file ? "下载视频后可以连接曲谱" : "",
  });
}

// ------------------------------------------------------------ 选择对话框

const picker = { kind: null, owner: null, items: [] };

async function openPicker(kind, owner) {
  picker.kind = kind; // "video"：给曲谱选视频；"score"：给视频选曲谱
  picker.owner = owner;
  $("#ld-title").textContent = kind === "video" ? `为曲谱“${owner.title}”连接视频` : `为视频“${owner.title}”连接曲谱`;
  $("#ld-hint").textContent = kind === "video"
    ? "从“我的视频”（已下载的视频）中选择一个。每个视频只能连接一份曲谱。"
    : "从“我的曲谱”中选择一份。每份曲谱只能连接一个视频。";
  $("#ld-search").value = "";
  $("#ld-list").innerHTML = "";
  $("#ld-list").append(el("li", { class: "muted", text: "读取中……" }));
  $("#link-dlg").showModal();
  try {
    picker.items = kind === "video" ? (await api("/api/downloads")).videos : (await api("/api/scores")).scores;
    renderPicker();
    $("#ld-search").focus();
  } catch (err) {
    $("#ld-list").innerHTML = "";
    $("#ld-list").append(el("li", { class: "error", text: err.message }));
  }
}

function renderPicker() {
  const words = $("#ld-search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const list = $("#ld-list");
  list.innerHTML = "";
  const items = picker.items.filter((it) => words.every((w) => (it.title || "").toLowerCase().includes(w)));
  if (!items.length) {
    list.append(el("li", {
      class: "muted",
      text: picker.items.length ? "没有匹配的结果" : (picker.kind === "video" ? "还没有下载过视频" : "还没有保存曲谱"),
    }));
    return;
  }
  for (const it of items) {
    // 对方当前连着谁
    const other = picker.kind === "video" ? it.linked_score : it.linked_video;
    const isCurrent = other && other.id === picker.owner.id;
    const note = isCurrent ? "当前连接" : other ? `已连接：${other.title}` : "";
    const li = el("li", { onclick: () => pick(it, other, isCurrent) }, [
      el("img", { src: it.thumbnail || `https://i.ytimg.com/vi/${it.id}/mqdefault.jpg`, loading: "lazy", alt: "" }),
      el("div", {}, [
        el("div", { class: "t", text: it.title || it.id }),
        ...(note ? [el("div", { class: `m${isCurrent ? " cur" : ""}`, text: note })] : []),
      ]),
    ]);
    list.append(li);
  }
}

async function pick(it, other, isCurrent) {
  if (isCurrent) {
    $("#link-dlg").close();
    return;
  }
  if (other && !confirm(`“${it.title}”已连接到“${other.title}”。改为连接到这里后，原来的连接会被解除。继续吗？`)) return;
  const body = picker.kind === "video"
    ? { score_id: picker.owner.id, video_id: it.id }
    : { score_id: it.id, video_id: picker.owner.id };
  try {
    await api("/api/links", { method: "PUT", body });
    $("#link-dlg").close();
    await afterLinkChange();
  } catch (err) { alert(err.message); }
}

$("#ld-search").addEventListener("input", renderPicker);
$("#ld-cancel").addEventListener("click", () => $("#link-dlg").close());
