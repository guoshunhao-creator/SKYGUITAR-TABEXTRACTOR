"use strict";
// 视频配音（字幕）页面：选择视频 → 选择字幕种类 → 识别英文、翻译成中文 → 生成 .srt（原视频不改动）。
// 依赖 app.js 中的 $、api、el、fmtDuration，dl.js 中的 fmtSize。

const sub = { items: [], current: null, timer: null, sources: [], trackKey: "", srcKey: "" };

function subShow() {
  document.querySelectorAll(".mode").forEach((b) => b.classList.remove("active"));
  $("#btn-dl").classList.remove("active");
  $("#btn-sub").classList.add("active");
  $("#video-mode").classList.add("hidden");
  $("#enhance-mode").classList.add("hidden");
  $("#dl-mode").classList.add("hidden");
  $("#sub-mode").classList.remove("hidden");
  $("#player").pause();
  $("#audio").pause();
  $("#dl-player").pause();
  subLoad();
}

function subVisible() {
  return !$("#sub-mode").classList.contains("hidden");
}

function subShowError(msg) {
  const box = $("#sub-error");
  box.textContent = msg || "";
  box.classList.toggle("hidden", !msg);
}

async function subLoad() {
  let data;
  try {
    data = await api("/api/sub");
  } catch (err) {
    subShowError(`读取字幕记录失败：${err.message}`);
    return;
  }
  sub.items = data.items;
  $("#sub-dir").textContent = data.sub_dir;
  const llm = data.llm.configured ? `翻译：Groq ${data.llm.models[0] || ""}` : "翻译：未配置 Groq API Key";
  $("#sub-engine").textContent = `识别：${data.asr.replace(/（.*$/, "")} · ${llm}`;
  // 当前视频：没有选过时，打开上次的那个
  const curId = sub.current ? sub.current.id : localStorage.getItem("gte-sub-current");
  const cur = sub.items.find((x) => x.id === curId);
  if (cur) subSetCurrent(cur);
  else if (sub.current) subSetCurrent(null);
  subRenderList();
  const running = sub.items.some((x) => x.job && x.job.state === "running");
  clearTimeout(sub.timer);
  if (running && subVisible()) sub.timer = setTimeout(subLoad, 1500);
}

function subStatus(it) {
  if (it.job && it.job.state === "running") return { cls: "", text: "生成中" };
  const labels = Object.values(it.files).map((f) => f.label);
  if (labels.length) return { cls: "ok", text: `已生成：${labels.join("、")}` };
  if (it.error) return { cls: "", text: "失败" };
  return { cls: "", text: "未生成" };
}

function subRenderList() {
  const list = $("#sub-list");
  list.innerHTML = "";
  $("#sub-empty").classList.toggle("hidden", sub.items.length > 0);
  $("#sub-count").textContent = sub.items.length ? `共 ${sub.items.length} 条` : "";
  for (const it of sub.items) {
    const st = subStatus(it);
    const thumb = el("img", { alt: "", referrerpolicy: "no-referrer" });
    if (it.thumbnail) thumb.src = it.thumbnail;
    const meta = [fmtDuration(it.duration), it.cues ? `${it.cues} 条` : ""].filter(Boolean).join(" · ");
    const info = el("div", { class: "dl-info" }, [
      el("div", { class: "t", text: it.title, title: it.path }),
      el("div", { class: "m" }, [el("span", { class: `tag ${st.cls}`, text: st.text }), meta, it.exists ? "" : "（视频文件已不在）"]),
      el("div", { class: "m path", text: it.path, title: it.path }),
    ]);
    const actions = el("div", { class: "dl-actions" }, [
      el("button", { class: "small", text: sub.current && sub.current.id === it.id ? "当前" : "载入", onclick: () => subSetCurrent(it, true) }),
    ]);
    if (!(it.job && it.job.state === "running")) {
      actions.append(el("button", { class: "small ghost", text: "删除", onclick: () => subDelete(it) }));
    }
    list.append(el("li", { class: `dl-item ${sub.current && sub.current.id === it.id ? "active" : ""}` }, [thumb, info, actions]));
  }
}

// ------------------------------------------------------------ 当前视频

function subPickedModes() {
  return [...document.querySelectorAll('input[name="sub-mode"]:checked')].map((x) => x.value);
}

function subRestoreModes() {
  let saved;
  try { saved = JSON.parse(localStorage.getItem("gte-sub-modes") || "null"); } catch (_) { saved = null; }
  const modes = Array.isArray(saved) && saved.length ? saved : ["bi"];
  document.querySelectorAll('input[name="sub-mode"]').forEach((x) => { x.checked = modes.includes(x.value); });
}

