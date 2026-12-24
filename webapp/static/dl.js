"use strict";
// 视频下载页面：输入 YouTube / Bilibili 链接直接下载，保存目录与 SKY GUITAR 视频分开。
// 依赖 app.js 中的 $、api、el、fmtDuration。

const dl = { timer: null, items: [], playing: null, probes: [], probeSeq: 0 };

function dlShow() {
  document.querySelectorAll(".mode").forEach((b) => b.classList.remove("active"));
  $("#btn-dl").classList.add("active");
  $("#btn-sub").classList.remove("active");
  $("#video-mode").classList.add("hidden");
  $("#enhance-mode").classList.add("hidden");
  $("#sub-mode").classList.add("hidden");
  $("#dl-mode").classList.remove("hidden");
  $("#player").pause();
  $("#audio").pause();
  $("#sub-player").pause();
  dlLoad();
  $("#dl-url").focus();
}

function dlVisible() {
  return !$("#dl-mode").classList.contains("hidden");
}

async function dlLoad() {
  let data;
  try {
    data = await api("/api/dl");
  } catch (err) {
    $("#dl-error").textContent = `读取下载记录失败：${err.message}`;
    $("#dl-error").classList.remove("hidden");
    return;
  }
  $("#dl-dir").textContent = data.dl_dir;
  dl.items = data.items;
  dlRender();
  if (dl.probes.length) dlRenderProbes(); // 下载状态变了，更新解析结果里的“已下载”标识
  const running = data.items.some((x) => x.job && x.job.state === "running");
  clearTimeout(dl.timer);
  if (running && dlVisible()) dl.timer = setTimeout(dlLoad, 1000);
}

