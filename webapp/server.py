"""GuitarTabExtract 网页界面后端。

功能：浏览/搜索 SKY GUITAR 频道曲目 → 下载视频 → 自动提取谱面 → 勾选谱面行 → 生成 A4 打印 PDF。
所有数据保存在项目根目录的 library/ 下（已加入 .gitignore）。

启动（在项目根目录）：
    .venv/bin/python -m webapp.server            # 默认 http://127.0.0.1:8765
    .venv/bin/python -m webapp.server --port 9000 --cookies-from-browser chrome
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shutil
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dedup_tabs  # noqa: E402
import panel_detect  # noqa: E402
import pdf_enhance  # noqa: E402
import sheet_dedup  # noqa: E402
import tab_snap  # noqa: E402

# 数据目录，可用环境变量 GTE_LIBRARY 改到其他位置
LIBRARY = Path(os.environ.get("GTE_LIBRARY") or (ROOT / "library")).expanduser()
# 视频保存目录的缺省值（可用环境变量 GTE_VIDEO_DIR 或启动参数 --video-dir 修改）；
# 网页“设置”里改过之后以设置为准（保存在 library/settings.json）
DEFAULT_VIDEO_DIR = Path(os.environ.get("GTE_VIDEO_DIR") or (ROOT / "downloadedVideo")).expanduser()
# 保存曲谱 PDF（“我的曲谱”）目录的缺省值，可用环境变量 GTE_SCORE_DIR 修改；网页“设置”里改过之后以设置为准
DEFAULT_SCORE_DIR = Path(os.environ.get("GTE_SCORE_DIR") or (ROOT / "savedScores")).expanduser()
# “视频下载”页面（任意 YouTube / Bilibili 链接）的保存目录缺省值，与 SKY GUITAR 视频目录分开设置
DEFAULT_DL_DIR = Path(os.environ.get("GTE_DL_DIR") or (ROOT / "downloads")).expanduser()
STATIC = Path(__file__).resolve().parent / "static"
DEFAULT_CHANNEL = "https://www.youtube.com/@SkyGuitar/videos"
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
SHEET_RE = re.compile(r"^sheet_\d{5}\.png$")
# “我的曲谱”的 ID：视频 ID，或 PDF 清晰化工具产生的 pdf_<12 位十六进制>
SCORE_ID_RE = re.compile(r"^(?:[A-Za-z0-9_-]{11}|pdf_[0-9a-f]{12})$")
ENHANCE_ID_RE = re.compile(r"^[0-9a-f]{12}$")

SETTINGS: dict[str, Any] = {"cookies_from_browser": None, "running_port": None}

# 下载分辨率选项：值 -> (显示名, 最大高度；None 表示尽可能高)
RESOLUTIONS: dict[str, tuple[str, int | None]] = {
    "best": ("尽可能高", None),
    "1080": ("1080p", 1080),
    "720": ("720p（默认）", 720),
    "480": ("480p", 480),
}
DEFAULT_PORT = 8765
# 下载时读取哪个浏览器的 cookies（以登录身份访问 YouTube）；"" 表示不使用
COOKIE_BROWSERS: dict[str, str] = {
    "": "不使用（推荐）",
    "chrome": "Chrome",
    "safari": "Safari",
    "firefox": "Firefox",
    "edge": "Edge",
    "brave": "Brave",
}
DEFAULT_USER_SETTINGS = {
    "resolution": "720",
    "video_dir": None,
    "score_dir": None,
    "dl_dir": None,
    "port": DEFAULT_PORT,
    "cookies_browser": "",
    "pdf_defaults": None,  # 用户“保存为默认”的 PDF 排版参数；None 表示用 PDF_FACTORY_DEFAULTS
}
# 生成 PDF 的出厂默认参数（单位 mm）
PDF_FACTORY_DEFAULTS = {
    "clean_highlight": True,
    "landscape": False,
    "margin_top_mm": 20.0,
    "margin_bottom_mm": 15.0,
    "margin_mm": 12.0,
    "gap_mm": 6.0,
    "per_page": 0,
    "dpi": 200.0,
}

app = FastAPI(title="GuitarTabExtract")
executor = ThreadPoolExecutor(max_workers=2)
_lock = threading.Lock()
# 每个视频（以及频道刷新，键为 "_channel"）同一时间只运行一个任务
JOBS: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------- 工具函数


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _check_id(video_id: str) -> str:
    if not VIDEO_ID_RE.match(video_id):
        raise HTTPException(400, "无效的视频 ID")
    return video_id


def _video_dir(video_id: str) -> Path:
    return LIBRARY / "videos" / _check_id(video_id)


# ---------------------------------------------------------------- 下载列表
# downloadedVideo/downloads.json 记录 {视频ID: {title, file, size, resolution, downloaded_at}}，
# 重启后读取即可知道哪些视频下载过；文件被手动删掉时自动从列表中移除。

_dl_lock = threading.Lock()


def _settings_file() -> Path:
    return LIBRARY / "settings.json"


def _user_settings() -> dict:
    data = _read_json(_settings_file(), {})
    out = dict(DEFAULT_USER_SETTINGS)
    if isinstance(data, dict):
        out.update({k: v for k, v in data.items() if k in DEFAULT_USER_SETTINGS})
    if out["resolution"] not in RESOLUTIONS:
        out["resolution"] = DEFAULT_USER_SETTINGS["resolution"]
    if not isinstance(out["port"], int) or not 1024 <= out["port"] <= 65535:
        out["port"] = DEFAULT_PORT
    if out["cookies_browser"] not in COOKIE_BROWSERS:
        out["cookies_browser"] = ""
    return out


def _video_root() -> Path:
    """当前的视频保存目录。"""
    custom = _user_settings().get("video_dir")
    return Path(custom).expanduser() if custom else DEFAULT_VIDEO_DIR


def _score_root() -> Path:
    """当前的曲谱保存目录。"""
    custom = _user_settings().get("score_dir")
    return Path(custom).expanduser() if custom else DEFAULT_SCORE_DIR


def _dl_root() -> Path:
    """“视频下载”页面的保存目录。"""
    custom = _user_settings().get("dl_dir")
    return Path(custom).expanduser() if custom else DEFAULT_DL_DIR


def _downloads_file() -> Path:
    return LIBRARY / "downloads.json"


def _load_downloads() -> dict[str, dict]:
    path = _downloads_file()
    if not path.exists():
        # 兼容早先版本：下载列表放在视频目录里、只记文件名
        legacy = _read_json(DEFAULT_VIDEO_DIR / "downloads.json", None)
        if isinstance(legacy, dict) and legacy:
            for entry in legacy.values():
                if entry.get("file") and not entry.get("path"):
                    entry["path"] = str(DEFAULT_VIDEO_DIR / entry["file"])
            _write_json(path, legacy)
    data = _read_json(path, {})
    return data if isinstance(data, dict) else {}


def _update_downloads(video_id: str, entry: dict | None) -> None:
    """写入（entry 为 None 时删除）一条下载记录。"""
    with _dl_lock:
        data = _load_downloads()
        if entry is None:
            data.pop(video_id, None)
        else:
            data[video_id] = entry
        _write_json(_downloads_file(), data)


def _find_video_file(video_id: str) -> Path | None:
    """返回已下载的视频文件路径；记录存在但文件已不在时清掉这条记录。"""
    entry = _load_downloads().get(video_id)
    if entry:
        path = Path(entry.get("path") or "")
        if entry.get("path") and path.is_file():
            return path
        _update_downloads(video_id, None)
    # 兼容最早的版本：视频存放在 library/videos/<ID>/video.*，找到就登记到下载列表
    legacy_dir = LIBRARY / "videos" / video_id
    if VIDEO_ID_RE.match(video_id) and legacy_dir.is_dir():
        for f in legacy_dir.glob("video.*"):
            if f.is_file() and f.suffix not in {".part", ".ytdl", ".tmp"}:
                meta = _read_json(legacy_dir / "meta.json", {})
                _update_downloads(
                    video_id,
                    {
                        "title": meta.get("title") or video_id,
                        "file": f.name,
                        "path": str(f),
                        "size": f.stat().st_size,
                        "resolution": meta.get("resolution"),
                        "downloaded_at": meta.get("downloaded_at") or f.stat().st_mtime,
                    },
                )
                return f
    return None


def _safe_filename(title: str, limit: int = 120) -> str:
    """把标题转成可用的文件名（去掉各系统不允许的字符）。"""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", title).strip(" ._")
    return (name[:limit].rstrip(" ._") or "video")


def _target_name(video_id: str, title: str, ext: str) -> str:
    """缺省用标题命名；目录里已有同名文件（属于其他视频）时在后面加上视频 ID。"""
    base = _safe_filename(title)
    name = f"{base}.{ext}"
    if (_video_root() / name).exists():
        name = f"{base} [{video_id}].{ext}"
    return name


def clean_title(title: str) -> str:
    """去掉标题末尾的 “- Tab & Lesson”“- Guitar Tutorial + TAB” 等后缀，作为乐谱标题。"""
    t = re.sub(
        r"\s*[-–|]\s*(tab\b.*|guitar tutorial.*|fingerstyle tutorial.*|.*lesson.*|.*\btab\b.*)$",
        "",
        title,
        flags=re.IGNORECASE,
    )
    return t.strip() or title.strip()


def _find_exe(name: str) -> str | None:
    """在 PATH 和 Homebrew 常见目录中找可执行文件（从 Finder 启动时 PATH 可能不全）。"""
    found = shutil.which(name)
    if found:
        return found
    for d in ("/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".deno" / "bin")):
        p = Path(d) / name
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def _js_runtimes() -> dict[str, dict]:
    """yt-dlp 解析 YouTube 需要 JavaScript 运行环境：有 deno 用 deno，也允许用 node。"""
    rt: dict[str, dict] = {}
    for name in ("deno", "node"):
        exe = _find_exe(name)
        if exe:
            rt[name] = {"path": exe}
    return rt


class _YdlLog:
    """把 yt-dlp 的警告写进任务日志（403 等问题的原因常在警告里，如缺少 JS 运行环境、需要 PO Token）。"""

    def __init__(self, log) -> None:
        self.log = log
        self.seen: set[str] = set()

    def debug(self, msg: str) -> None:
        pass

    info = debug

    def warning(self, msg: str) -> None:
        if "Python version" in msg or msg in self.seen:
            return
        self.seen.add(msg)
        self.log(f"yt-dlp 警告：{msg}")

    def error(self, msg: str) -> None:
        pass  # 错误会作为异常抛出，由任务统一记录


def _ydl_opts(**extra: Any) -> dict:
    opts: dict[str, Any] = {"quiet": True, "no_warnings": True, "noprogress": True}
    runtimes = _js_runtimes()
    if runtimes:
        opts["js_runtimes"] = runtimes
    # 命令行 --cookies-from-browser 优先，其次是网页设置
    browser = SETTINGS.get("cookies_from_browser") or _user_settings().get("cookies_browser")
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    opts.update(extra)
    return opts


def _thumb(entry: dict) -> str | None:
    thumbs = entry.get("thumbnails") or []
    if thumbs:
        best = sorted(thumbs, key=lambda t: t.get("width") or 0)
        # 选一张中等尺寸的缩略图（约 360 宽）
        for t in best:
            if (t.get("width") or 0) >= 320:
                return t.get("url")
        return best[-1].get("url")
    vid = entry.get("id")
    return f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else None


# ---------------------------------------------------------------- 任务管理


def _job_view(key: str) -> dict | None:
    job = JOBS.get(key)
    if not job:
        return None
    return {k: job[k] for k in ("step", "state", "progress", "message", "log", "started", "finished")}


def _error_hint(msg: str) -> str | None:
    """针对常见的 YouTube 下载错误给出解决办法。"""
    low = msg.lower()
    using = SETTINGS.get("cookies_from_browser") or _user_settings().get("cookies_browser")
    if "could not copy" in low or "cookie" in low and ("database" in low or "keyring" in low or "permission" in low):
        return (
            "读取浏览器 cookies 失败：Chrome/Edge 需在弹出的钥匙串对话框中允许访问；"
            "Safari 需在“系统设置 → 隐私与安全性 → 完全磁盘访问权限”中允许终端；也可以先关闭浏览器再试，或换一个浏览器。"
        )
    if "sign in" in low or "not a bot" in low or "login" in low or "members" in low or "age" in low and "confirm" in low:
        if using:
            return f"已在使用 {using} 的 cookies 仍被拒绝：请确认该浏览器已登录 YouTube，并先升级 yt-dlp（pip install -U yt-dlp）。"
        return "YouTube 要求登录验证：在右上角“设置”里把“下载时使用浏览器 cookies”选为已登录 YouTube 的浏览器后重试。"
    if "http error 403" in low:
        return "被 YouTube 拒绝（403）：先升级 yt-dlp（pip install -U yt-dlp）；仍不行时在“设置”里启用浏览器 cookies。"
    return None


def _start_job(key: str, step: str, fn, *args) -> dict:
    with _lock:
        job = JOBS.get(key)
        if job and job["state"] == "running":
            raise HTTPException(409, f"已有任务在运行：{job['step']}")
        job = {
            "step": step,
            "state": "running",
            "progress": 0.0,
            "message": "排队中……",
            "log": [],
            "started": time.time(),
            "finished": None,
        }
        JOBS[key] = job

    def log(msg: str) -> None:
        job["log"].append(msg)
        job["log"] = job["log"][-200:]
        job["message"] = msg

    def progress(value: float) -> None:
        job["progress"] = max(0.0, min(1.0, float(value)))

    def run() -> None:
        try:
            fn(*args, log=log, progress=progress)
            job["state"] = "done"
            job["progress"] = 1.0
        except Exception as exc:  # noqa: BLE001 — 错误显示在页面上
            job["state"] = "error"
            log(f"出错：{exc}")
            hint = _error_hint(str(exc))
            if hint:
                log(f"提示：{hint}")
            traceback.print_exc()
        finally:
            job["finished"] = time.time()

    executor.submit(run)
    return _job_view(key) or {}


# ---------------------------------------------------------------- 频道列表


def _channel_file() -> Path:
    return LIBRARY / "channel.json"


def _refresh_channel(channel_url: str, log, progress) -> None:
    import yt_dlp

    log(f"正在读取频道视频列表：{channel_url}（视频较多时需要几十秒）")
    with yt_dlp.YoutubeDL(_ydl_opts(extract_flat="in_playlist")) as ydl:
        info = ydl.extract_info(channel_url, download=False)
    entries = [e for e in (info.get("entries") or []) if e and e.get("id")]
    videos = [
        {
            "id": e["id"],
            "title": e.get("title") or e["id"],
            "duration": e.get("duration"),
            "view_count": e.get("view_count"),
            "thumbnail": _thumb(e),
        }
        for e in entries
    ]
    _write_json(
        _channel_file(),
        {
            "channel": info.get("channel") or info.get("title"),
            "channel_url": channel_url,
            "fetched_at": time.time(),
            "videos": videos,
        },
    )
    log(f"读取完成：共 {len(videos)} 个视频。")


def _video_status(video_id: str) -> dict:
    vdir = LIBRARY / "videos" / video_id
    sheets = sorted(p.name for p in (vdir / "sheets").glob("sheet_*.png")) if vdir.exists() else []
    return {
        "downloaded": _find_video_file(video_id) is not None,
        "sheets": len(sheets),
        "pdf": (vdir / "output.pdf").exists(),
    }


@app.get("/api/channel")
def get_channel() -> dict:
    data = _read_json(_channel_file(), None)
    if data is None:
        return {"channel": None, "channel_url": DEFAULT_CHANNEL, "fetched_at": None, "videos": [], "job": _job_view("_channel")}
    for v in data["videos"]:
        v["status"] = _video_status(v["id"])
    data["job"] = _job_view("_channel")
    return data


class RefreshBody(BaseModel):
    channel_url: str = DEFAULT_CHANNEL


@app.post("/api/channel/refresh")
def refresh_channel(body: RefreshBody) -> dict:
    url = body.channel_url.strip() or DEFAULT_CHANNEL
    if not re.match(r"^https://(www\.)?youtube\.com/", url):
        raise HTTPException(400, "只支持 youtube.com 的频道地址")
    return _start_job("_channel", "refresh", _refresh_channel, url)


# ---------------------------------------------------------------- 单个视频


class AddBody(BaseModel):
    url: str


@app.post("/api/videos")
def add_video(body: AddBody) -> dict:
    """通过任意 YouTube 链接或视频 ID 添加曲目（不在频道列表里的也可以）。"""
    text = body.url.strip()
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})", text)
    video_id = m.group(1) if m else text
    _check_id(video_id)
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL(_ydl_opts()) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False, process=False)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"无法读取视频信息：{exc}") from exc
    meta = _load_meta(video_id)
    meta.update(
        {
            "id": video_id,
            "title": info.get("title") or video_id,
            "duration": info.get("duration"),
            "thumbnail": f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        }
    )
    _save_meta(video_id, meta)
    return {"id": video_id, "title": meta["title"]}


def _load_meta(video_id: str) -> dict:
    return _read_json(_video_dir(video_id) / "meta.json", {"id": video_id})


def _save_meta(video_id: str, meta: dict) -> None:
    _write_json(_video_dir(video_id) / "meta.json", meta)


def _channel_entry(video_id: str) -> dict | None:
    data = _read_json(_channel_file(), {"videos": []})
    return next((v for v in data["videos"] if v["id"] == video_id), None)


@app.get("/api/videos")
def list_library() -> list[dict]:
    """本地已处理过（有数据目录）的曲目。"""
    out = []
    root = LIBRARY / "videos"
    if root.exists():
        for vdir in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if vdir.is_dir() and VIDEO_ID_RE.match(vdir.name):
                meta = _read_json(vdir / "meta.json", {"id": vdir.name})
                out.append({**meta, "status": _video_status(vdir.name)})
    return out


def _sheet_auto(video_id: str, sheets: list[str], log=None) -> dict | None:
    """按小节号等自动去重的建议（缓存在 meta.json；谱面或算法版本变了才重新分析）。"""
    if not sheets:
        return None
    meta = _load_meta(video_id)
    cached = meta.get("sheet_auto")
    if cached and cached.get("version") == sheet_dedup.VERSION and cached.get("sheets") == sheets:
        return cached
    folder = _video_dir(video_id) / "sheets"
    try:
        result = sheet_dedup.analyze([folder / n for n in sheets])
    except Exception as exc:  # 分析失败不影响使用：用户仍可手动挑选
        if log:
            log(f"自动去重失败（可在下方手动挑选）：{exc}")
        return None
    result["sheets"] = sheets
    meta = _load_meta(video_id)
    meta["sheet_auto"] = result
    _save_meta(video_id, meta)
    return result


@app.get("/api/videos/{video_id}")
def get_video(video_id: str) -> dict:
    vdir = _video_dir(video_id)
    meta = _load_meta(video_id)
    entry = _channel_entry(video_id) or {}
    meta.setdefault("title", entry.get("title", video_id))
    meta.setdefault("duration", entry.get("duration"))
    meta.setdefault("thumbnail", entry.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg")
    meta["pdf_title_default"] = clean_title(meta.get("title") or "")
    sheets = sorted(p.name for p in (vdir / "sheets").glob("sheet_*.png")) if vdir.exists() else []
    video_file = _find_video_file(video_id)
    return {
        **meta,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "video_file": video_file.name if video_file else None,
        "video_dir": str(video_file.parent if video_file else _video_root()),
        "has_audio": _has_audio(video_file) if video_file else False,
        "video_size": video_file.stat().st_size if video_file else None,
        "sheets": sheets,
        "sheet_auto": _sheet_auto(video_id, sheets),
        "pdf": (vdir / "output.pdf").exists(),
        "score": _find_score(video_id),
        "linked_score": _linked_score_of(video_id),
        "job": _job_view(video_id),
    }


def _linked_score_of(video_id: str) -> dict | None:
    for sid, vid in _effective_links().items():
        if vid == video_id:
            return _score_brief(sid)
    return None


def _do_download(video_id: str, log, progress) -> None:
    import yt_dlp

    existing = _find_video_file(video_id)
    if existing:
        log(f"已下载过，无需重复下载：{existing}")
        return
    video_dir = _video_root()
    video_dir.mkdir(parents=True, exist_ok=True)
    res_key = _user_settings()["resolution"]
    res_label, max_h = RESOLUTIONS[res_key]
    # 先下载到临时文件名，完成后再按标题改名
    tmp_prefix = f".dl_{video_id}"
    for old in video_dir.glob(tmp_prefix + ".*"):
        old.unlink(missing_ok=True)

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                progress(d.get("downloaded_bytes", 0) / total)
                job_msg = f"下载中：{d.get('downloaded_bytes', 0) / 1e6:.1f} / {total / 1e6:.1f} MB"
                JOBS[video_id]["message"] = job_msg

    log(f"开始下载视频（分辨率：{res_label}，含音频）到 {video_dir} ……")
    if max_h is None:
        fmt = "bv*+ba/b"
    else:
        # 画面优先 H.264（解码快）+ m4a 音频，合并为 mp4；不满足时退回其他组合
        f = f"[height<={max_h}]"
        fmt = f"bv*{f}[vcodec^=avc1]+ba[ext=m4a]/bv*{f}+ba/b{f}/bv*{f}/b"
    opts = _ydl_opts(
        format=fmt,
        merge_output_format="mp4",
        outtmpl=str(video_dir / (tmp_prefix + ".%(ext)s")),
        noplaylist=True,
        progress_hooks=[hook],
        logger=_YdlLog(log),
    )
    ffmpeg = _find_exe("ffmpeg")
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg  # 合并画面和声音需要；从 Finder 启动时 PATH 里可能没有
    else:
        log("警告：没有找到 ffmpeg，画面和声音无法合并成一个 mp4（brew install ffmpeg）")
    rts = ", ".join(f"{k}（{v['path']}）" for k, v in opts.get("js_runtimes", {}).items())
    log(f"JavaScript 运行环境：{rts or '未找到 deno / node，YouTube 可能拒绝下载'}")
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
    meta = _load_meta(video_id)
    meta.update(
        {
            "id": video_id,
            "title": info.get("title") or meta.get("title") or video_id,
            "duration": info.get("duration"),
            "thumbnail": meta.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
            "downloaded_at": time.time(),
            "resolution": f"{info.get('width')}x{info.get('height')}",
        }
    )
    _save_meta(video_id, meta)
    done = [p for p in video_dir.glob(tmp_prefix + ".*") if p.is_file() and p.suffix not in {".part", ".ytdl"}]
    if not done:
        raise RuntimeError("下载结束但没有找到视频文件")
    tmp = done[0]
    final = video_dir / _target_name(video_id, meta["title"], tmp.suffix.lstrip(".") or "mp4")
    tmp.replace(final)
    _update_downloads(
        video_id,
        {
            "title": meta["title"],
            "file": final.name,
            "path": str(final),
            "size": final.stat().st_size,
            "resolution": meta["resolution"],
            "downloaded_at": meta["downloaded_at"],
        },
    )
    log(f"下载完成：{final}（{final.stat().st_size / 1e6:.1f} MB，{meta['resolution']}）")


@app.post("/api/videos/{video_id}/download")
def download_video(video_id: str) -> dict:
    _check_id(video_id)
    entry = _channel_entry(video_id)
    if entry and not (_video_dir(video_id) / "meta.json").exists():
        _save_meta(video_id, {"id": video_id, "title": entry["title"], "duration": entry.get("duration"), "thumbnail": entry.get("thumbnail")})
    return _start_job(video_id, "download", _do_download, video_id)


_audio_cache: dict[tuple[str, float], bool] = {}


def _has_audio(path: Path) -> bool:
    """视频文件是否包含音轨（按文件路径和修改时间缓存）。"""
    key = (str(path), path.stat().st_mtime)
    if key not in _audio_cache:
        try:
            _audio_cache[key] = "Audio:" in panel_detect._ffmpeg_info(path)
        except RuntimeError:  # 没有 ffmpeg
            _audio_cache[key] = False
    return _audio_cache[key]


@app.get("/api/videos/{video_id}/media")
def get_media(video_id: str) -> FileResponse:
    """播放已下载的视频（支持拖动进度的 Range 请求）。"""
    _check_id(video_id)
    path = _find_video_file(video_id)
    if not path:
        raise HTTPException(404, "视频尚未下载")
    media_type = mimetypes.guess_type(path.name)[0] or "video/mp4"
    return FileResponse(path, media_type=media_type)


@app.get("/api/videos/{video_id}/waveform")
def get_waveform(video_id: str) -> FileResponse:
    """整段音频的波形图（首次请求时用 ffmpeg 生成并缓存）。"""
    import subprocess

    path = _find_video_file(video_id)
    if not path:
        raise HTTPException(404, "视频尚未下载")
    if not _has_audio(path):
        raise HTTPException(404, "该视频文件没有音频")
    out = _video_dir(video_id) / "waveform.png"
    if not out.exists() or out.stat().st_mtime < path.stat().st_mtime:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name("waveform.tmp.png")
        result = subprocess.run(
            [
                shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(path), "-vn",
                "-filter_complex", "aformat=channel_layouts=mono,showwavespic=s=1600x140:scale=sqrt:colors=0x5b6b7a",
                "-frames:v", "1", str(tmp),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0 or not tmp.exists():
            raise HTTPException(500, f"生成波形失败：{result.stderr.strip()[-300:]}")
        tmp.replace(out)
    return FileResponse(out, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.delete("/api/videos/{video_id}/video")
def delete_video_file(video_id: str) -> dict:
    """删除已下载的视频文件以节省空间（谱面图片和 PDF 保留）。"""
    _check_id(video_id)
    job = JOBS.get(video_id)
    if job and job["state"] == "running":
        raise HTTPException(409, "任务运行中，不能删除")
    f = _find_video_file(video_id)
    if f:
        f.unlink(missing_ok=True)
    _update_downloads(video_id, None)
    return {"ok": True}


# ---------------------------------------------------------------- 打开次数（“查看热度”排序）
# library/views.json 记录 {"video:ID" / "score:ID" / "pair:曲谱ID": {"count": 次数, "last": 时间}}

VIEW_KINDS = ("video", "score", "pair")
_views_lock = threading.Lock()


def _views_file() -> Path:
    return LIBRARY / "views.json"


def _load_views() -> dict[str, dict]:
    data = _read_json(_views_file(), {})
    return data if isinstance(data, dict) else {}


def _view_count(views: dict, kind: str, item_id: str) -> int:
    rec = views.get(f"{kind}:{item_id}")
    return int(rec.get("count", 0)) if isinstance(rec, dict) else 0


@app.post("/api/views/{kind}/{item_id}")
def add_view(kind: str, item_id: str) -> dict:
    """在列表里打开一次视频 / 曲谱 / 视频+曲谱，次数加一。"""
    if kind not in VIEW_KINDS:
        raise HTTPException(400, "无效的类型")
    if kind == "video":
        _check_id(item_id)
    else:
        _check_score_id(item_id)
    with _views_lock:
        views = _load_views()
        key = f"{kind}:{item_id}"
        rec = views.get(key) if isinstance(views.get(key), dict) else {}
        rec = {"count": int(rec.get("count", 0)) + 1, "last": time.time()}
        views[key] = rec
        _write_json(_views_file(), views)
    return rec


@app.get("/api/downloads")
def list_downloads() -> dict:
    """下载列表：保存目录与已下载的视频（文件不存在的记录会被清除）。"""
    root = LIBRARY / "videos"
    if root.is_dir():
        known = _load_downloads()
        for d in root.iterdir():
            if d.name not in known and VIDEO_ID_RE.match(d.name):
                _find_video_file(d.name)  # 旧位置的视频会被登记
    items = []
    views = _load_views()
    by_video = {v: s for s, v in _effective_links().items()}
    for vid, entry in sorted(_load_downloads().items(), key=lambda kv: kv[1].get("downloaded_at") or 0, reverse=True):
        if _find_video_file(vid):
            meta = _load_meta(vid)
            items.append(
                {
                    "id": vid,
                    **entry,
                    "duration": meta.get("duration"),
                    "thumbnail": meta.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                    "status": _video_status(vid),
                    "linked_score": _score_brief(by_video[vid]) if vid in by_video else None,
                    "views": _view_count(views, "video", vid),
                }
            )
    return {"video_dir": str(_video_root()), "videos": items}


# ---------------------------------------------------------------- 设置


@app.get("/api/settings")
def get_settings() -> dict:
    cur = _user_settings()
    return {
        "resolution": cur["resolution"],
        "resolution_options": [{"value": k, "label": v[0]} for k, v in RESOLUTIONS.items()],
        "video_dir": str(_video_root()),
        "default_video_dir": str(DEFAULT_VIDEO_DIR),
        "score_dir": str(_score_root()),
        "default_score_dir": str(DEFAULT_SCORE_DIR),
        "dl_dir": str(_dl_root()),
        "default_dl_dir": str(DEFAULT_DL_DIR),
        "port": cur["port"],
        "default_port": DEFAULT_PORT,
        "running_port": SETTINGS.get("running_port"),
        "cookies_browser": cur["cookies_browser"],
        "cookies_options": [{"value": k, "label": v} for k, v in COOKIE_BROWSERS.items()],
        "cookies_cli": SETTINGS.get("cookies_from_browser"),
    }


class SettingsBody(BaseModel):
    resolution: str
    video_dir: str | None = None
    score_dir: str | None = None
    dl_dir: str | None = None
    port: int | None = None
    cookies_browser: str | None = None


def _port_in_use(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def _check_dir_setting(text: str | None, default: Path, label: str) -> str | None:
    """校验目录设置：留空或等于缺省目录返回 None；否则须为完整路径、可创建且可写。"""
    text = (text or "").strip()
    if not text or Path(text).expanduser() == default:
        return None
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise HTTPException(400, f"{label}请填写完整路径，例如 /Users/你的用户名/Documents/GuitarTab")
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".gte_write_test"
        probe.write_text("ok")
        probe.unlink()
    except OSError as exc:
        raise HTTPException(400, f"{label}无法创建或没有写入权限：{exc}") from exc
    return str(path.resolve())


@app.put("/api/settings")
def put_settings(body: SettingsBody) -> dict:
    """改目录只影响之后新保存的文件；已有文件按记录的完整路径照常使用。"""
    if body.resolution not in RESOLUTIONS:
        raise HTTPException(400, "无效的分辨率选项")
    new = _user_settings()
    new["resolution"] = body.resolution
    new["video_dir"] = _check_dir_setting(body.video_dir, DEFAULT_VIDEO_DIR, "视频保存目录")
    new["score_dir"] = _check_dir_setting(body.score_dir, DEFAULT_SCORE_DIR, "曲谱保存目录")
    new["dl_dir"] = _check_dir_setting(body.dl_dir, DEFAULT_DL_DIR, "视频下载目录")
    if body.port is not None:
        if not 1024 <= body.port <= 65535:
            raise HTTPException(400, "端口号请填写 1024～65535 之间的数字")
        if body.port != SETTINGS.get("running_port") and _port_in_use(body.port):
            raise HTTPException(400, f"端口 {body.port} 已被其他程序占用，请换一个")
        new["port"] = body.port
    if body.cookies_browser is not None:
        if body.cookies_browser not in COOKIE_BROWSERS:
            raise HTTPException(400, "无效的浏览器选项")
        new["cookies_browser"] = body.cookies_browser
    _write_json(_settings_file(), new)
    return get_settings()


class ExtractBody(BaseModel):
    fps: float = Field(2.0, gt=0, le=10)
    threshold: int = Field(6, ge=0, le=40)
    start: str | None = None
    end: str | None = None
    crop: str | None = None
    min_stable: int = Field(2, ge=1, le=10)


def _valid_time(t: str | None) -> str | None:
    if t is None or not t.strip():
        return None
    t = t.strip()
    if not re.match(r"^\d{1,2}(:\d{1,2}){0,2}(\.\d+)?$", t):
        raise HTTPException(400, f"时间格式不对：{t}（例：00:03:53）")
    return t


def _do_extract(video_id: str, body: dict, log, progress) -> None:
    vdir = _video_dir(video_id)
    video = _find_video_file(video_id)
    if not video:
        raise RuntimeError("请先下载视频")
    work = vdir / "work"
    if work.exists():
        shutil.rmtree(work)
    # 进度：识别面板约占 15%，抽帧 70%，去重 15%
    progress(0.02)

    def frame_progress(v: float) -> None:
        progress(0.15 + 0.7 * v)

    kept, info = tab_snap.snap_video(
        video,
        work,
        start=body.get("start"),
        end=body.get("end"),
        fps=body["fps"],
        crop=body.get("crop"),
        threshold=body["threshold"],
        min_stable=body["min_stable"],
        log=log,
        progress=frame_progress,
    )
    if not kept:
        raise RuntimeError("没有提取到谱面，请检查起止时间或手动指定裁切区域")
    sheets = vdir / "sheets"
    if sheets.exists():
        shutil.rmtree(sheets)
    (work / "sheets").rename(sheets)
    shutil.rmtree(work, ignore_errors=True)
    (vdir / "output.pdf").unlink(missing_ok=True)
    meta = _load_meta(video_id)
    meta["extract"] = {**info, "params": body, "at": time.time()}
    _save_meta(video_id, meta)
    log("按左上角小节号自动去重……")
    names = sorted(p.name for p in sheets.glob("sheet_*.png"))
    auto = _sheet_auto(video_id, names, log=log)
    if auto:
        dup = len(auto["dup_of"])
        blur = len(auto["excluded"]) - dup
        how = "按小节号" if auto["numbered"] else "谱面上没有找到小节号，只检查了模糊画面"
        log(f"自动去重完成（{how}）：建议保留 {len(names) - len(auto['excluded'])} 行，"
            f"排除重复 {dup} 张、模糊 {blur} 张；可在下方手动调整。")


@app.post("/api/videos/{video_id}/extract")
def extract(video_id: str, body: ExtractBody) -> dict:
    _check_id(video_id)
    params = body.model_dump()
    params["start"] = _valid_time(body.start)
    params["end"] = _valid_time(body.end)
    if body.crop and not re.match(r"^[\w*+\-/().,: ]+$", body.crop):
        raise HTTPException(400, "裁切参数格式不对（例：iw:ih*0.4:0:ih*0.6）")
    params["crop"] = body.crop.strip() if body.crop and body.crop.strip() else None
    return _start_job(video_id, "extract", _do_extract, video_id, params)


@app.get("/api/videos/{video_id}/sheets/{name}")
def get_sheet(video_id: str, name: str) -> FileResponse:
    if not SHEET_RE.match(name):
        raise HTTPException(400, "无效的文件名")
    path = _video_dir(video_id) / "sheets" / name
    if not path.exists():
        raise HTTPException(404, "图片不存在")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


class PdfOptions(BaseModel):
    clean_highlight: bool = PDF_FACTORY_DEFAULTS["clean_highlight"]
    landscape: bool = PDF_FACTORY_DEFAULTS["landscape"]
    margin_mm: float = Field(PDF_FACTORY_DEFAULTS["margin_mm"], ge=0, le=50)
    margin_top_mm: float = Field(PDF_FACTORY_DEFAULTS["margin_top_mm"], ge=0, le=80)
    margin_bottom_mm: float = Field(PDF_FACTORY_DEFAULTS["margin_bottom_mm"], ge=0, le=80)
    gap_mm: float = Field(PDF_FACTORY_DEFAULTS["gap_mm"], ge=0, le=50)
    per_page: int = Field(PDF_FACTORY_DEFAULTS["per_page"], ge=0, le=20)
    dpi: float = Field(PDF_FACTORY_DEFAULTS["dpi"], ge=72, le=400)


class PdfBody(PdfOptions):
    sheets: list[str]
    title: str | None = None


def _pdf_defaults() -> dict:
    saved = _user_settings().get("pdf_defaults")
    if isinstance(saved, dict):
        try:
            return PdfOptions(**{**PDF_FACTORY_DEFAULTS, **saved}).model_dump()
        except ValueError:
            pass  # 记录损坏时退回出厂值
    return dict(PDF_FACTORY_DEFAULTS)


@app.get("/api/pdf-defaults")
def get_pdf_defaults() -> dict:
    return {"defaults": _pdf_defaults(), "factory": PDF_FACTORY_DEFAULTS,
            "saved": isinstance(_user_settings().get("pdf_defaults"), dict)}


@app.put("/api/pdf-defaults")
def put_pdf_defaults(body: PdfOptions) -> dict:
    """“保存为默认”：之后打开网页时 PDF 参数用这组值。"""
    new = _user_settings()
    new["pdf_defaults"] = body.model_dump()
    _write_json(_settings_file(), new)
    return get_pdf_defaults()


@app.delete("/api/pdf-defaults")
def delete_pdf_defaults() -> dict:
    """恢复出厂默认值。"""
    new = _user_settings()
    new["pdf_defaults"] = None
    _write_json(_settings_file(), new)
    return get_pdf_defaults()


def _do_pdf(video_id: str, body: dict, log, progress) -> None:
    vdir = _video_dir(video_id)
    images = [vdir / "sheets" / n for n in body["sheets"]]
    log(f"正在生成 A4 PDF：{len(images)} 行谱面……")
    progress(0.1)
    out = vdir / "output.pdf"
    tmp = vdir / "output.pdf.tmp"
    dedup_tabs.export_pdf(
        images=images,
        output_pdf=tmp,
        dpi=body["dpi"],
        clean_highlight=body["clean_highlight"],
        a4_layout=True,
        margin_mm=body["margin_mm"],
        margin_top_mm=body["margin_top_mm"],
        margin_bottom_mm=body["margin_bottom_mm"],
        gap_mm=body["gap_mm"],
        per_page=body["per_page"],
        landscape=body["landscape"],
        title=body.get("title"),
    )
    tmp.replace(out)
    meta = _load_meta(video_id)
    meta["pdf_info"] = {"params": body, "at": time.time()}
    _save_meta(video_id, meta)
    log(f"PDF 已生成（{out.stat().st_size / 1e6:.1f} MB）")


@app.post("/api/videos/{video_id}/pdf")
def make_pdf(video_id: str, body: PdfBody) -> dict:
    vdir = _video_dir(video_id)
    if not body.sheets:
        raise HTTPException(400, "请至少保留一行谱面")
    for n in body.sheets:
        if not SHEET_RE.match(n) or not (vdir / "sheets" / n).exists():
            raise HTTPException(400, f"谱面不存在：{n}")
    return _start_job(video_id, "pdf", _do_pdf, video_id, body.model_dump())


def _pdf_filename(video_id: str) -> str:
    meta = _load_meta(video_id)
    title = (meta.get("pdf_info") or {}).get("params", {}).get("title") or clean_title(meta.get("title") or video_id)
    safe = re.sub(r'[\\/:*?"<>|]+', "_", title).strip() or video_id
    return f"{safe}.pdf"


@app.get("/api/videos/{video_id}/pdf")
def get_pdf(video_id: str, download: bool = False) -> FileResponse:
    path = _video_dir(video_id) / "output.pdf"
    if not path.exists():
        raise HTTPException(404, "还没有生成 PDF")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=_pdf_filename(video_id),
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "no-cache"},
    )


# ---------------------------------------------------------------- 我的曲谱
# library/scores.json 记录 {视频ID: {title, file, path, pages, size, saved_at}}；每个视频保留一份曲谱，
# 再次保存会覆盖。PDF 文件本身放在 savedScores/，可直接在文件管理器里找到。

_score_lock = threading.Lock()


def _check_score_id(score_id: str) -> str:
    if not SCORE_ID_RE.match(score_id):
        raise HTTPException(400, "无效的曲谱 ID")
    return score_id


def _scores_file() -> Path:
    return LIBRARY / "scores.json"


def _load_scores() -> dict[str, dict]:
    data = _read_json(_scores_file(), {})
    return data if isinstance(data, dict) else {}


def _update_scores(video_id: str, entry: dict | None) -> None:
    with _score_lock:
        data = _load_scores()
        if entry is None:
            data.pop(video_id, None)
        else:
            data[video_id] = entry
        _write_json(_scores_file(), data)


def _find_score(video_id: str) -> dict | None:
    """返回已保存的曲谱记录；PDF 被手动删掉时清掉这条记录。"""
    entry = _load_scores().get(video_id)
    if entry and Path(entry.get("path") or "").is_file():
        return {"id": video_id, **entry}
    if entry:
        _update_scores(video_id, None)
    return None


class SaveScoreBody(BaseModel):
    title: str | None = None


def _store_score(score_id: str, src: Path, title: str, extra: dict) -> dict:
    """把 PDF 保存到“我的曲谱”：每个 ID 保留一份，再次保存覆盖；与其他曲谱重名时文件名加 ID。"""
    score_dir = _score_root()
    score_dir.mkdir(parents=True, exist_ok=True)
    old = _find_score(score_id)
    if old and old.get("renamed"):
        # 用户在“我的曲谱”里改过文件名：沿用改过的名字和位置，只更新内容
        target = Path(old["path"])
        title = old["title"]
    else:
        base = _safe_filename(title)
        target = score_dir / f"{base}.pdf"
        if target.exists() and not (old and Path(old["path"]) == target):
            target = score_dir / f"{base} [{score_id}].pdf"
    tmp = target.with_name(target.name + ".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(target)
    if old and Path(old["path"]) != target:
        Path(old["path"]).unlink(missing_ok=True)  # 标题或目录变了：删掉旧文件
    try:
        from pypdf import PdfReader

        pages = len(PdfReader(str(target)).pages)
    except Exception:  # noqa: BLE001 — 页数只用于显示
        pages = None
    entry = {
        "title": title,
        **extra,
        **({"renamed": True} if old and old.get("renamed") else {}),
        "file": target.name,
        "path": str(target),
        "pages": pages,
        "size": target.stat().st_size,
        "saved_at": time.time(),
    }
    _update_scores(score_id, entry)
    return {"id": score_id, **entry}


@app.post("/api/videos/{video_id}/save-score")
def save_score(video_id: str, body: SaveScoreBody) -> dict:
    src = _video_dir(video_id) / "output.pdf"
    if not src.exists():
        raise HTTPException(400, "请先生成 PDF")
    meta = _load_meta(video_id)
    title = (body.title or "").strip() or (meta.get("pdf_info") or {}).get("params", {}).get("title") or clean_title(
        meta.get("title") or video_id
    )
    extra = {
        "source": "video",
        "video_title": meta.get("title"),
        "thumbnail": meta.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
    }
    return _store_score(video_id, src, title, extra)


@app.get("/api/scores")
def list_scores() -> dict:
    items = [s for vid in list(_load_scores()) if (s := _find_score(vid))]
    links = _effective_links()
    views = _load_views()
    for it in items:
        vid = links.get(it["id"])
        it["linked_video"] = _video_brief(vid) if vid else None
        it["views"] = _view_count(views, "score", it["id"])
    items.sort(key=lambda e: e.get("saved_at") or 0, reverse=True)
    return {"score_dir": str(_score_root()), "scores": items}


@app.get("/api/scores/{video_id}/pdf")
def get_score_pdf(video_id: str, download: bool = False) -> FileResponse:
    _check_score_id(video_id)
    score = _find_score(video_id)
    if not score:
        raise HTTPException(404, "曲谱不存在")
    return FileResponse(
        score["path"],
        media_type="application/pdf",
        filename=score["file"],
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "no-cache"},
    )


INVALID_NAME_CHARS = '\\/:*?"<>|'


class RenameScoreBody(BaseModel):
    name: str


@app.put("/api/scores/{score_id}/rename")
def rename_score(score_id: str, body: RenameScoreBody) -> dict:
    """重命名曲谱：直接改磁盘上的 PDF 文件名（在原目录内），列表里显示的名字同步更新。"""
    _check_score_id(score_id)
    score = _find_score(score_id)
    if not score:
        raise HTTPException(404, "曲谱不存在")
    name = (body.name or "").strip()
    if name.lower().endswith(".pdf"):
        name = name[:-4].rstrip()
    if not name:
        raise HTTPException(400, "文件名不能为空")
    if any(c in INVALID_NAME_CHARS for c in name) or any(ord(c) < 32 for c in name):
        raise HTTPException(400, '文件名不能包含这些字符：\\ / : * ? " < > |')
    if name.startswith("."):
        raise HTTPException(400, "文件名不能以“.”开头（会变成隐藏文件）")
    if len(name.encode("utf-8")) > 240:
        raise HTTPException(400, "文件名太长")
    old = Path(score["path"])
    target = old.with_name(f"{name}.pdf")
    if target != old:
        # macOS 默认不区分大小写：只改大小写时 target 也“存在”，但其实是同一个文件
        if target.exists() and not target.samefile(old):
            raise HTTPException(409, f"目录里已有同名文件：{target.name}")
        tmp = old.with_name(f".rename_{score_id}.pdf")
        old.rename(tmp)
        tmp.rename(target)
    entry = {k: v for k, v in score.items() if k != "id"}
    entry.update({"title": name, "file": target.name, "path": str(target), "renamed": True})
    _update_scores(score_id, entry)
    return {"id": score_id, **entry}


@app.delete("/api/scores/{video_id}")
def delete_score(video_id: str) -> dict:
    _check_score_id(video_id)
    score = _find_score(video_id)
    if score:
        Path(score["path"]).unlink(missing_ok=True)
    _update_scores(video_id, None)
    _set_link(video_id, None, forget=True)
    return {"ok": True}


# ---------------------------------------------------------------- 曲谱与视频的连接（一对一）
# library/links.json 只记录用户手动设置过的连接：{曲谱ID: 视频ID 或 null（已解除）}。
# 没有记录的“视频曲谱”（ID 就是视频 ID）自动连接到它的原视频，除非那个视频已被手动连接到别的曲谱。

_link_lock = threading.Lock()


def _links_file() -> Path:
    return LIBRARY / "links.json"


def _explicit_links() -> dict[str, str | None]:
    data = _read_json(_links_file(), {})
    return data if isinstance(data, dict) else {}


def _effective_links() -> dict[str, str]:
    """当前生效的连接 {曲谱ID: 视频ID}。"""
    explicit = _explicit_links()
    scores = _load_scores()
    result: dict[str, str] = {}
    used: set[str] = set()
    for sid, vid in explicit.items():
        if vid and sid in scores and vid not in used:
            result[sid] = vid
            used.add(vid)
    for sid in scores:
        if sid not in explicit and VIDEO_ID_RE.match(sid) and sid not in used:
            result[sid] = sid
            used.add(sid)
    return result


def _set_link(score_id: str, video_id: str | None, forget: bool = False) -> None:
    """设置连接；同一个视频原来连着的其他曲谱会被解除（保持一对一）。forget=True 时删除记录（曲谱被删除）。"""
    with _link_lock:
        explicit = _explicit_links()
        if forget:
            explicit.pop(score_id, None)
        else:
            if video_id:
                for sid, vid in _effective_links().items():
                    if vid == video_id and sid != score_id:
                        explicit[sid] = None
            explicit[score_id] = video_id
        _write_json(_links_file(), explicit)


def _video_brief(video_id: str) -> dict:
    meta = _load_meta(video_id) if (LIBRARY / "videos" / video_id).is_dir() else {}
    entry = _load_downloads().get(video_id) or {}
    ch = _channel_entry(video_id) or {}
    return {
        "id": video_id,
        "title": meta.get("title") or entry.get("title") or ch.get("title") or video_id,
        "thumbnail": meta.get("thumbnail") or ch.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        "duration": meta.get("duration") or ch.get("duration"),
        "downloaded": _find_video_file(video_id) is not None,
    }


def _score_brief(score_id: str) -> dict | None:
    sc = _find_score(score_id)
    if not sc:
        return None
    return {k: sc.get(k) for k in ("id", "title", "file", "pages", "thumbnail", "saved_at", "source")}


@app.get("/api/links")
def list_links() -> dict:
    """所有已连接的“视频 + 曲谱”。"""
    pairs = []
    views = _load_views()
    for sid, vid in _effective_links().items():
        sc = _score_brief(sid)
        if sc:
            pairs.append({"score": sc, "video": _video_brief(vid), "views": _view_count(views, "pair", sid)})
    pairs.sort(key=lambda p: p["score"].get("saved_at") or 0, reverse=True)
    return {"pairs": pairs}


class LinkBody(BaseModel):
    score_id: str
    video_id: str | None = None


@app.put("/api/links")
def put_link(body: LinkBody) -> dict:
    """连接曲谱与视频（video_id 为空表示解除）。"""
    _check_score_id(body.score_id)
    if not _find_score(body.score_id):
        raise HTTPException(404, "曲谱不存在")
    if body.video_id:
        _check_id(body.video_id)
        if not _find_video_file(body.video_id):
            raise HTTPException(400, "只能连接已下载的视频")
    _set_link(body.score_id, body.video_id or None)
    vid = _effective_links().get(body.score_id)
    return {"score_id": body.score_id, "video": _video_brief(vid) if vid else None}


# ---------------------------------------------------------------- PDF 清晰化工具
# 每次上传一个工作目录 library/enhance/<12 位 ID>/：source.pdf（原文件）、extract.pdf（选中页面）、
# result.pdf（清晰化结果）、thumbs/（缩略图缓存）、meta.json。

MAX_UPLOAD = 300 * 1024 * 1024


def _enh_dir(eid: str) -> Path:
    if not ENHANCE_ID_RE.match(eid):
        raise HTTPException(400, "无效的任务 ID")
    d = LIBRARY / "enhance" / eid
    if not (d / "source.pdf").exists():
        raise HTTPException(404, "文件不存在，请重新选择 PDF")
    return d


def _enh_meta(eid: str) -> dict:
    return _read_json(_enh_dir(eid) / "meta.json", {})


def _enh_view(eid: str) -> dict:
    d = _enh_dir(eid)
    meta = _enh_meta(eid)
    return {
        "id": eid,
        **meta,
        "extracted": (d / "extract.pdf").exists(),
        "result": (d / "result.pdf").exists(),
        "score": _find_score(f"pdf_{eid}"),
        "job": _job_view(f"enh_{eid}"),
    }


@app.post("/api/enhance/upload")
async def enhance_upload(request: Request, name: str = "score.pdf") -> dict:
    """上传 PDF（请求体就是文件内容），返回任务 ID 和页数。"""
    import uuid

    data = await request.body()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "文件太大（超过 300 MB）")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "不是 PDF 文件")
    eid = uuid.uuid4().hex[:12]
    d = LIBRARY / "enhance" / eid
    d.mkdir(parents=True, exist_ok=True)
    (d / "source.pdf").write_bytes(data)
    try:
        pages = pdf_enhance.page_count(d / "source.pdf")
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, f"无法读取这个 PDF：{exc}") from exc
    name = Path(name).name or "score.pdf"
    _write_json(d / "meta.json", {"name": name, "pages": pages, "uploaded_at": time.time()})
    return _enh_view(eid)


@app.get("/api/enhance")
def enhance_list() -> list[dict]:
    """最近上传过的 PDF（可重新打开继续处理）。"""
    root = LIBRARY / "enhance"
    out = []
    if root.is_dir():
        for d in root.iterdir():
            if ENHANCE_ID_RE.match(d.name) and (d / "source.pdf").exists():
                out.append({"id": d.name, **_read_json(d / "meta.json", {})})
    out.sort(key=lambda m: m.get("uploaded_at") or 0, reverse=True)
    return out[:30]


@app.get("/api/enhance/{eid}")
def enhance_get(eid: str) -> dict:
    return _enh_view(eid)


@app.delete("/api/enhance/{eid}")
def enhance_delete(eid: str) -> dict:
    """删除工作目录（已保存到“我的曲谱”的文件不受影响）。"""
    shutil.rmtree(_enh_dir(eid), ignore_errors=True)
    return {"ok": True}


def _png(img) -> Response:
    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/enhance/{eid}/thumb/{page}")
def enhance_thumb(eid: str, page: int, w: int = 240, src: str = "source") -> FileResponse:
    """页面缩略图（page 从 1 开始）；src=source 原文件，src=extract 提取后的文件，src=result 处理结果。"""
    d = _enh_dir(eid)
    if src not in {"source", "extract", "result"}:
        raise HTTPException(400, "无效的来源")
    pdf = d / f"{src}.pdf"
    if not pdf.exists():
        raise HTTPException(404, "文件不存在")
    w = max(60, min(2400, w))
    cache = d / "thumbs" / f"{src}_{page}_{w}_{int(pdf.stat().st_mtime)}.png"
    if not cache.exists():
        total = pdf_enhance.page_count(pdf)
        if not 1 <= page <= total:
            raise HTTPException(404, "页码超出范围")
        cache.parent.mkdir(parents=True, exist_ok=True)
        pdf_enhance.render_page(pdf, page - 1, w).save(cache, format="PNG")
    return FileResponse(cache, media_type="image/png", headers={"Cache-Control": "max-age=3600"})


class ExtractPagesBody(BaseModel):
    pages: str


@app.post("/api/enhance/{eid}/extract")
def enhance_extract(eid: str, body: ExtractPagesBody) -> dict:
    d = _enh_dir(eid)
    meta = _enh_meta(eid)
    try:
        pages = pdf_enhance.parse_pages(body.pages, meta.get("pages") or pdf_enhance.page_count(d / "source.pdf"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    pdf_enhance.extract_pages(d / "source.pdf", pages, d / "extract.pdf")
    (d / "result.pdf").unlink(missing_ok=True)
    meta.update({"selected": [p + 1 for p in pages], "selected_text": body.pages, "extracted_at": time.time()})
    _write_json(d / "meta.json", meta)
    return _enh_view(eid)


class EnhanceOptions(BaseModel):
    dpi: int = Field(300, ge=100, le=600)
    remove_color: bool = True
    strength: int = Field(0, ge=-40, le=40)


@app.get("/api/enhance/{eid}/preview/{page}")
def enhance_preview(eid: str, page: int, dpi: int = 300, remove_color: bool = True, strength: int = 0, w: int = 1400):
    """预览提取后第 page 页（从 1 开始）的清晰化效果，返回宽度为 w 的 PNG。"""
    d = _enh_dir(eid)
    pdf = d / "extract.pdf"
    if not pdf.exists():
        raise HTTPException(400, "请先提取页面")
    total = pdf_enhance.page_count(pdf)
    if not 1 <= page <= total:
        raise HTTPException(404, "页码超出范围")
    opts = EnhanceOptions(dpi=dpi, remove_color=remove_color, strength=strength)
    size = pdf_enhance.page_size_pt(pdf, page - 1)
    img = pdf_enhance.page_source_image(pdf, page - 1)
    out = pdf_enhance.enhance_image(
        img, target_width=int(size[0] / 72 * opts.dpi), remove_color=opts.remove_color, strength=opts.strength
    )
    w = max(200, min(4000, w))
    if out.width > w:
        from PIL import Image

        out = out.resize((w, round(out.height * w / out.width)), Image.Resampling.LANCZOS)
    return _png(out)


def _do_enhance(eid: str, opts: dict, log, progress) -> None:
    d = _enh_dir(eid)
    src = d / "extract.pdf"
    n = pdf_enhance.page_count(src)
    log(f"正在清晰化 {n} 页（{opts['dpi']} DPI）……")
    tmp = d / "result.tmp.pdf"
    pdf_enhance.enhance_pdf(
        src, tmp, dpi=opts["dpi"], remove_color=opts["remove_color"], strength=opts["strength"], progress=progress
    )
    tmp.replace(d / "result.pdf")
    meta = _enh_meta(eid)
    meta["enhance"] = {**opts, "at": time.time()}
    _write_json(d / "meta.json", meta)
    log(f"完成：{n} 页，{(d / 'result.pdf').stat().st_size / 1e6:.1f} MB")


@app.post("/api/enhance/{eid}/run")
def enhance_run(eid: str, body: EnhanceOptions) -> dict:
    d = _enh_dir(eid)
    if not (d / "extract.pdf").exists():
        raise HTTPException(400, "请先提取页面")
    _start_job(f"enh_{eid}", "enhance", _do_enhance, eid, body.model_dump())
    return _enh_view(eid)


@app.get("/api/enhance/{eid}/file/{kind}")
def enhance_file(eid: str, kind: str, download: bool = False) -> FileResponse:
    """下载/查看 extract（提取的页面）或 result（清晰化结果）。"""
    d = _enh_dir(eid)
    if kind not in {"extract", "result"}:
        raise HTTPException(400, "无效的文件类型")
    path = d / f"{kind}.pdf"
    if not path.exists():
        raise HTTPException(404, "文件不存在")
    stem = Path(_enh_meta(eid).get("name") or "score").stem
    filename = f"{stem}_{'提取' if kind == 'extract' else '清晰化'}.pdf"
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=filename,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/api/enhance/{eid}/save")
def enhance_save(eid: str, body: SaveScoreBody) -> dict:
    d = _enh_dir(eid)
    src = d / "result.pdf"
    if not src.exists():
        raise HTTPException(400, "请先生成清晰化 PDF")
    meta = _enh_meta(eid)
    title = (body.title or "").strip() or Path(meta.get("name") or "score").stem
    extra = {"source": "pdf", "source_name": meta.get("name"), "thumbnail": f"/api/enhance/{eid}/thumb/1?w=320&src=result"}
    return _store_score(f"pdf_{eid}", src, title, extra)

# ---------------------------------------------------------------- 视频下载（任意 YouTube / Bilibili 链接）
# 与 SKY GUITAR 曲目分开：文件保存到 _dl_root()，记录在 library/dl_history.json。

DL_ID_RE = re.compile(r"^dl_[0-9a-f]{12}$")
DL_SITES = {
    "youtube": ("YouTube", ("youtube.com", "youtu.be", "youtube-nocookie.com")),
    "bilibili": ("Bilibili", ("bilibili.com", "b23.tv", "bilibili.tv")),
}
# 下载格式：“best”（尽可能高）、“audio”（只要音频），或数字（画面高度，如 "1080"），由解析结果给出
DL_FORMAT_RE = re.compile(r"^(best|audio|\d{3,4})$")


def _dl_format_label(fmt_key: str) -> str:
    if fmt_key == "best":
        return "视频 · 尽可能高"
    if fmt_key == "audio":
        return "只要音频"
    return f"视频 · {fmt_key}p"


def _probe_formats(info: dict) -> dict:
    """从 yt-dlp 的解析结果整理出可选的分辨率（每个高度一项）和音频选项。"""
    fmts = info.get("formats") or []

    def size(f: dict) -> float | None:
        v = f.get("filesize") or f.get("filesize_approx")
        if v:
            return float(v)
        if f.get("tbr") and info.get("duration"):
            return f["tbr"] * 1000 / 8 * info["duration"]
        return None

    audios = [f for f in fmts if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none")]
    best_audio = max(audios, key=lambda f: f.get("abr") or f.get("tbr") or 0, default=None)
    audio_size = size(best_audio) if best_audio else None
    by_h: dict[int, dict] = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        # 竖屏视频以短边为准（如 1080x1920 记为 1080p）
        w = f.get("width") or 0
        key = min(h, w) if w else h
        cur = by_h.get(key)
        if cur is None or (f.get("tbr") or 0) > (cur.get("tbr") or 0):
            by_h[key] = f
    options = []
    for h in sorted(by_h, reverse=True):
        f = by_h[h]
        vs = size(f)
        has_audio = f.get("acodec") not in (None, "none")
        total = (vs or 0) + (0 if has_audio else (audio_size or 0)) if vs else None
        fps = f.get("fps")
        options.append(
            {
                "value": str(h),
                "height": h,
                "label": f"{h}p" + (f"{round(fps)}" if fps and fps > 30 else ""),
                "size": total,
                "ext": "mp4",
            }
        )
    if best_audio:
        options.append(
            {"value": "audio", "height": None, "label": "只要音频", "size": audio_size, "ext": best_audio.get("ext") or "m4a"}
        )
    if not options:
        options.append({"value": "best", "height": None, "label": "默认格式", "size": None, "ext": info.get("ext") or "mp4"})
    return {"options": options}
dl_executor = ThreadPoolExecutor(max_workers=2)  # 不占用提取谱面的线程
_dl_hist_lock = threading.Lock()


def _dl_history_file() -> Path:
    return LIBRARY / "dl_history.json"


def _dl_history() -> dict[str, dict]:
    data = _read_json(_dl_history_file(), {})
    return data if isinstance(data, dict) else {}


def _dl_update(dl_id: str, patch: dict | None) -> None:
    with _dl_hist_lock:
        hist = _dl_history()
        if patch is None:
            hist.pop(dl_id, None)
        else:
            hist[dl_id] = {**hist.get(dl_id, {}), **patch}
        _write_json(_dl_history_file(), hist)


def _dl_site(url: str) -> str | None:
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    for key, (_, domains) in DL_SITES.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return key
    return None


def _dl_check(dl_id: str) -> str:
    if not DL_ID_RE.match(dl_id):
        raise HTTPException(400, "无效的下载记录 ID")
    return dl_id


def _dl_file(entry: dict) -> Path | None:
    path = entry.get("path")
    if path and Path(path).is_file():
        return Path(path)
    return None


def _dl_view(dl_id: str, entry: dict) -> dict:
    f = _dl_file(entry)
    return {
        "id": dl_id,
        **{k: entry.get(k) for k in ("url", "site", "format", "title", "uploader", "duration", "thumbnail", "created_at", "finished_at", "resolution")},
        "site_label": DL_SITES.get(entry.get("site") or "", ("",))[0],
        "format_label": _dl_format_label(entry.get("format") or "best"),
        "file": f.name if f else entry.get("file"),
        "path": str(f) if f else entry.get("path"),
        "exists": f is not None,
        "size": f.stat().st_size if f else entry.get("size"),
        "job": _job_view(dl_id),
        # 没有任务在跑、文件也不在：上次出错，或服务重启时被中断
        "state": "done" if f else ("error" if entry.get("state") == "error" else "interrupted"),
        "error": entry.get("error"),
    }


def _dl_format_spec(fmt_key: str) -> str:
    if fmt_key == "audio":
        return "ba[ext=m4a]/ba/b"
    if fmt_key == "best" or not fmt_key.isdigit():
        return "bv*+ba/b"
    h = int(fmt_key)
    # 先要求正好这个高度（竖屏视频按宽度），找不到时退回不超过它的最高画质
    exact = f"[height={h}]"
    exact_w = f"[width={h}]"
    upto = f"[height<={h}]"
    return (
        f"bv*{exact}[vcodec^=avc1]+ba[ext=m4a]/bv*{exact}+ba/b{exact}/"
        f"bv*{exact_w}+ba/b{exact_w}/"
        f"bv*{upto}+ba/b{upto}/bv*+ba/b"
    )


def _do_general_download(dl_id: str, url: str, fmt_key: str, log, progress) -> None:
    import yt_dlp

    entry = _dl_history().get(dl_id, {})
    target = _dl_root()
    target.mkdir(parents=True, exist_ok=True)
    label = _dl_format_label(fmt_key)
    tmp_prefix = f".{dl_id}"
    for old in target.glob(tmp_prefix + ".*"):
        old.unlink(missing_ok=True)

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            got = d.get("downloaded_bytes", 0)
            if total:
                progress(got / total)
                JOBS[dl_id]["message"] = f"下载中：{got / 1e6:.1f} / {total / 1e6:.1f} MB"
            else:
                JOBS[dl_id]["message"] = f"下载中：{got / 1e6:.1f} MB"
        elif d.get("status") == "finished":
            JOBS[dl_id]["message"] = "下载完成，正在合并 / 整理文件……"

    opts = _ydl_opts(
        format=_dl_format_spec(fmt_key),
        outtmpl=str(target / (tmp_prefix + ".%(ext)s")),
        noplaylist=True,
        progress_hooks=[hook],
        logger=_YdlLog(log),
    )
    if fmt_key != "audio":
        opts["merge_output_format"] = "mp4"
    ffmpeg = _find_exe("ffmpeg")
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    else:
        log("警告：没有找到 ffmpeg，画面和声音无法合并成一个 mp4")
    if entry.get("site") == "youtube":
        rts = ", ".join(f"{k}（{v['path']}）" for k, v in opts.get("js_runtimes", {}).items())
        log(f"JavaScript 运行环境：{rts or '未找到 deno / node，YouTube 可能拒绝下载'}")
    log(f"开始下载（{label}）到 {target} ……")
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    if info.get("_type") == "playlist" and info.get("entries"):
        info = next((e for e in info["entries"] if e), info)
    title = info.get("title") or entry.get("title") or dl_id
    done = [p for p in target.glob(tmp_prefix + ".*") if p.is_file() and p.suffix not in {".part", ".ytdl"}]
    if not done:
        raise RuntimeError("下载结束但没有找到文件")
    tmp = max(done, key=lambda p: p.stat().st_size)
    ext = tmp.suffix.lstrip(".") or "mp4"
    base = _safe_filename(title)
    final = target / f"{base}.{ext}"
    if final.exists():
        final = target / f"{base} [{info.get('id') or dl_id}].{ext}"
    n = 2
    while final.exists():
        final = target / f"{base} ({n}).{ext}"
        n += 1
    tmp.replace(final)
    for left in target.glob(tmp_prefix + ".*"):
        left.unlink(missing_ok=True)
    w, h = info.get("width"), info.get("height")
    _dl_update(
        dl_id,
        {
            "title": title,
            "uploader": info.get("uploader") or info.get("channel"),
            "duration": info.get("duration"),
            "thumbnail": info.get("thumbnail") or entry.get("thumbnail"),
            "file": final.name,
            "path": str(final),
            "size": final.stat().st_size,
            "resolution": f"{w}x{h}" if w and h else None,
            "finished_at": time.time(),
        },
    )
    log(f"下载完成：{final}（{final.stat().st_size / 1e6:.1f} MB）")


def _submit_dl(dl_id: str, url: str, fmt_key: str) -> None:
    """与 _start_job 相同的任务记录，但放进单独的线程池。"""
    job = {
        "step": "download",
        "state": "running",
        "progress": 0.0,
        "message": "排队中……",
        "log": [],
        "started": time.time(),
        "finished": None,
    }
    with _lock:
        old = JOBS.get(dl_id)
        if old and old["state"] == "running":
            raise HTTPException(409, "这个链接正在下载")
        JOBS[dl_id] = job

    def log(msg: str) -> None:
        job["log"] = (job["log"] + [msg])[-200:]
        job["message"] = msg

    def progress(value: float) -> None:
        job["progress"] = max(0.0, min(1.0, float(value)))

    def run() -> None:
        try:
            _do_general_download(dl_id, url, fmt_key, log=log, progress=progress)
            job["state"] = "done"
            job["progress"] = 1.0
        except Exception as exc:  # noqa: BLE001
            job["state"] = "error"
            log(f"出错：{exc}")
            hint = _error_hint(str(exc))
            if hint:
                log(f"提示：{hint}")
            elif "bilibili" in url or "b23.tv" in url:
                log("提示：Bilibili 的高清 / 会员视频需要登录，可在“设置”里选择已登录 Bilibili 的浏览器 cookies 后重试。")
            traceback.print_exc()
        finally:
            job["finished"] = time.time()
            _dl_update(dl_id, {"state": job["state"], "error": job["message"] if job["state"] == "error" else None})

    dl_executor.submit(run)


class DlBody(BaseModel):
    url: str
    format: str = "best"
    title: str | None = None
    thumbnail: str | None = None
    duration: float | None = None
    uploader: str | None = None


class DlProbeBody(BaseModel):
    url: str


def _check_dl_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I) or not _dl_site(url):
        raise HTTPException(400, f"只支持 YouTube 和 Bilibili 的链接（以 http:// 或 https:// 开头）：{url}")
    return url


@app.post("/api/dl/probe")
def dl_probe(body: DlProbeBody) -> dict:
    """先解析链接：标题、时长、缩略图和可下载的分辨率，不下载。"""
    import yt_dlp

    url = _check_dl_url(body.url)
    msgs: list[str] = []
    try:
        with yt_dlp.YoutubeDL(_ydl_opts(noplaylist=True, extract_flat="in_playlist", logger=_YdlLog(msgs.append))) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:  # noqa: BLE001 — 错误显示在页面上
        msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc))
        hint = _error_hint(msg)
        if not hint and _dl_site(url) == "bilibili":
            hint = "Bilibili 的会员 / 付费视频需要登录：在“设置”里选择已登录 Bilibili 的浏览器 cookies 后重试。"
        raise HTTPException(400, f"解析失败：{msg}" + (f"\n提示：{hint}" if hint else "")) from exc
    if info.get("_type") in ("playlist", "multi_video") or (not info.get("formats") and info.get("entries")):
        raise HTTPException(400, "这是播放列表 / 合集链接，请打开其中一个视频，复制它的链接再解析")
    return {
        "url": url,
        "site": _dl_site(url),
        "site_label": DL_SITES[_dl_site(url)][0],
        "title": info.get("title") or url,
        "uploader": info.get("uploader") or info.get("channel"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        **_probe_formats(info),
    }


@app.get("/api/dl")
def dl_list() -> dict:
    hist = sorted(_dl_history().items(), key=lambda kv: kv[1].get("created_at") or 0, reverse=True)
    return {
        "dl_dir": str(_dl_root()),
        "items": [_dl_view(k, v) for k, v in hist],
    }


@app.post("/api/dl")
def dl_start(body: DlBody) -> dict:
    """按解析时选定的格式下载一个链接。"""
    if not DL_FORMAT_RE.match(body.format):
        raise HTTPException(400, "无效的下载格式")
    url = _check_dl_url(body.url)
    dl_id = "dl_" + os.urandom(6).hex()
    _dl_update(
        dl_id,
        {
            "url": url,
            "site": _dl_site(url),
            "format": body.format,
            "title": (body.title or "").strip() or url,
            "thumbnail": body.thumbnail,
            "duration": body.duration,
            "uploader": body.uploader,
            "created_at": time.time(),
            "state": "running",
        },
    )
    _submit_dl(dl_id, url, body.format)
    return {"id": dl_id}


@app.post("/api/dl/{dl_id}/retry")
def dl_retry(dl_id: str) -> dict:
    entry = _dl_history().get(_dl_check(dl_id))
    if not entry:
        raise HTTPException(404, "记录不存在")
    fmt = entry.get("format") or "best"
    _submit_dl(dl_id, entry["url"], fmt if DL_FORMAT_RE.match(fmt) else "best")
    _dl_update(dl_id, {"state": "running", "error": None})
    return {"ok": True}


@app.get("/api/dl/{dl_id}/file")
def dl_file(dl_id: str, download: bool = False) -> FileResponse:
    entry = _dl_history().get(_dl_check(dl_id))
    f = _dl_file(entry or {})
    if not f:
        raise HTTPException(404, "文件不存在（可能已被移动或删除）")
    return FileResponse(
        f,
        media_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream",
        filename=f.name,
        content_disposition_type="attachment" if download else "inline",
    )


@app.delete("/api/dl/{dl_id}")
def dl_delete(dl_id: str, delete_file: bool = False) -> dict:
    """删除记录；delete_file=true 时同时删除下载的文件。"""
    _dl_check(dl_id)
    job = JOBS.get(dl_id)
    if job and job["state"] == "running":
        raise HTTPException(409, "正在下载，完成后再删除")
    entry = _dl_history().get(dl_id)
    if entry and delete_file:
        f = _dl_file(entry)
        if f:
            f.unlink()
    _dl_update(dl_id, None)
    JOBS.pop(dl_id, None)
    return {"ok": True}


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")


def main() -> None:
    global DEFAULT_VIDEO_DIR
    parser = argparse.ArgumentParser(description="GuitarTabExtract 网页界面")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认只允许本机访问")
    parser.add_argument("--port", type=int, default=None, help=f"端口号；不指定时使用网页设置里的端口（默认 {DEFAULT_PORT}）")
    parser.add_argument("--cookies-from-browser", default=None, help="下载遇到 403/需要登录时使用，如 chrome、safari")
    parser.add_argument("--open", action="store_true", help="启动后自动用默认浏览器打开页面")
    parser.add_argument("--video-dir", default=None, help="视频保存目录的缺省值（默认为项目下的 downloadedVideo/；网页设置中可修改）")
    args = parser.parse_args()
    SETTINGS["cookies_from_browser"] = args.cookies_from_browser
    if args.video_dir:
        DEFAULT_VIDEO_DIR = Path(args.video_dir).expanduser().resolve()
    print(f"视频保存目录：{_video_root()}")

    if not shutil.which("ffmpeg"):
        print("[警告] 未找到 ffmpeg，提取谱面会失败。macOS 可执行：brew install ffmpeg")

    import uvicorn

    port = args.port or _user_settings()["port"]
    SETTINGS["running_port"] = port
    print(f"打开浏览器访问：http://{args.host}:{port}")
    if args.open:
        import webbrowser

        host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
        threading.Timer(1.5, webbrowser.open, (f"http://{host}:{port}",)).start()
    uvicorn.run(app, host=args.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
