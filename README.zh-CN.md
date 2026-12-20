[English](README.md) | [简体中文](README.zh-CN.md)

# GuitarTabExtract 🎸

一个在本机运行的吉他谱小工具，打开浏览器就能用：

- **视频提取曲谱**：从 YouTube **SKY GUITAR** 频道（或任意滚动谱面的演奏视频）里自动找出谱面区域，把六线谱 + 五线谱逐行截取下来、去掉重复和高亮光标，排成可直接打印的 **A4 PDF**。
- **PDF 清晰化**：把截屏拼成的模糊乐谱 PDF 变清楚——去掉蓝色方块、彩色高亮和灰底，放大到 300 DPI 并转成干净的黑白谱，可只处理其中几页。
- **我的视频 / 我的曲谱**：下载过的视频和保存的曲谱都有列表，重启后仍在，可随时查看、打印、删除。

> ⚠️ 安装和启动脚本**目前只支持 macOS**（Apple Silicon / Intel）。其他系统可参考[手动配置](#手动配置其他系统未经测试)自行尝试。
>
> 本工具仅供个人学习、练习使用，请先阅读文末的[版权声明](#️-版权声明)。

---

## 目录

- [快速开始](#-快速开始)
- [网页界面使用指南](#-网页界面使用指南)
  - [界面一览](#界面一览)
  - [视频提取曲谱](#视频提取曲谱)
  - [PDF 清晰化](#pdf-清晰化)
  - [我的视频与我的曲谱](#我的视频与我的曲谱)
  - [设置](#设置)
  - [数据存放在哪里](#数据存放在哪里)
- [安装与启动详解](#-安装与启动详解)
- [命令行工具](#-命令行工具)
- [工作原理](#-工作原理)
- [常见问题](#-常见问题)
- [项目结构](#-项目结构)
- [版权声明](#️-版权声明)

---

## 🚀 快速开始

**1. 一键安装**：打开“终端”，粘贴执行：

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | bash
```

脚本会自动安装需要的环境（Homebrew、Python、ffmpeg），并把项目下载到 `~/GuitarTabExtract`。

**2. 启动**：在访达中打开 `~/GuitarTabExtract`，**双击 `start.command`**；或在终端执行：

```bash
cd ~/GuitarTabExtract
./start.sh        # 前台运行，Ctrl+C 停止
./start.sh -b     # 后台运行，关掉终端也不影响
./stop.sh         # 停止
```

浏览器会自动打开 http://127.0.0.1:8765 。

**3. 升级**：再执行一次第 1 步的安装命令即可，已有的视频、曲谱和设置不受影响。

---

## 🌐 网页界面使用指南

### 界面一览

| 位置 | 作用 |
| --- | --- |
| 顶部 **视频提取曲谱 / PDF 清晰化** | 在两个工具之间切换 |
| 右上角 **⚙ 齿轮** | 打开设置（分辨率、保存目录、端口、cookies） |
| 左侧三个标签 | **频道曲目**、**我的视频**、**我的曲谱**；每个标签的搜索框和滚动位置各自独立 |
| 右侧工作区 | 选中视频后，按 1 → 4 的步骤操作 |

### 视频提取曲谱

**选曲**
- 第一次使用时点左侧 **刷新频道列表**，读取 SKY GUITAR 频道的全部曲目。列表保存在本地，之后搜索都在本地进行；频道有新视频时再手动刷新。
- 在搜索框输入曲名筛选，如 `canon`、`chopin`。
- 其他频道的视频：在 **按链接添加其他视频** 里粘贴 YouTube 链接或视频 ID。

**① 下载视频**
- 点 **下载**，按设置里的分辨率下载（默认 720p），完成后可以直接在页面里播放。
- 视频按标题命名，保存在 `downloadedVideo/`。下载过的不会重复下载，重启后也记得。
- **删除视频文件** 只删视频本身，已经提取的谱面和 PDF 会保留。

**② 提取谱面**
- 直接点 **提取** 即可：程序自动识别谱面在画面里的位置（下方、上方、左上角都可以），以及谱面出现的时间段。
- 想只提取一段，可以设置开始、结束时间：
  1. 在音频波形上点击，定位到某个时间点（只定位，不自动播放，可用播放器试听确认）。
  2. 点 **设为当前位置** 填入开始或结束时间。
  3. **清空（自动识别）** 恢复自动识别。
- **高级参数（一般不用改）**：每秒抽帧数、去重阈值、手动裁切（ffmpeg crop 格式）。只在自动识别失败、或不是 SKY GUITAR 版式的视频时使用。

**③ 检查谱面**
- 提取出的每一行谱面都会列出来。点击某一行可以排除或恢复，也可以 **全选** / **全不选**。

**④ 生成可打印 PDF**
- 可调：标题、上 / 下 / 左右边距、行间距、每页行数、DPI、是否 **清除蓝/绿高亮转为黑白**、是否 **A4 横向**。
- 点 **生成 PDF** 后可以在页面内预览，或在新窗口打开后打印、下载。
- 点 **保存到我的曲谱**，PDF 会存进“我的曲谱”。同一个视频再次保存会覆盖旧版本。

### PDF 清晰化

适合处理从视频截屏拼成的 PDF：字迹发虚、有蓝色方块或高亮条、底色发灰。点顶部 **PDF 清晰化** 进入。

**① 选择 PDF 文件**
- 点 **选择文件…** 选择本机的 PDF。
- 处理过的文件会出现在 **最近处理过的文件** 里，下次可以接着处理。不再需要时点“删除”，会删掉工作副本，已保存到“我的曲谱”的结果不受影响。

**② 预览并选择页面**
- 页面会显示所有页的缩略图。点击缩略图选择或取消；按住 Shift 点击可以选一段连续的页。
- 也可以直接在 **页码范围** 里输入，如 `3-5,8`；两种方式会自动同步。
- 点 **提取选中页面**，只有这些页会进入下一步。提取结果也可以单独下载。

**③ 清晰化**
- **去除蓝色方块、彩色高亮和灰色底色**（默认勾选）：浅色色块变成白色，被高亮的音符、数字变成黑色。
- **输出分辨率**：200 / 300（推荐）/ 400 DPI。越高越清楚，文件也越大。
- **笔画粗细**：往右调笔画更粗，细线和小字不容易丢；往左调更细，残留的灰色杂点更少。
- 生成之前先挑一页点 **预览效果**：左边原图、右边处理后。点击图片可以放大到原始尺寸查看细节，两边同步滚动。
- 满意后点 **生成清晰化 PDF**，处理速度大约每页 2～3 秒。

**④ 保存**
- 填好标题，点 **保存到我的曲谱**；也可以新窗口打开（可打印）或直接下载。

### 我的视频与我的曲谱

- **我的视频**：所有下载过的视频，点开后从下载完成的位置继续操作。
- **我的曲谱**：所有保存过的 PDF，可以在页面里查看、打印、下载、删除。
  - **重命名**：点 **重命名** 按钮或双击标题，改的就是磁盘上 PDF 的真实文件名（`.pdf` 自动加上）。文件名不能包含 `\ / : * ? " < > |`，也不能和目录里已有的文件重名。改过名的曲谱以后重新保存时，会沿用这个文件名，只更新内容。
  - 从视频生成的曲谱有 **打开对应视频** 按钮。
  - 从 PDF 清晰化工具生成的曲谱有 **回到清晰化工具** 按钮。

### 设置

点右上角齿轮打开，设置保存在 `library/settings.json`。

| 设置 | 默认值 | 说明 |
| --- | --- | --- |
| 下载视频的分辨率 | 720p | 可选“尽可能高”、1080p、720p、480p。谱面识别用 720p 已经足够 |
| 视频保存目录 | 项目下 `downloadedVideo/` | 只影响之后下载的视频，已下载的仍可正常使用 |
| 曲谱保存目录 | 项目下 `savedScores/` | 只影响之后保存的曲谱，已保存的照常可用 |
| 下载时使用浏览器 cookies | 不使用 | YouTube 提示“确认你不是机器人”或要求登录时，选择你平时登录 YouTube 的浏览器（Chrome、Safari 等） |
| 网页端口号 | 8765 | 重启服务后生效；命令行 `--port` 优先 |

### 数据存放在哪里

以下目录都已加入 `.gitignore`，不会进入代码仓库。

| 位置 | 内容 |
| --- | --- |
| `downloadedVideo/` | 下载的视频（按标题命名） |
| `savedScores/` | “我的曲谱”里的 PDF |
| `library/channel.json` | 频道曲目列表 |
| `library/downloads.json`、`library/scores.json` | 下载列表、曲谱列表 |
| `library/settings.json` | 设置 |
| `library/videos/<视频ID>/` | 每个视频提取出的谱面行、生成的 PDF、波形图 |
| `library/enhance/<任务ID>/` | PDF 清晰化的工作文件：上传的原文件副本、提取的页、处理结果 |
| `library/server.log`、`library/server.pid` | 后台运行时的日志和进程号 |

---

## 🧰 安装与启动详解

### 一键安装做了什么

`install.sh` 会依次：

1. 检查 / 安装 Xcode 命令行工具（提供 `git`）和 [Homebrew](https://brew.sh)。首次安装 Homebrew 需要输入本机登录密码。
2. 用 Homebrew 安装 **Python 3.10+** 和 **ffmpeg**。macOS 自带的 Python 版本太旧，所以要另装。
3. 把项目下载到 `~/GuitarTabExtract`；目录已存在就更新到最新版。
4. 创建 `.venv` 虚拟环境，并安装 `requirements.txt` 中的依赖。

重复执行是安全的，已安装的部分会跳过。

想安装到其他目录，用 `GTE_DIR` 指定：

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | GTE_DIR=~/Apps/GuitarTab bash
```

### 已经用 git clone 下载了项目

在项目目录执行 `./setup.sh`：检查 / 安装 ffmpeg、创建 `.venv`、安装或升级依赖。

### 启动与停止

| 命令 | 说明 |
| --- | --- |
| `./start.sh` | 前台运行：日志显示在终端，Ctrl+C 停止。在访达中双击 `start.command` 效果相同 |
| `./start.sh -b` | 后台运行：关掉终端也继续运行，日志写入 `library/server.log` |
| `./start.sh --no-open` | 启动后不自动打开浏览器（可与 `-b` 组合） |
| `./start.sh -b --port 9000` | 其他参数原样传给服务，见下表 |
| `./stop.sh` | 停止服务，前台、后台启动的都能停 |

服务已在运行时再次执行 `start.sh`，只会提示“已在运行”，不会重复启动。

服务支持的参数（也可以直接用 `.venv/bin/python -m webapp.server` 启动）：

| 参数 | 说明 |
| --- | --- |
| `--port 9000` | 端口号（优先于设置里的端口） |
| `--host 0.0.0.0` | 允许局域网其他设备访问（默认只允许本机） |
| `--cookies-from-browser chrome` | 下载时使用浏览器的登录状态（优先于设置） |
| `--video-dir /path` | 视频保存目录的缺省值（也可用环境变量 `GTE_VIDEO_DIR`） |
| `--open` | 启动后自动打开浏览器（`start.sh` 默认加上） |

环境变量 `GTE_LIBRARY=/path` 可以把 `library/` 数据目录放到别处。

### 系统依赖

- **Python 3.10+**
- **ffmpeg**：视频抽帧、音频波形必需。
- **tesseract**：可选，仅命令行 `--check-measures` 需要，安装命令 `brew install tesseract`。

### 手动配置（其他系统，未经测试）

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
# 安装 ffmpeg —— Ubuntu: sudo apt install -y ffmpeg；Windows: winget install Gyan.FFmpeg
python -m webapp.server --open
```

---

## 💻 命令行工具

网页界面的功能都可以在命令行单独使用，适合批量处理或调参数。下面的命令都在项目目录执行。

### 从视频提取谱面：`tab_snap.py`

```bash
# 本地视频：自动识别谱面区域和出现时间（推荐）
.venv/bin/python tab_snap.py mp4/test_canon.mp4 -o pdf/canon_tabs.pdf

# 在线链接（--keep-video 保留下载的视频）
.venv/bin/python tab_snap.py "https://www.youtube.com/watch?v=VIDEO_ID" --keep-video -o pdf/canon_tabs.pdf

# 手动指定时间段与裁切区域（非 SKY GUITAR 版式的视频）
.venv/bin/python tab_snap.py mp4/test_canon.mp4 --start 00:03:53 --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" --crop-top-pad 0.02 -o pdf/canon_tabs.pdf
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--start` / `--end` | 自动 | 抽帧起止时间；不指定时取谱面首次 / 最后出现的时间 |
| `--fps` | `2.0` | 每秒抽帧数 |
| `--crop` | 自动识别 | 手动指定 ffmpeg 裁切参数，如 `iw:ih*0.4:0:ih*0.6` |
| `--no-auto-crop` | 关闭 | 关闭自动识别（未给 `--crop` 时使用整个画面） |
| `--crop-top-pad` | `0.02` | 仅对手动 `--crop` 生效：上边界向上放宽的比例 |
| `--threshold` | `6` | pHash 去重阈值 |
| `--min-stable` | `2` | 同一画面至少连续出现几帧才保留（排除转场帧） |
| `--dpi` | `150` | 输出 PDF 分辨率 |
| `--cookies-from-browser` | 无 | 下载时使用浏览器的登录状态，如 `chrome` |
| `--keep-video` | 关闭 | 下载后保留源视频 |

### 去重、清洗与 A4 排版：`dedup_tabs.py`

输入可以是 `tab_snap.py` 生成的 PDF，也可以是图片目录。

```bash
.venv/bin/python dedup_tabs.py pdf/canon_tabs.pdf --title "CANON IN D" \
  --clean-highlight --a4 --a4-margin-top-mm 18 --a4-margin-bottom-mm 10 --a4-gap-mm 6 \
  -o pdf/canon_A4_print.pdf
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--binarize` | `180` | 算哈希前的二值化阈值（避免播放光标干扰去重） |
| `--threshold` | `5` | 判定为重复的 pHash 汉明距离上限 |
| `--drop-first` | `0` | 去重后移除开头的 N 行 |
| `--clean-highlight` | 关闭 | 清除蓝 / 绿高亮竖条并转为黑白谱 |
| `--a4` / `--a4-landscape` | 关闭 | 按 A4 纵向 / 横向拼版 |
| `--a4-margin-mm` | `12` | 页边距（毫米）；上下可用 `--a4-margin-top-mm`、`--a4-margin-bottom-mm` 单独设置 |
| `--a4-gap-mm` | `6` | 谱行间距（毫米） |
| `--per-page` | `0` | 每页行数（`0` 为按高度自动排满） |
| `--title` / `--title-font` | 无 / 自动 | 首页标题及字体文件（中文标题可用 `/System/Library/Fonts/PingFang.ttc`） |
| `--check-measures` | 关闭 | 小节号 OCR 校验，检查是否漏行（需 tesseract） |
| `--dpi` | `200` | 输出分辨率 |
| `--dry-run` | 关闭 | 只预览，不输出 |

### PDF 清晰化：`pdf_enhance.py`

```bash
.venv/bin/python pdf_enhance.py "pdf/Sky Guitar.pdf" --pages 3-5,8 -o pdf/clear.pdf
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--pages` | 全部 | 页码范围，如 `1-3,5`、`8-`（第 8 页到最后） |
| `--dpi` | `300` | 输出分辨率 |
| `--keep-color` | 关闭 | 不去除彩色色块（默认去除） |
| `--strength` | `0` | -30～30，正数笔画更粗，负数更细 |

### 手动下载视频：yt-dlp

网页界面已经内置下载功能。如果想先把视频存到本地，再用命令行反复调参数：

```bash
.venv/bin/yt-dlp -f "bv*[height<=720]+ba/b" --merge-output-format mp4 \
  -o "mp4/%(title)s.%(ext)s" "https://www.youtube.com/watch?v=VIDEO_ID"
```

---

## 🔬 工作原理

- **谱面识别**（`panel_detect.py`）：在采样帧里寻找等间距的水平谱线组（五线谱 / 六线谱），再向四周扩展到整块浅色谱面。多帧结果取中位数，得到稳定的裁切区域和谱面出现的时间段。裁切边界就是谱面的边，不会切掉顶部的速度、把位记号；开头覆盖在谱面上的红框指法图会被识别并剔除。
- **去重**（`tab_snap.py`）：每帧先二值化再计算感知哈希（pHash），消除半透明播放光标的影响。与前一帧比较来分段，只保留稳定出现的画面，每一行谱面保留一张。
- **清洗与排版**（`dedup_tabs.py`）：把蓝 / 绿高亮竖条还原为白底、高亮音符还原为黑色，再按 A4 尺寸拼版、加标题。
- **PDF 清晰化**（`pdf_enhance.py`）：
  1. 取每页的原始图片。
  2. 用 RGB 三通道的最小值作为灰度，浅色色块因此变白，彩色音符变黑。
  3. 估计背景亮度并除掉，消除灰底和阴影。
  4. Lanczos 放大到目标分辨率，锐化后用 Otsu 自动阈值二值化，边缘保留很窄的过渡，避免锯齿。

---

## 🛠 常见问题

**YouTube 下载报 403，或提示“Sign in to confirm you’re not a bot”**
1. 先升级 yt-dlp：`.venv/bin/python -m pip install -U yt-dlp`。
2. 仍然不行，在设置里把“下载时使用浏览器 cookies”选成你登录过 YouTube 的浏览器。第一次读取 Chrome cookies 时，macOS 会弹窗要求输入钥匙串密码。

**提示“没有在视频中找到浅色乐谱面板”**
这个视频不是常见的浅色谱面版式。在 **高级参数** 里手动填写裁切区域，如 `iw:ih*0.45:0:ih*0.55`，表示取画面下方 45%。

**提取出的谱面有重复或漏行**
- 有重复：把去重阈值调大一点（如 8）。
- 漏行：把去重阈值调小一点（如 4），或把每秒抽帧数调到 3～4。
- 多余的行可以直接在“检查谱面”里排除。

**清晰化后细线断了 / 小字看不清**
把“笔画粗细”往右调（如 +10），或改用 400 DPI。

**清晰化后还有灰色杂点**
把“笔画粗细”往左调（如 -10）。

**端口被占用，启动失败**
在设置里换一个端口，或执行 `./start.sh --port 9000`。

**提示未找到 ffmpeg**
执行 `brew install ffmpeg`。

**中文标题显示成方块**
命令行加 `--title-font /System/Library/Fonts/PingFang.ttc`。

---

## 📁 项目结构

```text
GuitarTabExtract/
├── webapp/              # 网页界面：FastAPI 后端（server.py）+ 静态前端（static/）
├── tab_snap.py          # 视频下载 / 读取、抽帧、去重、导出 PDF
├── panel_detect.py      # 谱面自动识别（位置、出现时间、红框指法图）
├── dedup_tabs.py        # 二次去重、高亮清洗、OCR 校验、标题与 A4 排版
├── pdf_enhance.py       # 截屏乐谱 PDF 清晰化
├── install.sh           # 一键安装（仅 macOS）
├── setup.sh             # 在已下载的项目里配置 .venv 与依赖（仅 macOS）
├── start.sh / stop.sh   # 一键启动（前台 / -b 后台）与停止（仅 macOS）
├── start.command        # 访达中双击启动
├── requirements.txt     # Python 依赖
├── downloadedVideo/     # 下载的视频（不入库）
├── savedScores/         # 我的曲谱（不入库）
├── library/             # 网页界面数据（不入库）
├── mp4/ · pdf/          # 命令行用的输入 / 输出目录（不入库）
└── README.md · README.zh-CN.md
```

---

## ⚠️ 版权声明

本工具仅为探索“从视频自动提取谱面”的技术而制作，只供个人学习、练习使用。视频及谱面的版权归 [SKY GUITAR](https://www.youtube.com/@SkyGuitar) 及原作者所有。严禁将提取的内容用于任何商业用途，严禁公开分发、转载、出售，或以其他方式侵害 SKY GUITAR 的知识产权。如果喜欢这些作品，请订阅 SKY GUITAR 频道，并通过其官方渠道获取正版谱面，支持创作者。

## 📄 License

GNU GPL v3（见 [LICENSE](LICENSE)）
