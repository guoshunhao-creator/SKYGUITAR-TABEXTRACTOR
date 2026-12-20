from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import imagehash
from PIL import Image

import panel_detect


def is_url(source: str) -> bool:
    """判断输入是否为网络视频链接。"""
    parsed = urlparse(source)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def download_video(
    url: str,
    download_dir: Path,
    format_selector: str | None = None,
    cookies_from_browser: str | None = None,
    js_runtime: str | None = None,
) -> Path:
    """使用 yt-dlp 下载视频到本地目录并返回文件路径。"""
    download_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(download_dir / "source.%(ext)s")

    base_cmd = (
        ["yt-dlp", "--no-playlist"]
        if shutil.which("yt-dlp")
        else [sys.executable, "-m", "yt_dlp", "--no-playlist"]
    )
    if js_runtime:
        base_cmd.extend(["--js-runtimes", js_runtime])
    if cookies_from_browser:
        base_cmd.extend(["--cookies-from-browser", cookies_from_browser])

    has_ffmpeg = shutil.which("ffmpeg") is not None
    if format_selector:
        fmt = format_selector
    elif has_ffmpeg:
        fmt = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
    else:
        fmt = "b[ext=mp4]/b"

    cmd = [*base_cmd, "-f", fmt]
    if has_ffmpeg:
        cmd.extend(["--merge-output-format", "mp4"])
    cmd.extend(["-o", output_template, url])

    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError:
        subprocess.run([*base_cmd, "--rm-cache-dir"], check=False)
        subprocess.run(cmd, check=True)

    candidates = sorted(
        p for p in download_dir.glob("source.*") if p.suffix.lower() != ".part" and p.is_file()
    )
    if not candidates:
        raise FileNotFoundError(f"yt-dlp 下载完成但未找到视频文件：{download_dir}")
    return candidates[0]


def resolve_video_source(
    source: str,
    work_dir: Path,
    keep_video: bool,
    video_format: str | None,
    cookies_from_browser: str | None = None,
    js_runtime: str | None = None,
) -> tuple[Path, Path | None]:
    """解析本地视频文件路径或在线链接，返回 (视频文件路径, 需清理的下载目录)。"""
    if is_url(source):
        dl_dir = (work_dir.parent / f"{work_dir.stem}_video") if keep_video else (work_dir / "video")
        video_path = download_video(
            source,
            dl_dir,
            format_selector=video_format,
            cookies_from_browser=cookies_from_browser,
            js_runtime=js_runtime,
        )
        cleanup_dir = None if keep_video else dl_dir
        return video_path, cleanup_dir

    local_path = Path(source).expanduser()
    if not local_path.exists():
        matches = (
            sorted(
                p
                for p in local_path.parent.glob(local_path.name.split("%")[0] + "*")
                if p.is_file() and p.suffix.lower() != ".part"
            )
            if "%" in source
            else []
        )
        if matches:
            return matches[0], None
        raise FileNotFoundError(f"本地视频文件不存在：{local_path}")

    if not local_path.is_file():
        raise IsADirectoryError(f"指定的路径不是视频文件：{local_path}")
    return local_path, None


def expand_crop_top(crop: str, top_pad_ratio: float) -> str:
    """将 ffmpeg crop 参数的上边界向上放宽 top_pad_ratio（占画面高度比例，默认约半个字母高度）。"""
    if top_pad_ratio <= 0:
        return crop
    parts = [p.strip() for p in crop.split(":")]
    if len(parts) != 4:
        return crop
    w_expr, h_expr, x_expr, y_expr = parts
    # y 向上移动 top_pad_ratio * ih（不小于 0），高度同步增加，确保下边界不变且顶部符号完整
    new_y = f"max(0,{y_expr}-ih*{top_pad_ratio})"
    new_h = f"min(ih-{new_y},{h_expr}+ih*{top_pad_ratio})"
    return f"{w_expr}:{new_h}:{x_expr}:{new_y}"