function subSetCurrent(it, scroll) {
  const changed = (sub.current && sub.current.id) !== (it && it.id);
  sub.current = it;
  if (it) localStorage.setItem("gte-sub-current", it.id);
  $("#sub-none").classList.toggle("hidden", !!it);
  $("#sub-current").classList.toggle("hidden", !it);
  const player = $("#sub-player");
  if (!it) {
    player.pause();
    player.removeAttribute("src");
    sub.srcKey = "";
    return;
  }
  if (changed) subShowError("");
  $("#sub-title").textContent = it.title;
  $("#sub-path").textContent = it.path;
  $("#sub-path").title = it.path;

  // 视频
  const srcKey = it.exists && it.playable ? it.id : "";
  if (srcKey !== sub.srcKey) {
    sub.srcKey = srcKey;
    sub.trackKey = "";
    player.querySelectorAll("track").forEach((t) => t.remove());
    if (srcKey) player.src = `/api/sub/${it.id}/media`;
    else { player.pause(); player.removeAttribute("src"); }
  }
  player.classList.toggle("hidden", !srcKey);
  $("#sub-noplay").classList.toggle("hidden", !it.exists || it.playable);

  // 任务进度
  const job = it.job;
  const running = job && job.state === "running";
  $("#sub-run").disabled = running || !it.exists;
  $("#sub-cancel").classList.toggle("hidden", !running);
  const box = $("#sub-job");
  if (job) {
    box.classList.remove("hidden");
    box.className = `job ${job.state === "running" ? "running" : job.state}`;
    $("#sub-job-msg").textContent = job.state === "done" ? "字幕已生成。" : job.message || "";
    box.querySelector(".bar").classList.toggle("hidden", job.state !== "running");
    box.querySelector(".bar > div").style.width = `${Math.round((job.progress || 0) * 100)}%`;
    subRenderLog(job);
  } else if (it.error) {
    box.className = "job error";
    box.classList.remove("hidden");
    $("#sub-job-msg").textContent = `上次失败：${it.error}`;
    box.querySelector(".bar").classList.add("hidden");
    subRenderLog(null);
  } else {
    box.classList.add("hidden");
  }

  subRenderFiles(it);
  subRenderList();
  if (scroll) $("#sub-current-step").scrollIntoView({ behavior: "smooth", block: "start" });
}

// 实时日志：可折叠，记住展开状态；内容更新时，如果原本就在最底部，继续跟到最新一行
function subRenderLog(job) {
  const det = $("#sub-log-box");
  const lines = (job && job.log) || [];
  det.classList.toggle("hidden", lines.length === 0);
  $("#sub-log-count").textContent = lines.length ? `（${lines.length} 条）` : "";
  const pre = $("#sub-job-log");
  const text = lines.join("\n");
  if (pre.textContent === text) return;
  const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 8;
  pre.textContent = text;
  if (atBottom || !pre.dataset.seen) pre.scrollTop = pre.scrollHeight;
  pre.dataset.seen = "1";
  // 出错时自动展开，方便看原因
  if (job && job.state === "error" && !det.open && sub.logAutoOpened !== job.started) {
    det.open = true;
    sub.logAutoOpened = job.started;
  }
}

function subRenderFiles(it) {
  const modes = Object.keys(it.files);
  $("#sub-files").classList.toggle("hidden", modes.length === 0);
  const list = $("#sub-file-list");
  list.innerHTML = "";
  for (const m of modes) {
    const f = it.files[m];
    list.append(el("li", {}, [
      el("span", { class: "tag ok", text: f.label }),
      el("code", { text: f.path, title: f.path }),
      el("a", { class: "btn small ghost", href: `/api/sub/${it.id}/srt/${m}`, text: "另存到电脑" }),
    ]));
  }
  // 播放器下方的字幕按钮和字幕轨：文件变了才重建
  $("#sub-track-bar").classList.toggle("hidden", modes.length === 0 || !sub.srcKey);
  const key = `${it.id}|${it.updated_at}|${modes.join(",")}`;
  if (key === sub.trackKey) return;
  sub.trackKey = key;
  const player = $("#sub-player");
  player.querySelectorAll("track").forEach((t) => t.remove());
  const ts = it.updated_at || 0;
  const order = ["zh", "en", "bi"].filter((m) => modes.includes(m));
  for (const m of order) {
    if (sub.srcKey) {
      player.append(el("track", { kind: "subtitles", label: it.files[m].label, srclang: m === "en" ? "en" : "zh", src: `/api/sub/${it.id}/vtt/${m}?t=${ts}`, "data-mode": m }));
    }
  }
  const btns = $("#sub-track-btns");
  btns.innerHTML = "";
  for (const [m, text] of [["", "不显示"], ["zh", "中文"], ["en", "英文"], ["bi", "中英双语"]]) {
    if (m && !modes.includes(m)) continue;
    btns.append(el("button", { type: "button", class: "small", "data-mode": m, text, onclick: () => subPickTrack(m) }));
  }
  const want = localStorage.getItem("gte-sub-track");
  sub.track = want !== null && (want === "" || modes.includes(want)) ? want : modes.includes("bi") ? "bi" : order[0] || "";
  subApplyTrack();
}

