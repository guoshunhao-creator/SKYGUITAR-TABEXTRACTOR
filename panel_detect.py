"""自动识别视频画面中的乐谱面板区域（针对 SKY GUITAR 一类“上方演奏画面 + 下方浅色谱面”的视频）。

思路：
- 先找谱线：五线谱/六线谱是一组 4~6 条等间距、横向很长的细线，比上下紧邻的浅色背景明显更暗。
- 以谱线组为种子向四周扩展，直到碰到非浅色区域（演奏画面），得到整块谱面，
  因此谱面在下方、上方、左上角等任意位置都能识别；片头等没有谱线的画面不会被误判。
- 找不到谱线时，退回“横跨大半画面宽度的最长浅色横带”方法。
- 多个采样帧各自检测，取一致的结果，并取其中最大的范围，避免切掉顶部的速度记号、把位标记等。
- 面板上覆盖的红框（如开头的左右手指法示意图）逐帧检测后涂白，避免混入谱面。
"""

from __future__ import annotations

import re
import shutil
import statistics
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from PIL import Image

BRIGHT_LEVEL = 190  # 灰度高于此值视为“谱面底色”
ROW_BRIGHT_RATIO = 0.55  # 一行中亮像素占比超过此值视为面板行
MIN_PANEL_RATIO = 0.15  # 面板高度至少占画面高度的比例
GAP_CLOSE_RATIO = 0.02  # 合并面板内部的暗行缝隙（谱线、粗符尾等），占画面高度比例


@dataclass
class PanelBox:
    """面板区域，单位为像素（相对原始分辨率）。"""

    left: int
    top: int
    right: int
    bottom: int
    frame_w: int
    frame_h: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def to_ffmpeg_crop(self) -> str:
        """转为 ffmpeg crop=w:h:x:y 参数（宽高取偶数，兼容部分编码器）。"""
        w = self.width - (self.width % 2)
        h = self.height - (self.height % 2)
        return f"{w}:{h}:{self.left}:{self.top}"

    def to_dict(self) -> dict:
        return asdict(self)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """返回布尔数组中连续 True 段的 [start, end) 列表。"""
    padded = np.concatenate([[False], mask.astype(bool), [False]])
    diff = np.diff(padded.astype(np.int8))
    starts = np.flatnonzero(diff == 1)
    ends = np.flatnonzero(diff == -1)
    return list(zip(starts.tolist(), ends.tolist()))


def _close_gaps(mask: np.ndarray, max_gap: int) -> np.ndarray:
    """把两段 True 之间长度不超过 max_gap 的 False 缝隙填平。"""
    out = mask.copy()
    runs = _runs(mask)
    for (_, e1), (s2, _) in zip(runs, runs[1:]):
        if s2 - e1 <= max_gap:
            out[e1:s2] = True
    return out


def _bright_band(gray: np.ndarray) -> tuple[int, int, int, int] | None:
    """备用方法：找横跨大半画面宽度的最长浅色横带（谱面整宽时有效）。"""
    h, w = gray.shape
    bright = gray > BRIGHT_LEVEL
    row_ratio = bright.mean(axis=1)
    rows = _close_gaps(row_ratio > ROW_BRIGHT_RATIO, max(1, int(h * GAP_CLOSE_RATIO)))
    runs = [r for r in _runs(rows) if (r[1] - r[0]) >= h * MIN_PANEL_RATIO]
    if not runs:
        return None
    top, bottom = max(runs, key=lambda r: r[1] - r[0])

    col_ratio = bright[top:bottom].mean(axis=0)
    cols = _close_gaps(col_ratio > ROW_BRIGHT_RATIO, max(1, int(w * GAP_CLOSE_RATIO)))
    col_runs = [r for r in _runs(cols) if (r[1] - r[0]) >= w * 0.3]
    if not col_runs:
        return None
    left, right = max(col_runs, key=lambda r: r[1] - r[0])
    return left, top, right, bottom


