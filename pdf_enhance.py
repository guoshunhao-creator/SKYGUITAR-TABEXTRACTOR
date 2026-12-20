"""截屏乐谱 PDF 的清晰化处理：去掉蓝色方块/底色、放大、锐化、二值化，输出适合打印的 PDF。

处理流程（每页）：
1. 取原图：页面若只是一张整页图片（截屏 PDF 的常见情况），直接取出原始分辨率的图片；否则按 200 DPI 渲染。
2. 去色块与底色：取 R/G/B 最小值作为灰度——浅蓝色方块/高亮条的最小通道值高（变成接近白色），
   蓝色/绿色高亮音符的最小通道值低（变成黑色）；再估计整页背景亮度并除掉，灰底、阴影、蓝色方块都变成纯白。
3. 放大：Lanczos 插值放大到目标打印分辨率（默认 300 DPI）。
4. 锐化 + 二值化：Otsu 自动阈值，阈值附近保留很窄的灰度过渡，边缘不起锯齿。

命令行：
    python pdf_enhance.py "pdf/Sky Guitar.pdf" --pages 3-5 -o pdf/clear.pdf
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


# ---------------------------------------------------------------- 页面读取


def _open(pdf_path: Path):
    import pypdfium2 as pdfium

    return pdfium.PdfDocument(str(pdf_path))


def page_count(pdf_path: Path) -> int:
    doc = _open(pdf_path)
    try:
        return len(doc)
    finally:
        doc.close()


def page_size_pt(pdf_path: Path, index: int) -> tuple[float, float]:
    """页面尺寸（单位：点，1/72 英寸）。"""
    doc = _open(pdf_path)
    try:
        w, h = doc[index].get_size()
        return float(w), float(h)
    finally:
        doc.close()


def render_page(pdf_path: Path, index: int, width: int) -> Image.Image:
    """把第 index 页（从 0 开始）渲染成指定宽度的图片，用于预览。"""
    doc = _open(pdf_path)
    try:
        page = doc[index]
        w, _ = page.get_size()
        img = page.render(scale=max(0.05, width / w)).to_pil().convert("RGB")
        return img
    finally:
        doc.close()


def page_source_image(pdf_path: Path, index: int, fallback_dpi: int = 200) -> Image.Image:
    """取页面的原始图像：整页只有一张图片时直接取出原图，否则按 fallback_dpi 渲染。"""
    try:
        from pypdf import PdfReader

        page = PdfReader(str(pdf_path)).pages[index]
        images = list(page.images)
        if len(images) == 1:
            img = images[0].image
            pw = float(page.mediabox.width)
            # 原图分辨率不低于 72 DPI、且没有明显裁切时才直接用（否则按渲染结果）
            if img.width >= pw * 0.9:
                if img.mode in ("RGBA", "LA", "P"):
                    bg = Image.new("RGB", img.size, (255, 255, 255))
                    rgba = img.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[-1])
                    return bg
                return img.convert("RGB")
    except Exception:  # noqa: BLE001 — 取不到就渲染
        pass
    w_pt, _ = page_size_pt(pdf_path, index)
    return render_page(pdf_path, index, int(w_pt / 72 * fallback_dpi))


def parse_pages(text: str, total: int) -> list[int]:
    """解析 “1-3,5,8-” 形式的页码（从 1 开始），返回从 0 开始的页序号列表。"""
    pages: list[int] = []
    for part in re.split(r"[,，\s]+", (text or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)\s*[-~–]\s*(\d*)", part)
        if m:
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else total
        elif part.isdigit():
            a = b = int(part)
        else:
            raise ValueError(f"无法识别的页码：{part}")
        if a > b:
            a, b = b, a
        for p in range(max(1, a), min(total, b) + 1):
            if p - 1 not in pages:
                pages.append(p - 1)
    if not pages:
        raise ValueError("没有选中任何页面")
    return pages


def extract_pages(src: Path, pages: list[int], out: Path) -> None:
    """把选中的页面（从 0 开始）原样提取为新的 PDF。"""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(str(src))
    writer = PdfWriter()
    for i in pages:
        writer.add_page(reader.pages[i])
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as fh:
        writer.write(fh)


# ---------------------------------------------------------------- 图像处理


def _otsu(values: np.ndarray) -> float:
    hist, _ = np.histogram(values, bins=256, range=(0, 256))
    total = values.size
    sum_all = np.dot(np.arange(256), hist)
    w_b = 0.0
    sum_b = 0.0
    best, thr = -1.0, 128.0
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        between = w_b * w_f * (m_b - m_f) ** 2
        if between > best:
            best, thr = between, t
    return float(thr)


def _background(gray: Image.Image) -> np.ndarray:
    """估计背景亮度：缩小后做最大值滤波（抹掉笔画）再模糊，放大回原尺寸。"""
    w, h = gray.size
    small_w = max(32, w // 8)
    small = gray.resize((small_w, max(8, int(h * small_w / w))), Image.Resampling.BILINEAR)
    size = max(3, (small_w // 60) | 1)  # 奇数窗口，大于笔画宽度
    small = small.filter(ImageFilter.MaxFilter(size)).filter(ImageFilter.GaussianBlur(size))
    return np.asarray(small.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32)


def enhance_image(
    img: Image.Image,
    target_width: int | None = None,
    remove_color: bool = True,
    strength: int = 0,
    smooth: bool = True,
    despeckle: bool = False,
) -> Image.Image:
    """清晰化单页图像，返回灰度图（白底黑字）。

    target_width：输出宽度（像素），None 表示不放大；
    remove_color：去掉蓝/绿色块和高亮条（取 RGB 最小通道作为灰度）；
    strength：-30 ~ 30，正数让笔画更粗更黑（细线容易保留），负数让笔画更细（去掉更多灰色杂质）。
    """
    rgb = np.asarray(img.convert("RGB"), dtype=np.uint8)
    if remove_color:
        gray_arr = rgb.min(axis=2)
    else:
        gray_arr = np.asarray(img.convert("L"), dtype=np.uint8)
    gray = Image.fromarray(gray_arr, "L")

    # 去背景：除以背景亮度，灰底、阴影、浅色块都变成白色
    bg = _background(gray)
    flat = np.clip(np.asarray(gray, dtype=np.float32) / np.maximum(bg, 1.0) * 255.0, 0, 255)
    gray = Image.fromarray(flat.astype(np.uint8), "L")
    # 阈值在去背景之后、放大之前计算（放大和锐化会改变灰度分布）
    thr = float(np.clip(_otsu(flat.astype(np.uint8)) + strength, 40, 230))

    scale = 1.0
    if target_width and target_width > gray.width:
        scale = target_width / gray.width
        gray = gray.resize((target_width, max(1, round(gray.height * scale))), Image.Resampling.LANCZOS)

    # 锐化：半径随放大倍数增加
    radius = max(1.0, 1.2 * scale)
    gray = gray.filter(ImageFilter.UnsharpMask(radius=radius, percent=160, threshold=2))
    arr = np.asarray(gray, dtype=np.float32)

    if smooth:
        # 阈值附近 ±ramp 之间线性过渡，边缘不发毛
        ramp = 10.0 + 4.0 * scale
        out = np.clip((arr - (thr - ramp)) / (2 * ramp), 0, 1) * 255.0
    else:
        out = np.where(arr > thr, 255.0, 0.0)
    result = Image.fromarray(out.astype(np.uint8), "L")

    if despeckle:
        # 中值滤波去掉孤立噪点（会让很细的线变断，默认关闭）
        result = result.filter(ImageFilter.MedianFilter(3))
    return result


# ---------------------------------------------------------------- 输出


def build_pdf(images: list[Image.Image], page_sizes_pt: list[tuple[float, float]], out: Path) -> None:
    """按原页面尺寸把处理后的图片写成 PDF（分辨率由图片宽度和页面宽度算出）。"""
    if not images:
        raise ValueError("没有可输出的页面")
    out.parent.mkdir(parents=True, exist_ok=True)
    pages = [im.convert("L") for im in images]
    # Pillow 的 PDF 输出按第一页的 resolution 计算所有页；各页 DPI 一致时尺寸都准确
    dpi = pages[0].width / (page_sizes_pt[0][0] / 72.0)
    pages[0].save(out, format="PDF", resolution=dpi, save_all=True, append_images=pages[1:])


def enhance_pdf(
    src: Path,
    out: Path,
    pages: list[int] | None = None,
    dpi: int = 300,
    remove_color: bool = True,
    strength: int = 0,
    progress=None,
) -> int:
    """处理 PDF 的指定页面（从 0 开始，None 为全部），返回输出页数。"""
    total = page_count(src)
    pages = pages if pages is not None else list(range(total))
    results: list[Image.Image] = []
    sizes: list[tuple[float, float]] = []
    for k, i in enumerate(pages):
        size = page_size_pt(src, i)
        img = page_source_image(src, i)
        target_w = int(size[0] / 72.0 * dpi)
        results.append(enhance_image(img, target_width=target_w, remove_color=remove_color, strength=strength))
        sizes.append(size)
        if progress:
            progress((k + 1) / len(pages))
    build_pdf(results, sizes, out)
    return len(results)


def main() -> None:
    parser = argparse.ArgumentParser(description="截屏乐谱 PDF 清晰化：去蓝色方块、放大、锐化、二值化")
    parser.add_argument("input", type=Path, help="输入 PDF")
    parser.add_argument("-o", "--output", type=Path, required=True, help="输出 PDF")
    parser.add_argument("--pages", default=None, help="页码范围，如 1-3,5（默认全部）")
    parser.add_argument("--dpi", type=int, default=300, help="输出分辨率，默认 300")
    parser.add_argument("--keep-color", action="store_true", help="不去除彩色色块（默认去除）")
    parser.add_argument("--strength", type=int, default=0, help="-30~30，正数笔画更粗，负数更细")
    args = parser.parse_args()
    total = page_count(args.input)
    pages = parse_pages(args.pages, total) if args.pages else None
    n = enhance_pdf(
        args.input, args.output, pages=pages, dpi=args.dpi, remove_color=not args.keep_color, strength=args.strength
    )
    print(f"完成：{n} 页 -> {args.output}")


if __name__ == "__main__":
    main()
