[English](README.md) | [简体中文](README.zh-CN.md)

# GuitarTabExtract 🎸

从滚动演奏/教学视频（支持本地 MP4 或在线链接）或现有 PDF 中提取吉他谱（六线谱 + 五线谱），完成黑帧过滤、二值化抹除高亮光标去重、蓝/绿竖条清洗（还原印刷级黑白谱）、可选小节号 OCR 校验、添加标题横幅，并按标准 **A4 打印规格** 自动排版导出 PDF。

## ✨ 核心功能

- **视频抽帧与初筛（`tab_snap.py`）**
  - 支持本地视频文件（如 `mp4/test_canon.f399.mp4`）与在线链接（通过 `yt-dlp` 下载）。
  - 支持按时间段（`--start` / `--end`）、帧率（`--fps`）与裁切区域（`--crop`）抽帧。
  - 内置 `--crop-top-pad`（默认 `0.02`，约半个字母高度），自动向上放宽上边界并对 `ffmpeg` 表达式逗号做 `\,` 转义，避免把位标记、圆圈数字等符号被裁掉。
- **去重、清洗与 A4 排版（`dedup_tabs.py`）**
  - **直接输入 PDF 或图片目录**：通过纯 Python 的 `pypdf` 提取内嵌位图页，零编译依赖。
  - **抗光标 pHash 去重**：算感知哈希前先二值化（`--binarize`），避免半透明播放光标干扰去重。
  - **剔除遮挡首行**：支持 `--drop-first 1` 在去重后优先移除开头可能被手遮挡的第一行乐谱。
  - **印刷级黑白清洗**：`--clean-highlight` 可清除半透明蓝/绿播放竖条，并将高亮音符/数字还原为深灰/纯黑。
  - **漏页与小节校验**：可选 `--check-measures`（需安装 `tesseract`）识别左上角小节号，并内置帧间隔与 pHash 跳变告警。
  - **A4 排版与标题**：`--a4` 按标准 A4 纸拼版，支持独立调整上下页边距（`--a4-margin-top-mm`、`--a4-margin-bottom-mm`）、行间距（`--a4-gap-mm`）、每页强制行数（`--per-page`）及首页居中标题（`--title`、`--title-font`）。

## 📁 建议目录结构

```text
GuitarTabExtract/
├── tab_snap.py          # 第一步：视频读取/下载、抽帧、上边界放宽、初步去重导出 PDF
├── dedup_tabs.py        # 第二步：PDF/目录二次去重、OCR 校验、清高亮、标题与 A4 排版
├── requirements.txt     # Python 依赖清单
├── setup.sh             # 一键自动配置本地环境脚本（macOS / Linux）
├── README.md            # 英文说明文档（GitHub 默认入口）
├── README.zh-CN.md      # 简体中文说明文档
├── mp4/                 # 本地源视频目录（建议加入 .gitignore）
└── pdf/                 # 输出 PDF 目录（建议加入 .gitignore）
```

## 📥 下载 YouTube 视频

推荐使用 **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** 下载 YouTube 视频（YouTube 播放器规则变动频繁，建议定期升级）：

```bash
# 安装 / 升级
pip install -U yt-dlp
# 或 macOS (Homebrew)
brew install yt-dlp

# 下载并合并为 MP4 存入 mp4/
yt-dlp -f "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b" \
  --merge-output-format mp4 \
  -o "mp4/%(title)s.%(ext)s" \
  "https://www.youtube.com/watch?v=VIDEO_ID"
```

需要反复调试 `--crop`、`--start`、`--fps`，或遇到网络/鉴权限制时，先用 `yt-dlp` 落盘到 `mp4/` 再传本地路径给 `tab_snap.py` 最稳妥。

## 🚀 自动与手动配置本地环境

### 系统依赖
- **Python 3.10+**
- **ffmpeg**（视频抽帧必需）
- **tesseract**（可选，仅启用 `--check-measures` 时需要）

### 一键自动配置（macOS / Linux）
运行仓库自带的 `setup.sh`，会自动检测/安装 `ffmpeg`、创建 `.venv`、安装 `requirements.txt` 并建好 `mp4/` 与 `pdf/` 目录：

```bash
chmod +x setup.sh
./setup.sh
```

### 手动配置（含 Windows）