def find_staff_lines(gray: np.ndarray) -> list[tuple[int, int, int]]:
    """找谱线：横向很长的细线，比紧邻的上下方背景明显更暗，且背景是浅色。返回 [(y, x0, x1)]。

    用“上下对比度”而不是固定的深色阈值，谱面缩小、谱线变浅变细时也能找到。
    """
    h, w = gray.shape
    g = gray.astype(np.int16)
    line = np.zeros((h, w), dtype=bool)
    for d in (2, 3):  # 谱线粗 1~2 像素时上下 2 像素处是背景；粗一些时看 3 像素处
        if h <= 2 * d:
            continue
        up, down, mid = g[: h - 2 * d], g[2 * d :], g[d : h - d]
        bg = np.minimum(up, down)
        line[d : h - d] |= (bg - mid > 30) & (bg > 180)
    # 横向膨胀 1 像素，补上抗锯齿造成的细小断点
    lm = line.copy()
    lm[:, 1:] |= line[:, :-1]
    lm[:, :-1] |= line[:, 1:]
    min_len = max(20, int(w * 0.15))

    # 谱线会被音符、符杆、TAB 数字打断：先把小于 gap 的缺口连起来，
    # 再取谱线像素最多的那一段作为这条线的左右范围（排除画面别处的琴弦、文字等干扰）
    gap = max(4, int(w * 0.03))
    cand: dict[int, tuple[int, int]] = {}
    for y in np.flatnonzero(lm.sum(axis=1) >= min_len):
        row = lm[y]
        segs = _runs(_close_gaps(row, gap))
        x0, x1 = max(segs, key=lambda r: int(row[r[0] : r[1]].sum()))
        count = int(row[x0:x1].sum())
        if count >= min_len and count >= 0.6 * (x1 - x0):  # 大部分是谱线像素，排除分散的文字
            cand[int(y)] = (x0, x1)

    lines: list[tuple[int, int, int]] = []
    ys = sorted(cand)
    i = 0
    while i < len(ys):
        j = i
        while j + 1 < len(ys) and ys[j + 1] == ys[j] + 1:
            j += 1
        y0, y1 = ys[i], ys[j]
        i = j + 1
        if y1 - y0 + 1 > max(3, h // 150):  # 太粗的不是谱线
            continue
        x0 = min(cand[y][0] for y in range(y0, y1 + 1))
        x1 = max(cand[y][1] for y in range(y0, y1 + 1))
        lines.append(((y0 + y1) // 2, x0, x1))
    return lines


def group_staves(lines: list[tuple[int, int, int]], frame_h: int) -> list[list[tuple[int, int, int]]]:
    """把谱线分组：间距大致相等、左右范围重合的 4 条以上为一组（五线谱 5 条、六线谱 6 条）。"""
    staves: list[list[tuple[int, int, int]]] = []
    group: list[tuple[int, int, int]] = []
    max_gap = max(4, int(frame_h * 0.05))

    def overlap(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
        inter = min(a[2], b[2]) - max(a[1], b[1])
        return inter / max(1, min(a[2] - a[1], b[2] - b[1]))

    for line in sorted(lines):
        if group:
            gap = line[0] - group[-1][0]
            first_gap = group[1][0] - group[0][0] if len(group) >= 2 else None
            ok = 2 <= gap <= max_gap and overlap(line, group[-1]) > 0.7
            if ok and first_gap is not None:
                ok = 0.75 * first_gap <= gap <= 1.33 * first_gap
            if ok:
                group.append(line)
                continue
            if len(group) >= 4:
                staves.append(group)
            # 当前线可能是新一组的开头
            group = [line]
        else:
            group = [line]
    if len(group) >= 4:
        staves.append(group)
    return staves


def _grow_box(gray: np.ndarray, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """从谱线范围向四周扩展，直到碰到非浅色区域（演奏画面），得到整块谱面。"""
    h, w = gray.shape
    bright = gray > BRIGHT_LEVEL
    left, top, right, bottom = box
    gap_y = max(2, int(h * GAP_CLOSE_RATIO))
    gap_x = max(2, int(w * GAP_CLOSE_RATIO))

    def extend(get_ratio, start: int, step: int, limit: int, gap: int) -> int:
        """沿 step 方向逐行/列前进，连续 gap 行/列都不够亮时停止，返回最后一个亮的位置。"""
        pos, last_ok, misses = start, start, 0
        while 0 <= pos + step < limit + (1 if step > 0 else 0) and (pos + step) != limit:
            pos += step
            if get_ratio(pos) > 0.5:
                last_ok, misses = pos, 0
            else:
                misses += 1
                if misses > gap:
                    break
        return last_ok

    for _ in range(2):  # 横向扩展后纵向范围可能变化，再来一遍
        top = extend(lambda y: bright[y, left:right].mean(), top, -1, h, gap_y)
        bottom = extend(lambda y: bright[y, left:right].mean(), bottom, 1, h, gap_y)
        left = extend(lambda x: bright[top:bottom + 1, x].mean(), left, -1, w, gap_x)
        right = extend(lambda x: bright[top:bottom + 1, x].mean(), right, 1, w, gap_x)
    return left, top, right + 1, bottom + 1


def detect_panel_in_gray(gray: np.ndarray) -> tuple[int, int, int, int] | None:
    """在单帧灰度图中检测谱面区域，返回 (left, top, right, bottom)，找不到返回 None。

    先找五线谱/六线谱的谱线组作为种子，再向四周扩展到浅色谱面的边界，
    因此谱面位于下方、上方、左上角等位置都能识别；没有谱线时退回浅色横带方法。
    """
    h, w = gray.shape
    staves = group_staves(find_staff_lines(gray), h)
    if staves:
        # 以最长的一组谱线为准，只合并与它左右范围重合的其他组（同一块谱面）
        main = max(staves, key=lambda g: max(l[2] for l in g) - min(l[1] for l in g))
        mx0, mx1 = min(l[1] for l in main), max(l[2] for l in main)
        same = [
            g for g in staves
            if min(mx1, max(l[2] for l in g)) - max(mx0, min(l[1] for l in g)) > 0.5 * (mx1 - mx0)
        ]
        seed = (
            min(l[1] for g in same for l in g),
            min(l[0] for g in same for l in g),
            max(l[2] for g in same for l in g),
            max(l[0] for g in same for l in g),
        )
        box = _grow_box(gray, seed)
        if (box[2] - box[0]) >= w * 0.2 and (box[3] - box[1]) >= h * 0.1:
            return box
    return _bright_band(gray)


def is_panel_frame(img: Image.Image, min_bright_ratio: float = 0.5) -> bool:
    """判断一张已裁切的帧是否确实是谱面（而不是片头、转场或演奏画面）。"""
    gray = np.asarray(img.convert("L"), dtype=np.uint8)
    return float((gray > BRIGHT_LEVEL).mean()) >= min_bright_ratio


def find_overlay_box(img: Image.Image) -> tuple[int, int] | None:
    """检测谱面上覆盖的红框（如指法示意图），返回需要涂白的横向区间 [x0, x1)。"""
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    h, w, _ = rgb.shape
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    red = (r > 150) & (g < 90) & (b < 90)
    col_ratio = red.mean(axis=0)
    red_cols = np.flatnonzero(col_ratio > 0.5)
    if red_cols.size == 0:
        return None
    x_min, x_max = int(red_cols.min()), int(red_cols.max())
    pad = max(2, w // 200)
    if x_max - x_min > w * 0.05:
        # 左右两条竖边都在：涂白两边之间
        return max(0, x_min - pad), min(w, x_max + pad + 1)
    # 只看到一条竖边：判断框位于左侧还是右侧
    if x_min >= w / 2:
        return max(0, x_min - pad), w
    return 0, min(w, x_max + pad + 1)


def mask_overlay(img: Image.Image) -> tuple[Image.Image, tuple[int, int] | None]:
    """把红框覆盖区涂白，返回 (新图, 涂白区间)。没有红框时原样返回。"""
    span = find_overlay_box(img)
    if span is None:
        return img, None
    out = img.convert("RGB").copy()
    arr = np.asarray(out).copy()
    arr[:, span[0] : span[1]] = 255
    return Image.fromarray(arr), span


def _ffmpeg_bin() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("未找到 ffmpeg，请先安装（macOS: brew install ffmpeg）。")
    return exe


def _ffmpeg_info(video_path: Path) -> str:
    """读取 `ffmpeg -i` 的输出（不依赖 ffprobe）。"""
    result = subprocess.run(
        [_ffmpeg_bin(), "-hide_banner", "-i", str(video_path)], capture_output=True, text=True, check=False
    )
    return result.stderr or ""


def probe_duration(video_path: Path) -> float | None:
    """读取视频时长（秒），失败返回 None。"""
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", _ffmpeg_info(video_path))
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def _probe_resolution(video_path: Path) -> tuple[int, int] | None:
    """读取视频分辨率 (宽, 高)，失败返回 None。"""
    for line in _ffmpeg_info(video_path).splitlines():
        if "Video:" in line:
            m = re.search(r"[ ,](\d{2,5})x(\d{2,5})[ ,\[]", line)
            if m:
                return int(m.group(1)), int(m.group(2))
    return None


@dataclass
class PanelDetection:
    box: PanelBox
    start_sec: float  # 第一次出现面板的采样时间
    end_sec: float  # 最后一次出现面板的采样时间
    sample_interval: float
    samples_total: int
    samples_with_panel: int

    def to_dict(self) -> dict:
        d = asdict(self)
        d["crop"] = self.box.to_ffmpeg_crop()
        return d


def detect_panel(
    video_path: Path,
    sample_interval: float = 5.0,
    start: str | None = None,
    end: str | None = None,
    analysis_width: int = 960,
) -> PanelDetection:
    """对视频按固定间隔采样，检测乐谱面板的位置以及面板出现的时间范围。"""
    work = Path(tempfile.mkdtemp(prefix=".panel_probe_"))
    try:
        cmd = [_ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y"]
        if start:
            cmd += ["-ss", start]
        if end:
            cmd += ["-to", end]
        cmd += [
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{sample_interval},scale={analysis_width}:-2",
            str(work / "p_%05d.png"),
        ]
        subprocess.run(cmd, check=True)
        samples = sorted(work.glob("p_*.png"))
        if not samples:
            raise RuntimeError("采样失败：未能从视频中读取任何画面。")

        # 原始分辨率，用于把检测结果换算回去
        with Image.open(samples[0]) as im0:
            aw, ah = im0.size
        full_w, full_h = _probe_resolution(video_path) or (aw, ah)
        sx, sy = full_w / aw, full_h / ah

        offset = _parse_time(start) if start else 0.0
        hits: list[tuple[float, tuple[int, int, int, int]]] = []
        for i, path in enumerate(samples):
            with Image.open(path) as im:
                gray = np.asarray(im.convert("L"), dtype=np.uint8)
            box = detect_panel_in_gray(gray)
            if box:
                hits.append((offset + i * sample_interval, box))

        if not hits:
            raise RuntimeError("没有在视频中找到浅色乐谱面板，请改用手动 --crop。")

        # 以四条边的中位数为基准，剔除异常帧（如整屏白色的片尾、个别误检）
        med = [statistics.median(b[k] for _, b in hits) for k in range(4)]
        tol_x, tol_y = max(3, int(aw * 0.04)), max(3, int(ah * 0.04))
        consistent = [
            (t, b)
            for t, b in hits
            if all(abs(b[k] - med[k]) <= (tol_x if k in (0, 2) else tol_y) for k in range(4))
        ]
        if not consistent:
            consistent = hits

        # 上边界取一致帧中最靠上的值（不切字母），左右取最宽，下边界取最靠下
        left = min(b[0] for _, b in consistent)
        top = min(b[1] for _, b in consistent)
        right = max(b[2] for _, b in consistent)
        bottom = max(b[3] for _, b in consistent)

        box = PanelBox(
            left=max(0, int(left * sx)),
            top=max(0, int(top * sy)),
            right=min(full_w, int(round(right * sx))),
            bottom=min(full_h, int(round(bottom * sy))),
            frame_w=full_w,
            frame_h=full_h,
        )
        times = [t for t, _ in consistent]
        return PanelDetection(
            box=box,
            start_sec=min(times),
            end_sec=max(times),
            sample_interval=sample_interval,
            samples_total=len(samples),
            samples_with_panel=len(consistent),
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _parse_time(text: str) -> float:
    """把 00:03:53 / 3:53 / 233.5 解析为秒。"""
    parts = [float(p) for p in text.strip().split(":")]
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def format_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec - h * 3600 - m * 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"
