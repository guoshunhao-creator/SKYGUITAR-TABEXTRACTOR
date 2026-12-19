from __future__ import annotations

import argparse
import re
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

import imagehash
from PIL import Image, ImageDraw, ImageFont


def extract_images_from_pdf(pdf_path: Path, out_dir: Path) -> Path:
    """使用纯 Python 的 pypdf 从 PDF 中按页提取内嵌图片（无需 pikepdf/qpdf）。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "直接输入 PDF 需要纯 Python 包 pypdf，请先执行："
            ".venv/bin/python -m pip install pypdf"
        ) from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(pdf_path))
    count = 0

    for page_idx, page in enumerate(reader.pages, start=1):
        for img_idx, img_file in enumerate(page.images, start=1):
            count += 1
            ext = Path(img_file.name).suffix or ".png"
            out_path = out_dir / f"page_{page_idx:04d}_{img_idx:02d}{ext}"
            out_path.write_bytes(img_file.data)

    if count == 0:
        raise ValueError(f"未能从 {pdf_path} 中提取到内嵌图片（可能为纯矢量 PDF）。")

    print(f"已从 {pdf_path.name} 提取 {count} 张页面图片。")
    return out_dir


def is_dark_frame(gray: Image.Image, min_brightness: float) -> bool:
    """判断是否为全黑或极暗过渡帧。"""
    pixels = list(gray.getdata())
    if not pixels:
        return True
    return (sum(pixels) / len(pixels)) < min_brightness


def compute_score_hash(img: Image.Image, binarize_threshold: int) -> imagehash.ImageHash:
    """抹除浅色高亮播放光标后，计算谱面结构的感知哈希（pHash）。"""
    gray = img.convert("L")
    binary = gray.point(lambda p: 255 if p > binarize_threshold else 0)
    return imagehash.phash(binary)


def _extract_frame_index(path: Path) -> int | None:
    """从文件名（如 sheet_00012.png / page_0012_01.jpg）中提取主序号。"""
    match = re.search(r"(\d+)(?=(?:_\d+)?\.[^.]+$)", path.name)
    return int(match.group(1)) if match else None


def ocr_measure_number(
    img: Image.Image,
    crop_ratio: tuple[float, float, float, float] = (0.0, 0.0, 0.12, 0.18),
) -> int | None:
    """识别谱面左上角的小节号。优先使用 pytesseract，其次使用系统 tesseract CLI。"""
    w, h = img.size
    left = int(w * crop_ratio[0])
    top = int(h * crop_ratio[1])
    right = int(w * crop_ratio[2])
    bottom = int(h * crop_ratio[3])

    roi = img.crop((left, top, right, bottom)).convert("L")
    roi = roi.resize((max(1, roi.width * 3), max(1, roi.height * 3)), Image.Resampling.LANCZOS)
    roi = roi.point(lambda p: 255 if p > 180 else 0)

    text = ""
    try:
        import pytesseract  # type: ignore

        text = pytesseract.image_to_string(
            roi,
            config="--psm 7 -c tessedit_char_whitelist=0123456789",
        )
    except ImportError:
        tesseract_bin = shutil.which("tesseract")
        if not tesseract_bin:
            return None
        tmp_path = Path(tempfile.gettempdir()) / "_measure_ocr_tmp.png"
        try:
            roi.save(tmp_path)
            result = subprocess.run(
                [tesseract_bin, str(tmp_path), "stdout", "--psm", "7", "-c", "tessedit_char_whitelist=0123456789"],
                capture_output=True,
                text=True,
                check=False,
            )
            text = result.stdout or ""
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    match = re.search(r"\d+", text)
    if not match:
        return None
    value = int(match.group(0))
    return value if 1 <= value <= 500 else None


def dedup_images(
    input_dir: Path,
    patterns: tuple[str, ...],
    threshold: int,
    min_brightness: float,
    binarize_threshold: int,
    trash_dir: Path | None,
    delete_direct: bool,
    dry_run: bool,
    drop_first: int = 0,
) -> list[Path]:
    """比对并处理黑帧、重复谱面图片，支持优先移除去重后的前 drop_first 行乐谱。"""
    files: list[Path] = []
    for pat in patterns:
        files.extend(input_dir.glob(pat))
    files = sorted({p for p in files if p.is_file()})

    kept: list[Path] = []
    last_hash: imagehash.ImageHash | None = None
    removed_count = 0

    if trash_dir and not dry_run:
        trash_dir.mkdir(parents=True, exist_ok=True)

    for path in files:
        with Image.open(path) as img:
            gray = img.convert("L")
            dark = is_dark_frame(gray, min_brightness=min_brightness)
            curr_hash = None if dark else compute_score_hash(img, binarize_threshold=binarize_threshold)

        is_dup = dark or (
            last_hash is not None and curr_hash is not None and (curr_hash - last_hash) <= threshold
        )

        if not is_dup and curr_hash is not None:
            kept.append(path)
            last_hash = curr_hash
            continue

        removed_count += 1
        reason = "dark" if dark else "dup"
        if dry_run:
            print(f"[DRY-RUN][{reason}] {path.name}")
        elif trash_dir:
            shutil.move(str(path), str(trash_dir / path.name))
        elif delete_direct:
            path.unlink()

    if drop_first > 0 and kept:
        dropped_items = kept[:drop_first]
        kept = kept[drop_first:]
        for path in dropped_items:
            removed_count += 1
            if dry_run:
                print(f"[DRY-RUN][drop-first] {path.name}")
            elif trash_dir:
                shutil.move(str(path), str(trash_dir / path.name))
            elif delete_direct:
                path.unlink()

    print(f"扫描 {len(files)} 张：保留 {len(kept)} 张，标记/移除 {removed_count} 张。")
    return kept


def check_measures(
    kept_images: list[Path],
    crop_ratio: tuple[float, float, float, float],
    dedup_by_measure: bool,
    trash_dir: Path | None,
    delete_direct: bool,
    dry_run: bool,
) -> list[Path]:
    """使用 OCR 检查保留帧的小节号连续性、跳变（漏页）与重复。"""
    has_ocr = shutil.which("tesseract") is not None
    if not has_ocr:
        try:
            import pytesseract  # noqa: F401
            has_ocr = True
        except ImportError:
            has_ocr = False

    if not has_ocr:
        print("\n[提示] 未检测到 tesseract / pytesseract，已跳过小节号 OCR 校验。")
        print("       如需启用小节号检查，可执行：brew install tesseract 或 pip install pytesseract")
        return kept_images

    print("\n正在进行左上角小节号 OCR 校验...")
    seen: dict[int, Path] = {}
    final_kept: list[Path] = []
    last_measure: int | None = None
    warnings: list[str] = []

    for path in kept_images:
        with Image.open(path) as img:
            m = ocr_measure_number(img, crop_ratio=crop_ratio)

        if m is None:
            print(f"  {path.name}: 未识别到小节号（可能为第 1 小节无数字标号或识别模糊）")
            final_kept.append(path)
            continue

        if m in seen:
            msg = f"[DUP-MEASURE] {path.name} 与 {seen[m].name} 小节号均为 {m}"
            warnings.append(msg)
            if dedup_by_measure:
                if dry_run:
                    print(f"  [DRY-RUN]{msg} -> 建议移除")
                elif trash_dir:
                    trash_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(path), str(trash_dir / path.name))
                elif delete_direct:
                    path.unlink()
                continue
        else:
            seen[m] = path
            if last_measure is not None:
                if m < last_measure:
                    warnings.append(f"[ORDER] {path.name} 小节号从 {last_measure} 回退到 {m}，请检查顺序。")
                elif m - last_measure > 4:
                    warnings.append(
                        f"[MISSING-MEASURE] 小节号从 {last_measure} 跳到 {m}（跨度={m - last_measure}），可能存在漏页。"
                    )
            last_measure = m

        print(f"  {path.name}: 小节 {m}")
        final_kept.append(path)

    if warnings:
        print("\n小节号校验异常提示：")
        for w in warnings:
            print("  " + w)
    else:
        print("\n小节号校验完成：未发现明显的重复或漏页。")

    return final_kept


def check_potential_gaps(
    kept_images: list[Path],
    binarize_threshold: int = 180,
    gap_multiplier: float = 2.5,
    min_abs_gap: int = 12,
    high_hash_diff: int = 32,
) -> list[str]:
    """基于保留帧的序号间距与 pHash 跳变，兜底检查潜在漏帧或剧烈变化。"""
    if len(kept_images) < 2:
        return []

    indices: list[int | None] = [_extract_frame_index(p) for p in kept_images]
    step_gaps: list[int] = [
        curr_idx - prev_idx
        for prev_idx, curr_idx in zip(indices, indices[1:])
        if prev_idx is not None and curr_idx is not None and curr_idx > prev_idx
    ]

    median_gap = statistics.median(step_gaps) if step_gaps else 0.0
    gap_limit = max(min_abs_gap, int(median_gap * gap_multiplier)) if median_gap > 0 else min_abs_gap

    warnings: list[str] = []
    hashes: list[imagehash.ImageHash] = []
    for p in kept_images:
        with Image.open(p) as img:
            hashes.append(compute_score_hash(img, binarize_threshold=binarize_threshold))

    for i in range(len(kept_images) - 1):
        prev_p, curr_p = kept_images[i], kept_images[i + 1]
        prev_idx, curr_idx = indices[i], indices[i + 1]
        diff = hashes[i + 1] - hashes[i]

        if prev_idx is not None and curr_idx is not None:
            gap = curr_idx - prev_idx
            if gap > gap_limit:
                warnings.append(
                    f"[GAP] {prev_p.name} -> {curr_p.name} 帧间隔={gap}（中位数≈{median_gap:.1f}，阈值>{gap_limit}）"
                )

        if diff >= high_hash_diff:
            warnings.append(
                f"[JUMP] {prev_p.name} -> {curr_p.name} pHash 差异={diff}（>={high_hash_diff}）"
            )

    if warnings:
        print("\n潜在帧间隔/画面跳变提示：")
        for msg in warnings:
            print("  " + msg)
    else:
        print("\n未检测到明显的帧间隔跳变或异常剧烈变化。")

    return warnings


def clean_highlight_bar(img: Image.Image) -> Image.Image:
    """去掉 PDF 谱面中的半透明蓝色/绿色播放竖条，并将高亮音符/数字还原为深灰/纯黑。"""
    rgb = img.convert("RGB")
    pixels = rgb.load()
    w, h = rgb.size

    for y in range(h):
        for x in range(w):
            r, g, b = pixels[x, y]
            if (b > 175 and (b - r) > 10) or (g > 180 and (g - r) > 12):
                pixels[x, y] = (255, 255, 255)
                continue
            gray = int(0.299 * r + 0.587 * g + 0.114 * b)
            if gray > 210:
                pixels[x, y] = (255, 255, 255)
            elif (b - r) > 20 or (g - r) > 20:
                pixels[x, y] = (0, 0, 0)
            else:
                pixels[x, y] = (gray, gray, gray)

    return rgb


def _mm_to_px(mm: float, dpi: float) -> int:
    """将毫米换算为指定 DPI 下的像素数。"""
    return max(1, int(round(mm * dpi / 25.4)))


def _load_title_font(font_size: int, font_path: Path | None = None) -> ImageFont.ImageFont:
    """加载标题字体；优先使用指定字体，其次尝试系统字体，最后回退默认字体。"""
    candidates: list[Path] = []
    if font_path:
        candidates.append(font_path)
    candidates.extend([
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ])
    for candidate in candidates:
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size=font_size)
            except OSError:
                continue
    return ImageFont.load_default()


def _draw_title_banner(
    canvas: Image.Image,
    title: str,
    left: int,
    top: int,
    usable_w: int,
    dpi: float,
    font_path: Path | None = None,
) -> int:
    """在画布顶部居中绘制标题与底部分割线，返回占用的总高度（像素）。"""
    font_size = max(18, _mm_to_px(10.0, dpi))
    font = _load_title_font(font_size=font_size, font_path=font_path)
    draw = ImageDraw.Draw(canvas)

    bbox = draw.textbbox((0, 0), title, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    text_x = left + max(0, (usable_w - text_w) // 2)
    text_y = top - bbox[1]
    draw.text((text_x, text_y), title, fill=(0, 0, 0), font=font)

    line_gap = _mm_to_px(3.0, dpi)
    line_y = top + text_h + line_gap
    line_w = max(1, _mm_to_px(0.6, dpi))
    draw.line([(left, line_y), (left + usable_w, line_y)], fill=(40, 40, 40), width=line_w)

    return text_h + line_gap + _mm_to_px(5.0, dpi)


def compose_a4_pages(
    processed_images: list[Image.Image],
    dpi: float,
    margin_mm: float = 12.0,
    margin_top_mm: float | None = None,
    margin_bottom_mm: float | None = None,
    gap_mm: float = 6.0,
    per_page: int = 0,
    landscape: bool = False,
    title: str | None = None,
    title_font_path: Path | None = None,
) -> list[Image.Image]:
    """将多行谱面图片按标准 A4 纸尺寸排版，支持独立指定上下页边距与首页标题。"""
    if not processed_images:
        return []

    a4_w_mm, a4_h_mm = (297.0, 210.0) if landscape else (210.0, 297.0)
    page_w = _mm_to_px(a4_w_mm, dpi)
    page_h = _mm_to_px(a4_h_mm, dpi)

    side_margin_px = _mm_to_px(margin_mm, dpi)
    top_margin_px = _mm_to_px(margin_mm if margin_top_mm is None else margin_top_mm, dpi)
    bottom_margin_px = _mm_to_px(margin_mm if margin_bottom_mm is None else margin_bottom_mm, dpi)
    gap_px = _mm_to_px(gap_mm, dpi)

    usable_w = max(1, page_w - 2 * side_margin_px)
    usable_h = max(1, page_h - top_margin_px - bottom_margin_px)

    title_reserve_px = 0
    if title and title.strip():
        probe = Image.new("RGB", (page_w, page_h), (255, 255, 255))
        title_reserve_px = _draw_title_banner(
            canvas=probe,
            title=title.strip(),
            left=side_margin_px,
            top=top_margin_px,
            usable_w=usable_w,
            dpi=dpi,
            font_path=title_font_path,
        )
        probe.close()

    scaled_items: list[Image.Image] = []
    for img in processed_images:
        scale = usable_w / max(1, img.width)
        new_w = max(1, int(round(img.width * scale)))
        new_h = max(1, int(round(img.height * scale)))
        scaled_items.append(img.resize((new_w, new_h), Image.Resampling.LANCZOS))

    groups: list[list[Image.Image]] = []
    if per_page > 0:
        for i in range(0, len(scaled_items), per_page):
            groups.append(scaled_items[i : i + per_page])
    else:
        idx = 0
        while idx < len(scaled_items):
            page_usable_h = max(1, usable_h - (title_reserve_px if idx == 0 else 0))
            current_group: list[Image.Image] = []
            used_h = 0
            while idx < len(scaled_items):
                item = scaled_items[idx]
                add_h = item.height if not current_group else (gap_px + item.height)
                if current_group and (used_h + add_h > page_usable_h):
                    break
                current_group.append(item)
                used_h += add_h
                idx += 1
            groups.append(current_group)

    pages: list[Image.Image] = []
    for page_idx, group in enumerate(groups):
        canvas = Image.new("RGB", (page_w, page_h), (255, 255, 255))
        y = top_margin_px
        if page_idx == 0 and title and title.strip():
            used_title_h = _draw_title_banner(
                canvas=canvas,
                title=title.strip(),
                left=side_margin_px,
                top=top_margin_px,
                usable_w=usable_w,
                dpi=dpi,
                font_path=title_font_path,
            )
            y = top_margin_px + used_title_h

        page_usable_h = max(1, page_h - bottom_margin_px - y)
        total_h = sum(im.height for im in group) + gap_px * max(0, len(group) - 1)

        if total_h > page_usable_h and total_h > 0:
            shrink = page_usable_h / total_h
            resized_group = [
                im.resize(
                    (max(1, int(round(im.width * shrink))), max(1, int(round(im.height * shrink)))),
                    Image.Resampling.LANCZOS,
                )
                for im in group
            ]
        else:
            resized_group = group

        for im in resized_group:
            x = side_margin_px + (usable_w - im.width) // 2
            canvas.paste(im, (x, y))
            y += im.height + gap_px
        pages.append(canvas)

    for im in scaled_items:
        im.close()

    print(f"A4 排版完成：共 {len(processed_images)} 行谱面 -> {len(pages)} 页 A4（{'横向' if landscape else '纵向'}）。")
    return pages


def export_pdf(
    images: list[Path],
    output_pdf: Path,
    dpi: float,
    clean_highlight: bool = False,
    a4_layout: bool = False,
    margin_mm: float = 12.0,
    margin_top_mm: float | None = None,
    margin_bottom_mm: float | None = None,
    gap_mm: float = 6.0,
    per_page: int = 0,
    landscape: bool = False,
    title: str | None = None,
    title_font_path: Path | None = None,
) -> None:
    """仅使用 Pillow 将保留的谱面图片合并导出为 PDF，可选清洗高亮竖条、A4 排版与标题。"""
    if not images:
        raise ValueError("没有可导出的谱面图片。")
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    processed_images: list[Image.Image] = []
    pages: list[Image.Image] = []
    try:
        for p in images:
            with Image.open(p) as src:
                processed = clean_highlight_bar(src) if clean_highlight else src.convert("RGB")
                processed_images.append(processed)

        if a4_layout:
            pages = compose_a4_pages(
                processed_images=processed_images,
                dpi=dpi,
                margin_mm=margin_mm,
                margin_top_mm=margin_top_mm,
                margin_bottom_mm=margin_bottom_mm,
                gap_mm=gap_mm,
                per_page=per_page,
                landscape=landscape,
                title=title,
                title_font_path=title_font_path,
            )
            out_list = pages
        else:
            if title and title.strip():
                first = processed_images[0]
                banner_h = _mm_to_px(18.0, dpi)
                header_page = Image.new("RGB", (first.width, first.height + banner_h), (255, 255, 255))
                _draw_title_banner(
                    canvas=header_page,
                    title=title.strip(),
                    left=0,
                    top=_mm_to_px(2.0, dpi),
                    usable_w=first.width,
                    dpi=dpi,
                    font_path=title_font_path,
                )
                header_page.paste(first, (0, banner_h))
                first.close()
                processed_images[0] = header_page
            out_list = processed_images

        first, rest = out_list[0], out_list[1:]
        first.save(output_pdf, format="PDF", resolution=dpi, save_all=True, append_images=rest)
    finally:
        for im in processed_images:
            im.close()
        for im in pages:
            im.close()


def _parse_crop_ratio(text: str) -> tuple[float, float, float, float]:
    """解析 'left,top,right,bottom' 比例参数（0~1）。"""
    parts = [float(x.strip()) for x in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--measure-crop 必须是 4 个逗号分隔的小数，例如 0.0,0.0,0.12,0.18")
    return parts[0], parts[1], parts[2], parts[3]


def main() -> None:
    """命令行入口：PDF/图片目录去重、查漏、高亮清洗、标题绘制与 A4 打印排版。"""
    parser = argparse.ArgumentParser(
        description="谱面 PDF/图片目录的黑帧过滤、去重、高亮清洗、小节号校验与 A4 打印排版工具"
    )
    parser.add_argument("input_path", type=Path, help="输入的 PDF 文件路径，或抽帧/去重图片所在目录")
    parser.add_argument("--patterns", nargs="+", default=["*.png", "*.jpg", "*.jpeg"], help="目录模式下匹配的文件通配符")
    parser.add_argument("--threshold", type=int, default=5, help="pHash 差异阈值（<= 该值视为重复）")
    parser.add_argument("--min-brightness", type=float, default=25.0, help="黑帧平均亮度阈值")
    parser.add_argument("--binarize", type=int, default=180, help="二值化阈值，用于比对前抹除浅色高亮光标")
    parser.add_argument(
        "--drop-first",
        type=int,
        default=1,
        help="优先移除去重后的前 N 行乐谱（默认 1，用于剔除开头被手遮挡的第一行）",
    )
    parser.add_argument("--check-measures", action="store_true", help="启用左上角小节号 OCR 校验（需 tesseract）")
    parser.add_argument(
        "--measure-crop",
        type=_parse_crop_ratio,
        default=(0.0, 0.0, 0.12, 0.18),
        help="左上角小节号裁切比例 left,top,right,bottom，默认 0.0,0.0,0.12,0.18",
    )
    parser.add_argument("--dedup-by-measure", action="store_true", help="OCR 识别到重复小节号时自动移除后续重复页")
    parser.add_argument("--trash-dir", type=Path, default=None, help="将重复/黑帧移动到该目录（推荐）")
    parser.add_argument("--delete", action="store_true", help="直接删除重复/黑帧（慎用）")
    parser.add_argument("--dry-run", action="store_true", help="仅预览识别结果，不移动也不删除")
    parser.add_argument("--clean-highlight", action="store_true", help="导出 PDF 时清除蓝色/绿色高亮竖条并转成黑白谱")
    parser.add_argument("--a4", action="store_true", help="按标准 A4 纸尺寸自动拼版，适合直接打印")
    parser.add_argument("--a4-landscape", action="store_true", help="使用 A4 横向排版（需配合 --a4）")
    parser.add_argument("--a4-margin-mm", type=float, default=12.0, help="A4 默认页边距（毫米），默认 12")
    parser.add_argument("--a4-margin-top-mm", type=float, default=None, help="A4 上页边距（毫米），默认同 --a4-margin-mm")
    parser.add_argument("--a4-margin-bottom-mm", type=float, default=None, help="A4 下页边距（毫米），默认同 --a4-margin-mm")
    parser.add_argument("--a4-gap-mm", type=float, default=6.0, help="A4 页内相邻谱行间距（毫米），默认 6")
    parser.add_argument("--per-page", type=int, default=0, help="每页 A4 强制排几行（0 表示按高度自动排满）")
    parser.add_argument("--title", default=None, help="乐谱标题，例如：--title \"CANON IN D\"")
    parser.add_argument("--title-font", type=Path, default=None, help="可选：自定义标题字体文件路径（.ttf/.ttc）")
    parser.add_argument("-o", "--output-pdf", type=Path, default=None, help="可选：将处理结果导出为 PDF")
    parser.add_argument("--dpi", type=float, default=200.0, help="导出 PDF 分辨率（打印推荐 200~300）")
    args = parser.parse_args()

    temp_pdf_dir: Path | None = None
    work_input_dir = args.input_path

    try:
        if work_input_dir.is_file() and work_input_dir.suffix.lower() == ".pdf":
            temp_pdf_dir = Path(tempfile.mkdtemp(prefix=".pdf_frames_"))
            work_input_dir = extract_images_from_pdf(work_input_dir, temp_pdf_dir)

        kept = dedup_images(
            input_dir=work_input_dir,
            patterns=tuple(args.patterns),
            threshold=args.threshold,
            min_brightness=args.min_brightness,
            binarize_threshold=args.binarize,
            trash_dir=args.trash_dir,
            delete_direct=args.delete,
            dry_run=args.dry_run,
            drop_first=args.drop_first,
        )

        if args.check_measures:
            kept = check_measures(
                kept_images=kept,
                crop_ratio=args.measure_crop,
                dedup_by_measure=args.dedup_by_measure,
                trash_dir=args.trash_dir,
                delete_direct=args.delete,
                dry_run=args.dry_run,
            )

        check_potential_gaps(
            kept_images=kept,
            binarize_threshold=args.binarize,
        )

        if args.output_pdf and not args.dry_run:
            export_pdf(
                images=kept,
                output_pdf=args.output_pdf,
                dpi=args.dpi,
                clean_highlight=args.clean_highlight,
                a4_layout=args.a4,
                margin_mm=args.a4_margin_mm,
                margin_top_mm=args.a4_margin_top_mm,
                margin_bottom_mm=args.a4_margin_bottom_mm,
                gap_mm=args.a4_gap_mm,
                per_page=args.per_page,
                landscape=args.a4_landscape,
                title=args.title,
                title_font_path=args.title_font,
            )
            print(f"已生成最终 PDF：{args.output_pdf}")
    finally:
        if temp_pdf_dir and temp_pdf_dir.exists():
            shutil.rmtree(temp_pdf_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