function subPickTrack(mode) {
  sub.track = mode;
  localStorage.setItem("gte-sub-track", mode);
  subApplyTrack();
}

function subApplyTrack() {
  const want = sub.track || "";
  $("#sub-player").querySelectorAll("track").forEach((t) => {
    t.track.mode = t.dataset.mode === want ? "showing" : "disabled";
  });
  $("#sub-track-btns").querySelectorAll("button").forEach((b) => {
    const on = b.dataset.mode === want;
    b.classList.toggle("ghost", !on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });
}

async function subOpen(path, meta = {}) {
  subShowError("");
  try {
    const it = await api("/api/sub/open", { method: "POST", body: { path, ...meta } });
    $("#sub-sources").classList.add("hidden");
    await subLoad();
    subSetCurrent(sub.items.find((x) => x.id === it.id) || it, true);
  } catch (err) {
    alert(err.message);
  }
}

async function subRun() {
  const it = sub.current;
  if (!it) return;
  const modes = subPickedModes();
  if (!modes.length) { subShowError("请至少选择一种字幕"); return; }
  localStorage.setItem("gte-sub-modes", JSON.stringify(modes));
  const fresh = $("#sub-fresh").checked;
  if (fresh && it.cues && !confirm("将丢弃之前的识别和翻译结果，从头重新做。确定吗？")) return;
  subShowError("");
  try {
    await api(`/api/sub/${it.id}/run`, { method: "POST", body: { modes, fresh } });
    $("#sub-fresh").checked = false;
  } catch (err) {
    subShowError(err.message);
  }
  subLoad();
}

async function subDelete(it) {
  const hasFiles = Object.keys(it.files).length > 0;
  if (!confirm(`删除“${it.title}”的字幕记录？（视频文件不会被删除）`)) return;
  const delFiles = hasFiles && confirm("同时删除已生成的 .srt 字幕文件吗？\n\n确定 = 删除字幕文件；取消 = 保留字幕文件");
  try {
    await api(`/api/sub/${it.id}?delete_files=${delFiles}`, { method: "DELETE" });
    if (sub.current && sub.current.id === it.id) {
      localStorage.removeItem("gte-sub-current");
      subSetCurrent(null);
    }
  } catch (err) {
    alert(err.message);
  }
  subLoad();
}

// ------------------------------------------------------------ 浏览已下载视频

async function subToggleSources() {
  const box = $("#sub-sources");
  if (!box.classList.contains("hidden")) { box.classList.add("hidden"); return; }
  box.classList.remove("hidden");
  $("#sub-src-list").innerHTML = "";
  $("#sub-src-empty").classList.add("hidden");
  try {
    sub.sources = (await api("/api/sub/sources")).items;
  } catch (err) {
    alert(err.message);
    return;
  }
  subRenderSources();
  $("#sub-src-search").focus();
}

function subRenderSources() {
  const q = $("#sub-src-search").value.trim().toLowerCase();
  const list = $("#sub-src-list");
  list.innerHTML = "";
  const shown = sub.sources.filter((s) => !q || s.title.toLowerCase().includes(q) || s.path.toLowerCase().includes(q));
  $("#sub-src-empty").classList.toggle("hidden", sub.sources.length > 0);
  for (const s of shown) {
    const thumb = el("img", { alt: "", referrerpolicy: "no-referrer" });
    if (s.thumbnail) thumb.src = s.thumbnail;
    const done = s.sub_id && sub.items.find((x) => x.id === s.sub_id && Object.keys(x.files).length);
    list.append(el("li", { class: "dl-item" }, [
      thumb,
      el("div", { class: "dl-info" }, [
        el("div", { class: "t", text: s.title, title: s.path }),
        el("div", { class: "m" }, [
          el("span", { class: "tag", text: s.source }),
          ...(done ? [el("span", { class: "tag ok", text: "已有字幕" })] : []),
          [fmtDuration(s.duration), fmtSize(s.size)].filter(Boolean).join(" · "),
        ]),
      ]),
      el("div", { class: "dl-actions" }, [
        el("button", { class: "small", text: "载入", onclick: () => subOpen(s.path, { title: s.title, thumbnail: s.thumbnail, duration: s.duration }) }),
      ]),
    ]));
  }
}

// ------------------------------------------------------------ 浏览本机其他视频

async function fsGo(path) {
  $("#fs-error").classList.add("hidden");
  let data;
  try {
    data = await api(`/api/fs${path ? `?path=${encodeURIComponent(path)}` : ""}`);
  } catch (err) {
    $("#fs-error").textContent = err.message;
    $("#fs-error").classList.remove("hidden");
    return;
  }
  localStorage.setItem("gte-fs-path", data.path);
  $("#fs-path").value = data.path;
  $("#fs-up").disabled = !data.parent;
  $("#fs-up").dataset.path = data.parent || "";
  const sc = $("#fs-shortcuts");
  sc.innerHTML = "";
  for (const s of data.shortcuts) {
    sc.append(el("button", { type: "button", class: `small ghost ${s.path === data.path ? "active" : ""}`, text: s.label, title: s.path, onclick: () => fsGo(s.path) }));
  }
  const list = $("#fs-list");
  list.innerHTML = "";
  const join = (name) => (data.path.endsWith("/") ? data.path : `${data.path}/`) + name;
  for (const d of data.dirs) {
    list.append(el("li", { class: "dir", onclick: () => fsGo(join(d)) }, [el("span", { class: "ic", text: "📁" }), el("span", { class: "n", text: d })]));
  }
  for (const f of data.files) {
    list.append(el("li", { class: "file", title: "载入这个视频", onclick: () => { $("#fs-dlg").close(); subOpen(f.path); } }, [
      el("span", { class: "ic", text: "🎬" }), el("span", { class: "n", text: f.name }), el("span", { class: "muted", text: fmtSize(f.size) }),
    ]));
  }
  if (!data.dirs.length && !data.files.length) list.append(el("li", { class: "muted", text: "这个文件夹里没有子文件夹或音视频文件。" }));
  list.scrollTop = 0;
}

$("#btn-sub").addEventListener("click", subShow);
$("#sub-browse-dl").addEventListener("click", subToggleSources);
$("#sub-src-search").addEventListener("input", subRenderSources);
$("#sub-browse-fs").addEventListener("click", () => {
  $("#fs-dlg").showModal();
  fsGo(localStorage.getItem("gte-fs-path") || "");
});
$("#fs-form").addEventListener("submit", (e) => { e.preventDefault(); fsGo($("#fs-path").value.trim()); });
$("#fs-up").addEventListener("click", () => fsGo($("#fs-up").dataset.path));
$("#fs-close").addEventListener("click", () => $("#fs-dlg").close());
$("#sub-run").addEventListener("click", subRun);
$("#sub-log-box").open = localStorage.getItem("gte-sub-log-open") === "1";
$("#sub-log-box").addEventListener("toggle", () => {
  localStorage.setItem("gte-sub-log-open", $("#sub-log-box").open ? "1" : "0");
  if ($("#sub-log-box").open) { const pre = $("#sub-job-log"); pre.scrollTop = pre.scrollHeight; }
});
$("#sub-cancel").addEventListener("click", async () => {
  if (!sub.current) return;
  try { await api(`/api/sub/${sub.current.id}/cancel`, { method: "POST" }); } catch (err) { alert(err.message); }
  subLoad();
});
// 字幕轨加载完成后再应用一次（新建的 track 元素默认不显示）
$("#sub-player").addEventListener("loadedmetadata", subApplyTrack);
$("#sub-copy").addEventListener("click", async () => {
  if (!sub.current) return;
  try {
    let r = await api(`/api/sub/${sub.current.id}/copy-beside`, { method: "POST" });
    if (r.skipped.length && confirm(`视频旁边已有同名字幕：\n${r.skipped.join("\n")}\n\n要覆盖吗？`)) {
      r = await api(`/api/sub/${sub.current.id}/copy-beside?overwrite=true`, { method: "POST" });
    }
    if (r.copied.length) alert(`已复制到 ${r.dir}：\n${r.copied.join("\n")}`);
  } catch (err) {
    alert(err.message);
  }
});
$("#settings-dlg").addEventListener("close", () => { if (subVisible()) subLoad(); });
subRestoreModes();