```bash
# 1. 创建并激活虚拟环境
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1

# 2. 升级 pip 并安装依赖
python -m pip install --upgrade pip
pip install -r requirements.txt

# 3. 创建工作目录
mkdir -p mp4 pdf

# 4. 安装 ffmpeg
# macOS:   brew install ffmpeg
# Ubuntu:  sudo apt update && sudo apt install -y ffmpeg
# Windows: winget install Gyan.FFmpeg
```

## 📖 使用方法

### 第一步：从视频提取谱面 PDF（`tab_snap.py`）

```bash
# 本地视频
.venv/bin/python tab_snap.py mp4/test_canon.f399.mp4 \
  --start 00:03:53 \
  --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" \
  --crop-top-pad 0.02 \
  --dpi 200 \
  -o pdf/sky_canon_tabs-2.pdf

# 在线链接（可加 --keep-video 保留下载的视频）
.venv/bin/python tab_snap.py "https://www.youtube.com/watch?v=VIDEO_ID" \
  --start 00:03:53 \
  --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" \
  --keep-video \
  -o pdf/sky_canon_tabs-2.pdf
```

### 第二步：去重、清洗高亮条、加标题并按 A4 排版（`dedup_tabs.py`）

```bash
.venv/bin/python dedup_tabs.py pdf/sky_canon_tabs-2.pdf \
  --title "CANON IN D" \
  --binarize 180 \
  --threshold 5 \
  --drop-first 1 \
  --clean-highlight \
  --a4 \
  --a4-margin-mm 12 \
  --a4-margin-top-mm 18 \
  --a4-margin-bottom-mm 10 \
  --a4-gap-mm 6 \
  --dpi 200 \
  -o pdf/sky_canon_tabs_A4_print.pdf
```

## ⚙️ 常用参数速查

### `tab_snap.py`
| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--start` / `--end` | `00:00:00` / 无 | 抽帧起止时间 |
| `--fps` | `1.0` | 每秒抽帧数 |
| `--crop` | 无 | `ffmpeg` 裁切参数，如 `iw:ih*0.4:0:ih*0.6` |
| `--crop-top-pad` | `0.02` | 上边界向上放宽的画面高度比例 |
| `--threshold` | `6` | 初步 pHash 去重阈值 |
| `--dpi` | `150.0` | 输出 PDF 分辨率 |
| `--keep-video` | 关闭 | 下载后保留源视频 |

### `dedup_tabs.py`
| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--binarize` | `180` | 算哈希前的二值化阈值 |
| `--threshold` | `5` | 判定为重复的 pHash 汉明距离上限 |
| `--drop-first` | `1` | 去重后优先移除的前 `N` 行乐谱（`0` 为不移除） |
| `--clean-highlight` | 关闭 | 清除蓝/绿高亮竖条并转为黑白谱 |
| `--a4` | 关闭 | 按标准 A4 尺寸自动拼版 |
| `--a4-landscape` | 关闭 | 使用 A4 横向排版（配合 `--a4`） |
| `--a4-margin-mm` | `12.0` | 默认页边距（毫米；未单独指定上下时四边均用此值） |
| `--a4-margin-top-mm` | 同默认 | 独立设置 A4 上页边距（毫米） |
| `--a4-margin-bottom-mm` | 同默认 | 独立设置 A4 下页边距（毫米） |
| `--a4-gap-mm` | `6.0` | 页内相邻谱行间距（毫米） |
| `--per-page` | `0` | 强制每页排几行（`0` 表示按高度自动排满） |
| `--title` | 无 | 首页顶部居中绘制的标题，如 `"CANON IN D"` |
| `--title-font` | 自动 | 自定义 `.ttf`/`.ttc` 字体文件路径 |
| `--check-measures` | 关闭 | 启用左上角小节号 OCR 校验（需 `tesseract`） |
| `--dry-run` | 关闭 | 仅预览操作，不移动、删除或导出 |

## 🛠 常见问题

- **缺少 `pypdf`**：执行 `.venv/bin/python -m pip install "pypdf>=4.0.0"`。
- **纯矢量 PDF**：`pypdf` 提取内嵌位图；若是纯矢量谱面，建议从抽帧目录或渲染后的图片处理。
- **高亮仍有残影**：在 `dedup_tabs.py` 的 `clean_highlight_bar()` 中适当放宽判断阈值（如 `b > 165 and (b - r) > 8`）。
- **中文标题乱码或缺失**：通过 `--title-font` 指定支持中文的字体（如 macOS 的 `/System/Library/Fonts/PingFang.ttc`）。

## 📄 License

MIT License