function fmtSize(bytes) {
  if (!bytes) return "";
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(2)} GB` : `${(bytes / 1e6).toFixed(1)} MB`;
}

function dlRender() {
  const list = $("#dl-list");
  list.innerHTML = "";
  $("#dl-empty").classList.toggle("hidden", dl.items.length > 0);
  $("#dl-count").textContent = dl.items.length ? `共 ${dl.items.length} 条` : "";
  for (const it of dl.items) {
    const job = it.job;
    const running = job && job.state === "running";
    const status = running ? "running" : it.exists ? "done" : job && job.state === "error" ? "error" : it.state;
    const statusText = { running: "下载中", done: "已完成", error: "失败", interrupted: "已中断" }[status] || status;

    const meta = [it.site_label, it.uploader, fmtDuration(it.duration), it.resolution || it.format_label, fmtSize(it.size)].filter(Boolean);
    const info = el("div", { class: "dl-info" }, [
      el("div", { class: "t", text: it.title || it.url, title: it.url }),
      el("div", { class: "m" }, [el("span", { class: `tag ${status === "done" ? "ok" : ""}`, text: statusText }), meta.join(" · ")]),
    ]);
    if (it.exists) info.append(el("div", { class: "m path", text: it.path, title: it.path }));
    if (running) {
      const bar = el("div", { class: "bar" }, [el("div")]);
      bar.firstChild.style.width = `${Math.round((job.progress || 0) * 100)}%`;
      info.append(el("div", { class: "job running" }, [el("div", { text: job.message || "" }), bar]));
    } else if (status === "error" || status === "interrupted") {
      const lines = job && job.log ? job.log.filter((l) => l.startsWith("出错") || l.startsWith("提示")) : [];
      const msg = lines.length ? lines.join("\n") : it.error || (status === "interrupted" ? "服务重启或下载被中断，可点“重试”。" : "");
      if (msg) info.append(el("pre", { class: "dl-err", text: msg }));
    }

    const actions = el("div", { class: "dl-actions" });
    if (it.exists) {
      actions.append(
        el("button", { class: "small ghost", text: dl.playing === it.id ? "关闭播放" : "播放", onclick: () => dlPlay(it) }),
        el("a", { class: "btn small ghost", href: `/api/dl/${it.id}/file?download=true`, text: "另存到电脑" }),
      );
    } else if (!running) {
      actions.append(el("button", { class: "small", text: "重试", onclick: () => dlAction(`/api/dl/${it.id}/retry`, "POST") }));
    }
    actions.append(el("a", { class: "btn small ghost", href: it.url, target: "_blank", rel: "noopener", text: "原网页" }));
    if (!running) {
      actions.append(el("button", { class: "small ghost", text: "删除", onclick: () => dlDelete(it) }));
    }

    const thumb = el("img", { alt: "", referrerpolicy: "no-referrer" });
    if (it.thumbnail) thumb.src = it.thumbnail;
    list.append(el("li", { class: `dl-item ${status}` }, [thumb, info, actions]));
  }
}

function dlPlay(it) {
  const player = $("#dl-player");
  if (dl.playing === it.id) {
    player.pause();
    player.removeAttribute("src");
    player.classList.add("hidden");
    dl.playing = null;
  } else {
    player.src = `/api/dl/${it.id}/file`;
    player.classList.remove("hidden");
    player.play().catch(() => {});
    dl.playing = it.id;
    player.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  dlRender();
}

async function dlAction(path, method) {
  try {
    await api(path, { method });
  } catch (err) {
    alert(err.message);
  }
  dlLoad();
}

async function dlDelete(it) {
  let delFile = false;
  if (it.exists) {
    if (!confirm(`删除“${it.title}”的下载记录？`)) return;
    delFile = confirm(`同时删除电脑上的文件吗？\n${it.path}\n\n确定 = 删除文件；取消 = 只删记录，保留文件`);
  } else if (!confirm("删除这条下载记录？")) {
    return;
  }
  if (dl.playing === it.id) dlPlay(it);
  await dlAction(`/api/dl/${it.id}?delete_file=${delFile}`, "DELETE");
}

// ------------------------------------------------------------ 解析链接 → 选择分辨率 → 下载

// 按上次的选择预选：同一高度优先，否则选不超过它的最高一档；没有记录时选最高画质
function dlPickDefault(options) {
  const saved = localStorage.getItem("gte-dl-format") || "";
  if (options.some((o) => o.value === saved)) return saved;
  const want = Number(saved);
  const videos = options.filter((o) => o.height);
  if (want) {
    const below = videos.find((o) => o.height <= want);
    if (below) return below.value;
  }
  return (videos[0] || options[0]).value;
}

function dlRenderProbes() {
  const list = $("#dl-probe");
  list.innerHTML = "";
  for (const pr of dl.probes) {
    const thumb = el("img", { alt: "", referrerpolicy: "no-referrer" });
    const info = el("div", { class: "dl-info" });
    const actions = el("div", { class: "dl-actions" });
    const remove = el("button", { class: "small ghost", text: "移除", onclick: () => dlRemoveProbe(pr.key) });
    if (pr.state === "loading") {
      info.append(el("div", { class: "t", text: pr.url, title: pr.url }), el("div", { class: "m", text: "正在解析……（YouTube 有时需要十几秒）" }));
    } else if (pr.state === "error") {
      info.append(el("div", { class: "t", text: pr.url, title: pr.url }), el("pre", { class: "dl-err", text: pr.error }));
      actions.append(el("button", { class: "small", text: "重新解析", onclick: () => dlProbeOne(pr) }));
    } else {
      const d = pr.data;
      if (d.thumbnail) thumb.src = d.thumbnail;
      const sel = el("select", { "aria-label": "分辨率" });
      for (const o of d.options) {
        sel.append(el("option", { value: o.value, text: o.size ? `${o.label}（约 ${fmtSize(o.size)}）` : o.label }));
      }
      sel.value = pr.choice || dlPickDefault(d.options);
      sel.addEventListener("change", () => { pr.choice = sel.value; });
      pr.choice = sel.value;
      // 同一个视频在下载记录里：已下载（文件还在）或正在下载
      const same = d.vkey ? dl.items.filter((it) => it.vkey === d.vkey) : [];
      const done = same.filter((it) => it.exists);
      const busy = same.some((it) => it.job && it.job.state === "running");
      const badges = [];
      if (done.length) {
        const fmts = [...new Set(done.map((it) => it.resolution || it.format_label))].join("、");
        badges.push(el("span", { class: "tag ok", text: `已下载${fmts ? ` · ${fmts}` : ""}`, title: done.map((it) => it.path).join("\n") }));
      }
      if (busy) badges.push(el("span", { class: "tag", text: "下载中" }));
      info.append(
        el("div", { class: "t", text: d.title, title: d.url }),
        el("div", { class: "m" }, [...badges, [d.site_label, d.uploader, fmtDuration(d.duration)].filter(Boolean).join(" · ")]),
      );
      actions.append(sel, el("button", { class: "small", text: done.length ? "再次下载" : "下载", onclick: () => dlStart(pr) }));
    }
    actions.append(remove);
    list.append(el("li", { class: `dl-item ${pr.state === "error" ? "err" : ""}` }, [thumb, info, actions]));
  }
  const ready = dl.probes.filter((p) => p.state === "ready").length;
  $("#dl-probe-tools").classList.toggle("hidden", dl.probes.length === 0);
  $("#dl-all").classList.toggle("hidden", ready < 2);
}

async function dlProbeOne(pr) {
  pr.state = "loading";
  dlRenderProbes();
  try {
    pr.data = await api("/api/dl/probe", { method: "POST", body: { url: pr.url } });
    pr.state = "ready";
  } catch (err) {
    pr.state = "error";
    pr.error = err.message;
  }
  if (dl.probes.includes(pr)) dlRenderProbes();
}

function dlRemoveProbe(key) {
  dl.probes = dl.probes.filter((p) => p.key !== key);
  dlRenderProbes();
}

async function dlStart(pr) {
  const d = pr.data;
  try {
    await api("/api/dl", {
      method: "POST",
      body: { url: d.url, format: pr.choice, title: d.title, thumbnail: d.thumbnail, duration: d.duration, uploader: d.uploader, vkey: d.vkey },
    });
    localStorage.setItem("gte-dl-format", pr.choice);
    dlRemoveProbe(pr.key);
    await dlLoad();
  } catch (err) {
    alert(err.message);
  }
}

$("#btn-dl").addEventListener("click", dlShow);
$("#dl-url").addEventListener("keydown", (e) => {
  // Enter 直接解析；Shift+Enter 换行（多个链接）
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("#dl-form").requestSubmit();
  }
});
$("#dl-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const errBox = $("#dl-error");
  errBox.classList.add("hidden");
  const urls = $("#dl-url").value.split(/\s+/).filter(Boolean);
  if (!urls.length) return;
  const bad = urls.filter((u) => !/^https?:\/\//i.test(u));
  if (bad.length) {
    errBox.textContent = `链接要以 http:// 或 https:// 开头：${bad[0]}`;
    errBox.classList.remove("hidden");
    return;
  }
  const known = new Set(dl.probes.map((p) => p.url));
  const fresh = [...new Set(urls)].filter((u) => !known.has(u)).map((url) => ({ key: ++dl.probeSeq, url, state: "loading" }));
  dl.probes.push(...fresh);
  $("#dl-url").value = "";
  dlRenderProbes();
  fresh.forEach(dlProbeOne);
});
$("#dl-all").addEventListener("click", async () => {
  for (const pr of dl.probes.filter((p) => p.state === "ready")) await dlStart(pr);
});
$("#dl-clear").addEventListener("click", () => { dl.probes = []; dlRenderProbes(); });
// 在设置里改了下载目录后刷新显示
$("#settings-dlg").addEventListener("close", () => { if (dlVisible()) dlLoad(); });
