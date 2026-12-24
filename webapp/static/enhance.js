"use strict";
// PDF 清晰化工具：选择文件 → 预览并选择页面 → 提取 → 清晰化（可先预览效果）→ 保存到“我的曲谱”
// 依赖 app.js 中的 $、api、el 等工具函数。

const enh = {
  id: null,
  info: null, // /api/enhance/{id} 的结果
  selected: new Set(), // 选中的页码（从 1 开始）
  lastClicked: null,
  pollTimer: null,
  lastJobState: null,
};

// ------------------------------------------------------------ 模式切换

document.querySelectorAll(".mode").forEach((btn) => btn.addEventListener("click", () => {
  document.querySelectorAll(".mode").forEach((b) => b.classList.toggle("active", b === btn));
  const isEnh = btn.dataset.mode === "enhance";
  $("#video-mode").classList.toggle("hidden", isEnh);
  $("#enhance-mode").classList.toggle("hidden", !isEnh);
  $("#dl-mode").classList.add("hidden");
  $("#btn-dl").classList.remove("active");
  $("#dl-player").pause();
  $("#sub-mode").classList.add("hidden");
  $("#btn-sub").classList.remove("active");
  $("#sub-player").pause();
  if (isEnh) {
    $("#player").pause();
    $("#audio").pause();
    loadRecent();
  }
}));

// ------------------------------------------------------------ 页码 <-> 选择

function pagesToText(set) {
  const arr = [...set].sort((a, b) => a - b);
  const parts = [];
  for (let i = 0; i < arr.length; i++) {
    let j = i;
    while (j + 1 < arr.length && arr[j + 1] === arr[j] + 1) j++;
    parts.push(i === j ? `${arr[i]}` : `${arr[i]}-${arr[j]}`);
    i = j;
  }
  return parts.join(",");
}

function textToPages(text, total) {
  const set = new Set();
  for (const part of text.split(/[,，\s]+/).filter(Boolean)) {
    const m = part.match(/^(\d*)\s*[-~–]\s*(\d*)$/);
    let a;
    let b;
    if (m) {
      a = m[1] ? Number(m[1]) : 1;
      b = m[2] ? Number(m[2]) : total;
    } else if (/^\d+$/.test(part)) {
      a = b = Number(part);
    } else {
      continue;
    }
    if (a > b) [a, b] = [b, a];
    for (let p = Math.max(1, a); p <= Math.min(total, b); p++) set.add(p);
  }
  return set;
}

function syncSelection(fromText) {
  const total = enh.info ? enh.info.pages : 0;
  if (fromText) enh.selected = textToPages($("#e-pages").value, total);
  else $("#e-pages").value = pagesToText(enh.selected);
  for (const t of $("#e-thumbs").children) t.classList.toggle("sel", enh.selected.has(Number(t.dataset.page)));
  $("#e2-badge").textContent = `已选 ${enh.selected.size} / ${total} 页`;
  $("#e-extract").disabled = enh.selected.size === 0;
}

// ------------------------------------------------------------ 加载与渲染

async function loadRecent() {
  try {
    const list = await api("/api/enhance");
    const ul = $("#e-recent");
    ul.innerHTML = "";
    for (const it of list) {
      ul.append(el("li", {}, [
        el("a", { text: it.name || it.id, onclick: () => openEnhance(it.id) }),
        el("span", { class: "muted", text: `${it.pages} 页 · ${new Date(it.uploaded_at * 1000).toLocaleString()}` }),
        el("button", {
          class: "small ghost",
          text: "删除",
          onclick: async () => {
            if (!confirm(`删除“${it.name}”的处理记录？已保存到“我的曲谱”的文件不受影响。`)) return;
            await api(`/api/enhance/${it.id}`, { method: "DELETE" });
            if (enh.id === it.id) resetEnhance();
            loadRecent();
          },
        }),
      ]));
    }
    $("#e-recent-box").classList.toggle("hidden", list.length === 0);
  } catch (err) { console.error(err); }
}

function resetEnhance() {
  enh.id = null;
  enh.info = null;
  enh.selected = new Set();
  $("#e-file-info").textContent = "从电脑里选一个截屏做成的模糊 PDF 乐谱。";
  $("#e1-badge").textContent = "";
  $("#e-thumbs").innerHTML = "";
  ["#e-step2", "#e-step3", "#e-step4"].forEach((s) => $(s).classList.add("disabled"));
  $("#e-compare").classList.add("hidden");
  $("#e-frame").classList.add("hidden");
}

