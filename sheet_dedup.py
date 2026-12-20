"""提取出的谱面行自动去重：以每行左上角的小节号为主要依据。

视频抽帧后每行乐谱可能被保留多张（播放光标位置不同、叠加了红圈或下载横幅、
乐曲反复时画面回到前面的行等）。这里在 tab_snap 的画面去重之后再分析一遍：

- 小节号：在第一条谱线上方、乐谱左端附近找数字，把数字图形归一化后比较。
  小节号相同就是同一行（不要求相邻，能处理反复时滚回前面的行）；
  没有小节号的通常是第一行，排在所有带小节号的行之前的这些图归为一组。
  不需要 OCR：只比较数字的形状是否相同，不读出具体数字。
- 每组只保留一张：优先选没有红圈、横幅等彩色遮挡的那张；
  只在该组第一次连续出现的几张里挑，保证生成 PDF 时行的先后顺序不变。
- 模糊画面：清晰度明显低于其他行的（片尾、转场叠化），也排除。

结果只是“默认不勾选”的建议，图片本身不删除，用户在网页上可以随时恢复。
"""

from __future__ import annotations

from collections import deque
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image

VERSION = 1  # 算法改动后加一，网页会对已有的提取结果重新分析

DARK = 150  # 灰度低于此值视为墨迹
STAFF_LINE_RATIO = 0.5  # 一行中墨迹占比超过此值视为谱线
SIG_H, SIG_W = 24, 48  # 小节号图形归一化后的大小
SIG_DIFF_MAX = 0.3  # 不同像素数 / 墨迹像素数 低于此值视为同一个小节号（实测相同约 0～0.1，不同 >1）
BLUR_RATIO = 0.55  # 清晰度低于全部行中位数的这个比例视为模糊画面
FIRST_ROW_HASH = 10  # 反复时滚回第一行：与第一行的画面哈希差不超过此值视为同一行


def _gray(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("L"), dtype=np.int16)


def _staff_top(ink: np.ndarray) -> tuple[int, int] | None:
    """第一条谱线的 y 坐标和它的左端 x 坐标。"""
    h, w = ink.shape
    ratios = ink.mean(axis=1)
    rows = np.nonzero(ratios > STAFF_LINE_RATIO)[0]
    if rows.size == 0:
        return None
    y = int(rows[0])
    xs = np.nonzero(ink[y])[0]
    return y, int(xs[0])


