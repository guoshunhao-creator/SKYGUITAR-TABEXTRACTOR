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
) -> None:
    """按时间段与可选裁切区域从视频中抽帧，默认向上放宽上边界避免裁掉顶部符号。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-ss", start]
    if end:
        cmd.extend(["-to", end])
    cmd.extend(["-i", str(video_path)])

    filters = [f"fps={fps}"]
    if crop:
        adjusted_crop = expand_crop_top(crop, top_pad_ratio=crop_top_pad)
        filters.append(f"crop={adjusted_crop}")

    cmd.extend(["-vf", ",".join(filters), "-q:v", "2", str(out_dir / "frame_%05d.jpg")])
    subprocess.run(cmd, check=True)


def deduplicate_frames(
    frames_dir: Path,
    dedup_dir: Path,
    hash_threshold: int,
) -> list[Path]:
    """使用感知哈希剔除连续重复的谱面帧，保留翻页或滚动后的新画面。"""
    dedup_dir.mkdir(parents=True, exist_ok=True)
    frames = sorted(frames_dir.glob("frame_*.jpg"))
    kept: list[Path] = []
    last_hash: imagehash.ImageHash | None = None

    for idx, frame in enumerate(frames, start=1):
        with Image.open(frame) as img:
            current_hash = imagehash.phash(img.convert("RGB"))

        if last_hash is None or (current_hash - last_hash) > hash_threshold:
            target = dedup_dir / f"sheet_{idx:05d}.png"
            with Image.open(frame) as img:
                img.save(target, format="PNG")
            kept.append(target)
            last_hash = current_hash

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


def main() -> None:
    parser = argparse.ArgumentParser(description="下载视频、提取吉他谱面并合并为 PDF（Pillow 版）")
    parser.add_argument("source", help="本地视频文件路径或视频 URL")
    parser.add_argument("-o", "--output", type=Path, default=Path("tabs_output.pdf"), help="输出 PDF 路径")
    parser.add_argument("--start", default="00:00:00", help="起始时间，如 00:03:53")
    parser.add_argument("--end", default=None, help="结束时间（可选），如 00:10:30")
    parser.add_argument("--fps", type=float, default=1.0, help="每秒抽帧数，默认 1.0")
    parser.add_argument("--crop", default=None, help="ffmpeg crop 参数，如 iw:ih*0.4:0:ih*0.6")
    parser.add_argument(
        "--crop-top-pad",
        type=float,
        default=0.02,
        help="乐谱区域上边界向上放宽的画面高度比例（默认 0.02，约半个字母高度）",
    )
    parser.add_argument("--threshold", type=int, default=6, help="pHash 去重阈值，越大去重越狠")
    parser.add_argument("--dpi", type=float, default=150.0, help="导出 PDF 的分辨率 DPI，默认 150")
    parser.add_argument("--format", dest="video_format", default=None, help="传给 yt-dlp 的 -f 格式选择器")
    parser.add_argument("--cookies-from-browser", default=None, help="如 chrome/safari/firefox，用于缓解 403")
    parser.add_argument("--js-runtime", default=None, help="传给 yt-dlp 的 --js-runtimes，如 deno")
    parser.add_argument("--keep-video", action="store_true", help="保留下载的视频文件，便于重复调参")
    parser.add_argument("--keep-temp", action="store_true", help="保留中间抽帧与去重图片")
    args = parser.parse_args()

    slug = _sanitize_slug(args.output.stem)
    work_dir = Path(tempfile.mkdtemp(prefix=f".{slug}_"))
    raw_dir = work_dir / "raw"
    dedup_dir = work_dir / "dedup"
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
        extract_frames(
            video_path,
            raw_dir,
            args.start,
            args.end,
            args.fps,
            args.crop,
            crop_top_pad=args.crop_top_pad,
        )
        kept = deduplicate_frames(raw_dir, dedup_dir, args.threshold)
        build_pdf_with_pillow(kept, args.output, dpi=args.dpi)
        print(f"完成：共保留 {len(kept)} 张谱面，已生成 {args.output}")
        if args.keep_video and is_url(args.source):
            print(f"已保留视频：{video_path}")
    finally:
        if video_cleanup_dir and video_cleanup_dir.exists():
            shutil.rmtree(video_cleanup_dir, ignore_errors=True)
        if not args.keep_temp and work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