async function openEnhance(id) {
  clearTimeout(enh.pollTimer);
  enh.id = id;
  enh.lastJobState = null;
  const info = await api(`/api/enhance/${id}`);
  enh.info = info;
  enh.selected = new Set(info.selected || []);
  $("#e-title").value = "";
  $("#e-compare").classList.add("hidden");
  $("#e-frame").classList.add("hidden");
  renderThumbs();
  renderEnhance();
  if (info.result) showResult();
}

function renderThumbs() {
  const box = $("#e-thumbs");
  box.innerHTML = "";
  for (let p = 1; p <= enh.info.pages; p++) {
    const t = el("div", { class: "thumb", "data-page": String(p) }, [
      el("img", { src: `/api/enhance/${enh.id}/thumb/${p}?w=240`, loading: "lazy", alt: `第 ${p} 页` }),
      el("span", { class: "pn", text: `${p}` }),
    ]);
    t.addEventListener("click", (e) => {
      if (e.shiftKey && enh.lastClicked) {
        const [a, b] = [Math.min(enh.lastClicked, p), Math.max(enh.lastClicked, p)];
        for (let k = a; k <= b; k++) enh.selected.add(k);
      } else if (enh.selected.has(p)) {
        enh.selected.delete(p);
      } else {
        enh.selected.add(p);
      }
      enh.lastClicked = p;
      syncSelection(false);
    });
    box.append(t);
  }
  syncSelection(false);
}

function renderEnhance() {
  const info = enh.info;
  if (!info) return;
  const running = info.job && info.job.state === "running";
  $("#e-file-info").textContent = `${info.name}（共 ${info.pages} 页）`;
  $("#e1-badge").textContent = "已选择";
  $("#e-step2").classList.remove("disabled");

  // 步骤 2
  $("#e-extract-info").textContent = info.extracted
    ? `已提取第 ${info.selected_text || pagesToText(new Set(info.selected || []))} 页（共 ${(info.selected || []).length} 页）`
    : "";
  $("#e-extract-dl").classList.toggle("hidden", !info.extracted);
  $("#e-extract-dl").href = `/api/enhance/${info.id}/file/extract?download=true&v=${Math.round(info.extracted_at || 0)}`;
  $("#e-extract").disabled = running || enh.selected.size === 0;

  // 步骤 3
  $("#e-step3").classList.toggle("disabled", !info.extracted);
  const sel = $("#e-preview-page");
  const n = (info.selected || []).length;
  if (sel.dataset.sig !== `${info.id}-${info.extracted_at}`) {
    sel.dataset.sig = `${info.id}-${info.extracted_at}`;
    sel.innerHTML = "";
    (info.selected || []).forEach((p, i) => sel.append(el("option", { value: String(i + 1), text: `${i + 1}（原第 ${p} 页）` })));
  }
  $("#e3-badge").textContent = info.result ? "已生成" : "";
  $("#e-run").disabled = running || !info.extracted || n === 0;
  $("#e-preview").disabled = !info.extracted;
  renderJob($("#e-job"), info.job);
  if (info.enhance && !running) {
    $("#e-color").checked = info.enhance.remove_color;
    $("#e-dpi").value = String(info.enhance.dpi);
    $("#e-strength").value = String(info.enhance.strength);
    $("#e-strength-val").textContent = String(info.enhance.strength);
  }

  // 步骤 4
  $("#e-step4").classList.toggle("disabled", !info.result);
  $("#e4-badge").textContent = info.score ? "已保存" : "";
  if (!$("#e-title").value) {
    $("#e-title").value = (info.score && info.score.title) || (info.name || "").replace(/\.pdf$/i, "");
  }
  $("#e-save").disabled = running || !info.result;
  const v = info.enhance ? Math.round(info.enhance.at) : 0;
  $("#e-result-open").href = `/api/enhance/${info.id}/file/result?v=${v}`;
  $("#e-result-dl").href = `/api/enhance/${info.id}/file/result?download=true&v=${v}`;
  $("#e-save-info").textContent = info.score
    ? (info.enhance && info.score.saved_at < info.enhance.at
      ? "我的曲谱里是之前保存的版本，点“保存到我的曲谱”可用当前结果覆盖。"
      : `已保存到我的曲谱：${info.score.path}`)
    : "";
}