def _components(mask: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """四连通区域：返回 (top, left, bottom, right, 像素数)，bottom/right 不含。"""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        seen[y0, x0] = True
        q = deque([(y0, x0)])
        t, l, b, r, n = y0, x0, y0, x0, 0
        while q:
            y, x = q.popleft()
            n += 1
            t, l, b, r = min(t, y), min(l, x), max(b, y), max(r, x)
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((ny, nx))
        out.append((int(t), int(l), int(b) + 1, int(r) + 1, n))
    return out


def measure_signature(img: Image.Image) -> np.ndarray | None:
    """左上角小节号的归一化图形（布尔数组）；找不到数字时返回 None。"""
    gray = _gray(img)
    h, w = gray.shape
    ink = gray < DARK
    found = _staff_top(ink)
    if found is None:
        return None
    top, x0 = found
    # 小节号在第一条谱线上方、乐谱左端附近；右边界避开速度记号等
    y1 = max(0, top - int(h * 0.02))
    y0 = max(0, top - int(h * 0.22))
    xa = max(0, x0 - int(w * 0.02))
    xb = min(w, x0 + int(w * 0.05))
    if y1 - y0 < 6 or xb - xa < 6:
        return None
    region = ink[y0:y1, xa:xb]
    rh, rw = region.shape
    digits = []
    for t, l, b, r, n in _components(region):
        ch, cw = b - t, r - l
        if b >= rh - 1:  # 碰到下边界：是向下连到谱表的花括号、谱号等
            continue
        if not (0.02 * h <= ch <= 0.09 * h) or cw > ch * 1.2 or n < 6:
            continue
        digits.append((t, l, b, r))
    if not digits:
        return None
    t = min(d[0] for d in digits)
    l = min(d[1] for d in digits)
    b = max(d[2] for d in digits)
    r = max(d[3] for d in digits)
    glyph = Image.fromarray((region[t:b, l:r] * 255).astype(np.uint8))
    # 保持宽高比放进固定大小的画布：位数不同的小节号宽度不同，不会被拉成一样
    scale = SIG_H / glyph.height
    gw = max(1, min(SIG_W, round(glyph.width * scale)))
    glyph = glyph.resize((gw, SIG_H), Image.Resampling.BILINEAR)
    canvas = np.zeros((SIG_H, SIG_W), dtype=bool)
    canvas[:, :gw] = np.asarray(glyph) > 127
    return canvas


def same_measure(a: np.ndarray, b: np.ndarray) -> bool:
    ink = max(int(a.sum()), int(b.sum()), 1)
    return int((a ^ b).sum()) / ink < SIG_DIFF_MAX


def sharpness(img: Image.Image) -> float:
    """平均梯度强度：模糊画面的笔画边缘变软，数值明显偏低。"""
    g = _gray(img).astype(np.float32)
    return float(np.abs(np.diff(g, axis=1)).mean() + np.abs(np.diff(g, axis=0)).mean())


def clutter(img: Image.Image) -> int:
    """鲜艳彩色像素数：红圈、下载横幅等遮挡越多越大（浅蓝播放光标饱和度低，不计入）。"""
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = (mx - mn) * 255 // np.maximum(mx, 1)
    return int(((sat > 120) & (mx > 80)).sum())


def _shape_hash(img: Image.Image) -> imagehash.ImageHash:
    """二值化后的感知哈希（去掉浅色播放光标），用于比较没有小节号的行。"""
    return imagehash.phash(img.convert("L").point(lambda p: 255 if p > 180 else 0))


def analyze(paths: list[Path]) -> dict:
    """分析一组按顺序排列的谱面图片，返回建议排除的图片及原因。

    返回 {"version", "numbered", "excluded": {文件名: 原因}, "dup_of": {重复的文件名: 保留的文件名},
    "groups": [[文件名, ...], ...]}。
    """
    names = [p.name for p in paths]
    sigs: list[np.ndarray | None] = []
    sharp: list[float] = []
    dirt: list[int] = []
    hashes: list[imagehash.ImageHash] = []
    for p in paths:
        with Image.open(p) as src:
            img = src.convert("RGB")
        sigs.append(measure_signature(img))
        sharp.append(sharpness(img))
        dirt.append(clutter(img))
        hashes.append(_shape_hash(img))

    excluded: dict[str, str] = {}
    dup_of: dict[str, str] = {}  # 重复的图片 → 该行保留的那张
    # 1. 模糊画面
    blurry: set[int] = set()
    if len(paths) >= 3:
        med = float(np.median(sharp))
        blurry = {i for i, s in enumerate(sharp) if s < med * BLUR_RATIO}
        for i in blurry:
            excluded[names[i]] = "画面模糊（片尾或转场画面）"

    # 2. 按小节号分组
    numbered = sum(1 for i, s in enumerate(sigs) if s is not None and i not in blurry) >= 2
    groups: list[list[int]] = []
    if numbered:
        group_of: dict[int, int] = {}
        reps: list[np.ndarray | None] = []  # 每组的代表小节号（None 表示没有小节号的第一行）
        first_numbered = next(i for i, s in enumerate(sigs) if s is not None and i not in blurry)
        for i, s in enumerate(sigs):
            if i in blurry:
                continue
            if s is None:
                key = next((g for g, r in enumerate(reps) if r is None), None)
                if i > first_numbered:
                    # 带小节号的行之后又出现没有小节号的：只有画面和第一行很像（反复时滚回开头）才算重复
                    if key is None or min(hashes[i] - hashes[j] for j in groups[key]) > FIRST_ROW_HASH:
                        continue
            else:
                key = next((g for g, r in enumerate(reps) if r is not None and same_measure(r, s)), None)
            if key is None:
                reps.append(s)
                groups.append([])
                key = len(groups) - 1
            groups[key].append(i)
            group_of[i] = key

        for members in groups:
            if len(members) < 2:
                continue
            # 只在第一次连续出现的几张里挑，保证顺序；其余（含反复时再次出现的）都排除
            run = [members[0]]
            for i in members[1:]:
                between = range(run[-1] + 1, i)
                if all(j in blurry or group_of.get(j) == group_of[members[0]] for j in between):
                    run.append(i)
                else:
                    break
            best = min(run, key=lambda i: (dirt[i], -sharp[i]))
            why = "小节号相同" if sigs[best] is not None else "都是没有小节号的第一行"
            for i in members:
                if i != best:
                    excluded[names[i]] = why
                    dup_of[names[i]] = names[best]

    return {
        "version": VERSION,
        "numbered": numbered,
        "excluded": excluded,
        "dup_of": dup_of,
        "groups": [[names[i] for i in g] for g in groups],
    }


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="按左上角小节号对谱面行去重（只输出建议，不改动文件）")
    ap.add_argument("folder", type=Path, help="存放 sheet_*.png 的目录")
    args = ap.parse_args()
    files = sorted(args.folder.glob("sheet_*.png"))
    print(json.dumps(analyze(files), ensure_ascii=False, indent=2))