def extract_frames(
    video_path: Path,
    out_dir: Path,
    start: str,
    end: str | None,
    fps: float,
    crop: str | None,
    crop_top_pad: float = 0.02,
    progress=None,
) -> None:
    """按时间段与可选裁切区域从视频中抽帧；progress(0~1) 回调用于报告进度。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", start]
    if end:
        cmd.extend(["-to", end])
    cmd.extend(["-i", str(video_path)])

    filters = [f"fps={fps}"]
    if crop:
        adjusted_crop = expand_crop_top(crop, top_pad_ratio=crop_top_pad)
        filters.append(f"crop={adjusted_crop}")

    cmd.extend(["-vf", ",".join(filters), "-q:v", "2", str(out_dir / "frame_%05d.jpg")])
    if progress is None:
        subprocess.run(cmd, check=True)
        return

    # 通过 -progress 读取已处理的时间，换算成进度
    start_sec = panel_detect._parse_time(start)
    end_sec = panel_detect._parse_time(end) if end else panel_detect.probe_duration(video_path)
    total = max(1.0, (end_sec or 0) - start_sec) if end_sec else None
    cmd[1:1] = ["-progress", "pipe:1", "-nostats"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.startswith("out_time_us=") and total:
            try:
                progress(min(1.0, int(line.split("=", 1)[1]) / 1e6 / total))
            except ValueError:
                pass
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg 抽帧失败：{err.strip()[-500:]}")
    progress(1.0)


def _score_hash(img: Image.Image, binarize: int, x_limit: int | None = None) -> imagehash.ImageHash:
    """二值化后计算 pHash（抹除浅色播放光标），可只取 x < x_limit 的左侧区域。"""
    gray = img.convert("L")
    if x_limit is not None and 0 < x_limit < gray.width:
        gray = gray.crop((0, 0, x_limit, gray.height))
    return imagehash.phash(gray.point(lambda p: 255 if p > binarize else 0))


def deduplicate_frames(
    frames_dir: Path,
    dedup_dir: Path,
    hash_threshold: int,
    auto_panel: bool = False,
    binarize: int = 180,
    min_stable: int = 2,
) -> list[Path]:
    """剔除连续重复的谱面帧，每一行乐谱只保留一张。

    - 先二值化再算 pHash，避免移动的半透明播放光标被当成新画面。
    - 连续相似的帧归为一段，只保留持续至少 min_stable 帧的段，排除转场叠化等过渡画面。
    - auto_panel 模式下：丢弃不是谱面的帧（片头、演奏画面）；把红框指法图涂白；
      若同一行先出现带红框的版本、随后出现不带红框的版本，只保留后者。
    """
    dedup_dir.mkdir(parents=True, exist_ok=True)
    frames = sorted(frames_dir.glob("frame_*.jpg"))

    # 每段：成员 [(序号, 帧路径, 涂白区间)]；与“前一帧”比较而不是段首，
    # 因为播放光标移动会让同一行的哈希逐帧轻微漂移，累计起来可能超过阈值
    segments: list[dict] = []
    current: dict | None = None
    for idx, frame in enumerate(frames, start=1):
        with Image.open(frame) as src:
            img = src.convert("RGB")
        span = None
        if auto_panel:
            if not panel_detect.is_panel_frame(img):
                current = None
                continue
            img, span = panel_detect.mask_overlay(img)
        h = _score_hash(img, binarize)
        if current is not None and (h - current["hash"]) <= hash_threshold:
            current["members"].append((idx, frame, span))
            current["hash"] = h
            continue
        current = {"hash": h, "members": [(idx, frame, span)]}
        segments.append(current)

    stable = [seg for seg in segments if len(seg["members"]) >= max(1, min_stable)]
    if not stable and segments:
        stable = segments  # 抽帧太稀疏时退回不做稳定性过滤

    def load(frame: Path) -> Image.Image:
        with Image.open(frame) as src:
            img = src.convert("RGB")
        return panel_detect.mask_overlay(img)[0] if auto_panel else img

    # 每段挑一张代表帧：优先不带红框的，其次取中间那张
    picks: list[tuple[int, Image.Image, tuple[int, int] | None]] = []
    for seg in stable:
        members = seg["members"]
        clean = [m for m in members if m[2] is None]
        pool = clean or members
        idx, frame, span = pool[len(pool) // 2]
        picks.append((idx, load(frame), span))

    # 带红框的一行，若下一张左侧（未涂白部分）与它相同，说明后面有完整版本，丢弃带红框的
    final: list[tuple[int, Image.Image, tuple[int, int] | None]] = []
    for i, item in enumerate(picks):
        idx, img, span = item
        if span is not None and i + 1 < len(picks):
            nxt = picks[i + 1][1]
            x_limit = span[0] if span[0] > img.width * 0.2 else None
            if x_limit and (_score_hash(img, binarize, x_limit) - _score_hash(nxt, binarize, x_limit)) <= hash_threshold:
                continue
        final.append(item)

    # 再合并一次相邻的相似行（同一行中途被转场或遮挡打断时会被切成两段）
    merged: list[tuple[int, Image.Image, tuple[int, int] | None]] = []
    last_hash: imagehash.ImageHash | None = None
    for item in final:
        h = _score_hash(item[1], binarize)
        if last_hash is not None and (h - last_hash) <= hash_threshold:
            continue
        merged.append(item)
        last_hash = h

    kept: list[Path] = []
    for idx, img, _ in merged:
        target = dedup_dir / f"sheet_{idx:05d}.png"
        img.save(target, format="PNG")
        kept.append(target)
    return kept


def build_pdf_with_pillow(images: list[Path], output_pdf: Path, dpi: float = 150.0) -> None:
    """仅使用 Pillow 将去重后的谱面图片合并为 PDF（无需 img2pdf/pikepdf）。"""
    if not images:
        raise ValueError("没有保留任何谱面帧，请调低 --threshold 或检查 --crop 参数。")

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    pil_images: list[Image.Image] = []
    try:
        for img_path in images:
            with Image.open(img_path) as src:
                rgb = src.convert("RGB")
                pil_images.append(rgb)

        first, rest = pil_images[0], pil_images[1:]
        first.save(
            output_pdf,
            format="PDF",
            resolution=dpi,
            save_all=True,
            append_images=rest,
        )
    finally:
        for im in pil_images:
            im.close()


def _sanitize_slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "tabs"


def resolve_crop_and_range(
    video_path: Path,
    crop: str | None,
    start: str | None,
    end: str | None,
    auto_crop: bool = True,
    sample_interval: float = 5.0,
    log=print,
) -> tuple[str | None, str, str | None, "panel_detect.PanelDetection | None"]:
    """确定裁切区域与起止时间：手动给了 --crop 就用手动值，否则自动识别乐谱面板。

    返回 (crop, start, end, detection)。自动模式下未指定的起止时间取面板首次/最后出现的时间，
    各向外放宽一个采样间隔，保证不漏掉开头和结尾的谱面（多出来的非谱面帧会在去重时被丢弃）。
    """
    if crop or not auto_crop:
        return crop, start or "00:00:00", end, None

    log("正在自动识别乐谱面板区域……")
    det = panel_detect.detect_panel(video_path, sample_interval=sample_interval, start=start, end=end)
    box = det.box
    log(
        f"识别到乐谱面板：x={box.left}..{box.right}, y={box.top}..{box.bottom}"
        f"（画面 {box.frame_w}x{box.frame_h}，上边界位于 {box.top / box.frame_h:.1%}），"
        f"{det.samples_with_panel}/{det.samples_total} 个采样帧含面板。"
    )
    if start is None:
        start = panel_detect.format_time(det.start_sec - det.sample_interval)
    if end is None:
        end = panel_detect.format_time(det.end_sec + det.sample_interval)
    log(f"谱面出现时间段：{start} ~ {end}")
    return box.to_ffmpeg_crop(), start, end, det


def snap_video(
    video_path: Path,
    out_dir: Path,
    start: str | None = None,
    end: str | None = None,
    fps: float = 2.0,
    crop: str | None = None,
    crop_top_pad: float = 0.02,
    threshold: int = 6,
    auto_crop: bool = True,
    min_stable: int = 2,
    log=print,
    progress=None,
) -> tuple[list[Path], dict]:
    """完整的抽帧流程：识别面板 → 抽帧 → 过滤与去重。返回 (谱面图片列表, 处理信息)。

    out_dir 下会生成 raw/（原始抽帧，结束后删除）与 sheets/（每行一张的谱面 PNG）。
    """
    crop_used, start_used, end_used, det = resolve_crop_and_range(
        video_path, crop, start, end, auto_crop=auto_crop, log=log
    )
    raw_dir = out_dir / "raw"
    sheets_dir = out_dir / "sheets"
    for d in (raw_dir, sheets_dir):
        if d.exists():
            shutil.rmtree(d)
    log(f"正在抽帧（{fps} 帧/秒）……")
    extract_frames(
        video_path,
        raw_dir,
        start_used,
        end_used,
        fps,
        crop_used,
        # 自动识别的面板边界本身就是谱面的边，不再额外向上放宽
        crop_top_pad=0.0 if det else crop_top_pad,
        progress=progress,
    )
    raw_count = len(list(raw_dir.glob("frame_*.jpg")))
    log(f"共抽取 {raw_count} 帧，正在去重……")
    kept = deduplicate_frames(
        raw_dir, sheets_dir, threshold, auto_panel=det is not None, min_stable=min_stable
    )
    shutil.rmtree(raw_dir, ignore_errors=True)
    log(f"去重完成：保留 {len(kept)} 行谱面。")
    info = {
        "crop": crop_used,
        "start": start_used,
        "end": end_used,
        "fps": fps,
        "raw_frames": raw_count,
        "sheets": len(kept),
        "detection": det.to_dict() if det else None,
    }
    return kept, info


def main() -> None:
    parser = argparse.ArgumentParser(description="下载视频、提取吉他谱面并合并为 PDF（Pillow 版）")
    parser.add_argument("source", help="本地视频文件路径或视频 URL")
    parser.add_argument("-o", "--output", type=Path, default=Path("tabs_output.pdf"), help="输出 PDF 路径")
    parser.add_argument("--start", default=None, help="起始时间，如 00:03:53；自动模式下默认取谱面首次出现的时间")
    parser.add_argument("--end", default=None, help="结束时间，如 00:10:30；自动模式下默认取谱面最后出现的时间")
    parser.add_argument("--fps", type=float, default=2.0, help="每秒抽帧数，默认 2.0")
    parser.add_argument(
        "--crop",
        default=None,
        help="手动指定 ffmpeg crop 参数，如 iw:ih*0.4:0:ih*0.6；不指定则自动识别乐谱面板",
    )
    parser.add_argument("--no-auto-crop", action="store_true", help="关闭自动识别，未给 --crop 时使用整个画面")
    parser.add_argument(
        "--crop-top-pad",
        type=float,
        default=0.02,
        help="仅对手动 --crop 生效：上边界向上放宽的画面高度比例（默认 0.02）",
    )
    parser.add_argument("--threshold", type=int, default=6, help="pHash 去重阈值，越大去重越狠")
    parser.add_argument(
        "--min-stable",
        type=int,
        default=2,
        help="同一画面至少连续出现几帧才保留（排除转场过渡帧），默认 2；抽帧很稀疏时设为 1",
    )
    parser.add_argument("--dpi", type=float, default=150.0, help="导出 PDF 的分辨率 DPI，默认 150")
    parser.add_argument("--format", dest="video_format", default=None, help="传给 yt-dlp 的 -f 格式选择器")
    parser.add_argument("--cookies-from-browser", default=None, help="如 chrome/safari/firefox，用于缓解 403")
    parser.add_argument("--js-runtime", default=None, help="传给 yt-dlp 的 --js-runtimes，如 deno")
    parser.add_argument("--keep-video", action="store_true", help="保留下载的视频文件，便于重复调参")
    parser.add_argument("--keep-temp", action="store_true", help="保留中间谱面图片")
    args = parser.parse_args()

    slug = _sanitize_slug(args.output.stem)
    work_dir = Path(tempfile.mkdtemp(prefix=f".{slug}_"))
    video_cleanup_dir: Path | None = None

    try:
        video_path, video_cleanup_dir = resolve_video_source(
            source=args.source,
            work_dir=work_dir,
            keep_video=args.keep_video,
            video_format=args.video_format,
            cookies_from_browser=args.cookies_from_browser,
            js_runtime=args.js_runtime,
        )
        kept, _ = snap_video(
            video_path,
            work_dir,
            start=args.start,
            end=args.end,
            fps=args.fps,
            crop=args.crop,
            crop_top_pad=args.crop_top_pad,
            threshold=args.threshold,
            auto_crop=not args.no_auto_crop,
            min_stable=args.min_stable,
        )
        build_pdf_with_pillow(kept, args.output, dpi=args.dpi)
        print(f"完成：共保留 {len(kept)} 张谱面，已生成 {args.output}")
        if args.keep_video and is_url(args.source):
            print(f"已保留视频：{video_path}")
        if args.keep_temp:
            print(f"中间谱面图片：{work_dir / 'sheets'}")
    finally:
        if video_cleanup_dir and video_cleanup_dir.exists():
            shutil.rmtree(video_cleanup_dir, ignore_errors=True)
        if not args.keep_temp and work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