async function refreshEnhance() {
  if (!enh.id) return;
  const id = enh.id;
  const info = await api(`/api/enhance/${id}`);
  if (id !== enh.id) return;
  enh.info = info;
  renderEnhance();
  clearTimeout(enh.pollTimer);
  const job = info.job;
  if (job && job.state === "running") {
    enh.pollTimer = setTimeout(refreshEnhance, 1000);
  } else if (enh.lastJobState === "running" && job && job.state === "done") {
    showResult();
  }
  enh.lastJobState = job ? job.state : null;
}

function showResult() {
  const v = enh.info.enhance ? Math.round(enh.info.enhance.at) : Date.now();
  $("#e-frame").src = `/api/enhance/${enh.id}/file/result?v=${v}`;
  $("#e-frame").classList.remove("hidden");
}

function enhanceOptions() {
  return {
    dpi: Number($("#e-dpi").value),
    remove_color: $("#e-color").checked,
    strength: Number($("#e-strength").value),
  };
}

// ------------------------------------------------------------ 事件

$("#e-file").addEventListener("change", async () => {
  const file = $("#e-file").files[0];
  if (!file) return;
  $("#e-file-info").textContent = `正在上传 ${file.name}（${(file.size / 1e6).toFixed(1)} MB）……`;
  try {
    const res = await fetch(`/api/enhance/upload?name=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": "application/pdf" },
      body: file,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    $("#e-file").value = "";
    await openEnhance(data.id);
    loadRecent();
  } catch (err) {
    $("#e-file-info").textContent = `上传失败：${err.message}`;
  }
});

$("#e-pages").addEventListener("input", () => syncSelection(true));
$("#e-all").addEventListener("click", () => {
  enh.selected = new Set(Array.from({ length: enh.info.pages }, (_, i) => i + 1));
  syncSelection(false);
});
$("#e-none").addEventListener("click", () => { enh.selected = new Set(); syncSelection(false); });

$("#e-extract").addEventListener("click", async () => {
  try {
    enh.info = await api(`/api/enhance/${enh.id}/extract`, { method: "POST", body: { pages: pagesToText(enh.selected) } });
    $("#e-compare").classList.add("hidden");
    $("#e-frame").classList.add("hidden");
    renderEnhance();
  } catch (err) { alert(err.message); }
});

$("#e-strength").addEventListener("input", () => { $("#e-strength-val").textContent = $("#e-strength").value; });

$("#e-preview").addEventListener("click", () => {
  const page = $("#e-preview-page").value || "1";
  const o = enhanceOptions();
  const q = new URLSearchParams({ dpi: o.dpi, remove_color: o.remove_color, strength: o.strength, w: 1400, t: Date.now() });
  $("#e-before").src = `/api/enhance/${enh.id}/thumb/${page}?w=1400&src=extract`;
  $("#e-after").removeAttribute("src");
  $("#e-after").alt = "处理中……";
  $("#e-after").src = `/api/enhance/${enh.id}/preview/${page}?${q}`;
  $("#e-compare").classList.remove("hidden");
});
// 点击切换放大；两边同步滚动，方便对照同一位置
$("#e-compare").addEventListener("click", (e) => {
  if (e.target.tagName === "IMG") $("#e-compare").classList.toggle("zoom");
});
(() => {
  const [a, b] = $("#e-compare").children;
  let lock = false;
  const sync = (src, dst) => () => {
    if (lock) return;
    lock = true;
    dst.scrollTop = src.scrollTop;
    dst.scrollLeft = src.scrollLeft;
    requestAnimationFrame(() => { lock = false; });
  };
  a.addEventListener("scroll", sync(a, b));
  b.addEventListener("scroll", sync(b, a));
})();

$("#e-run").addEventListener("click", async () => {
  try {
    await api(`/api/enhance/${enh.id}/run`, { method: "POST", body: enhanceOptions() });
    enh.lastJobState = "running";
    $("#e-frame").classList.add("hidden");
    await refreshEnhance();
  } catch (err) { alert(err.message); }
});

$("#e-save").addEventListener("click", async () => {
  try {
    await api(`/api/enhance/${enh.id}/save`, { method: "POST", body: { title: $("#e-title").value.trim() || null } });
    await refreshEnhance();
    if (state.tab === "scores") loadScores();
  } catch (err) { alert(err.message); }
});
