[English](README.md) | [简体中文](README.zh-CN.md)

# GuitarTabExtract 🎸

从滚动演奏/教学视频（支持本地 MP4 或在线链接）或现有 PDF 中提取吉他谱（六线谱 + 五线谱），完成黑帧过滤、二值化抹除高亮光标去重、蓝/绿竖条清洗（还原印刷级黑白谱）、可选小节号 OCR 校验、添加标题横幅，并按标准 **A4 打印规格** 自动排版导出 PDF。

## ✨ 核心功能

- **网页界面（`webapp/`）**
  - 自动列出 YouTube 上 **SKY GUITAR** 频道的全部曲目，可按曲名搜索；也可按链接添加其他视频。
  - 按步骤操作：下载视频 → 提取谱面 → 勾选/排除谱面行 → 生成 A4 打印 PDF（预览、打印、下载）。
- **视频抽帧与初筛（`tab_snap.py`）**
  - 支持本地视频文件（如 `mp4/test_canon.f399.mp4`）与在线链接（通过 `yt-dlp` 下载）。
  - **自动识别乐谱区域**（`panel_detect.py`）：不给 `--crop` 时，先识别五线谱/六线谱的谱线组，再扩展到整块浅色谱面，因此谱面在下方、上方或左上角都能自动找到，并识别其出现的时间段；裁切边界就是谱面的边，不会切掉顶部的速度、把位等记号；开头覆盖在谱面上的红框指法图会自动涂白。
  - 二值化后去重、排除转场过渡帧，同一行谱面只保留一张。
  - 也可手动指定时间段（`--start` / `--end`）、帧率（`--fps`）与裁切区域（`--crop`，配合 `--crop-top-pad` 向上放宽）。
- **去重、清洗与 A4 排版（`dedup_tabs.py`）**
  - **直接输入 PDF 或图片目录**：通过纯 Python 的 `pypdf` 提取内嵌位图页，零编译依赖。
  - **抗光标 pHash 去重**：算感知哈希前先二值化（`--binarize`），避免半透明播放光标干扰去重。
  - **剔除首行**：`--drop-first N` 可在去重后移除开头 N 行（默认 0；自动识别模式已处理指法图遮挡，一般不需要）。
  - **印刷级黑白清洗**：`--clean-highlight` 可清除半透明蓝/绿播放竖条，并将高亮音符/数字还原为深灰/纯黑。
  - **漏页与小节校验**：可选 `--check-measures`（需安装 `tesseract`）识别左上角小节号，并内置帧间隔与 pHash 跳变告警。
  - **A4 排版与标题**：`--a4` 按标准 A4 纸拼版，支持独立调整上下页边距（`--a4-margin-top-mm`、`--a4-margin-bottom-mm`）、行间距（`--a4-gap-mm`）、每页强制行数（`--per-page`）及首页居中标题（`--title`、`--title-font`）。

## 📁 建议目录结构

```text
GuitarTabExtract/
├── tab_snap.py          # 第一步：视频读取/下载、自动识别谱面、抽帧、去重导出 PDF
├── pdf_enhance.py       # 截屏乐谱 PDF 清晰化（去色块、放大、锐化、二值化）
├── panel_detect.py      # 乐谱面板自动识别（位置、出现时间、红框指法图）
├── dedup_tabs.py        # 第二步：PDF/目录二次去重、OCR 校验、清高亮、标题与 A4 排版
├── webapp/              # 网页界面（FastAPI 后端 + 静态前端）
├── downloadedVideo/     # 网页界面下载的视频（按标题命名）和下载列表 downloads.json（已加入 .gitignore）
├── savedScores/        # “我的曲谱”中保存的 PDF（已加入 .gitignore）
├── library/             # 网页界面的数据目录：频道列表、谱面与 PDF（已加入 .gitignore）
├── requirements.txt     # Python 依赖清单
├── install.sh           # 一键安装脚本（仅 macOS）：装 Homebrew/Python/ffmpeg、下载项目、配置环境
├── setup.sh             # 在已下载的项目里配置 .venv 与依赖（仅 macOS）
├── start.sh             # 一键启动（仅 macOS）：默认前台运行，-b 后台运行
├── stop.sh              # 一键停止（仅 macOS）：前台、后台启动的服务都能停止
├── start.command        # 访达中双击启动（调用 start.sh，前台运行）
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

## 🚀 安装（目前只支持 macOS）

> ⚠️ 一键安装脚本 `install.sh`、环境配置脚本 `setup.sh`、启动/停止脚本 `start.sh`、`stop.sh`、`start.command` **目前只支持 macOS**（Apple Silicon / Intel）。Linux、Windows 尚未测试，可参考下方“手动配置”自行尝试。

### 一键安装（推荐）
打开“终端”，粘贴执行：

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | bash
```

脚本会自动完成：
1. 检查/安装 Xcode 命令行工具（提供 `git`）和 [Homebrew](https://brew.sh)（首次安装需要输入本机登录密码）；
2. 用 Homebrew 安装 **Python 3.10+** 和 **ffmpeg**；
3. 把项目下载到 `~/GuitarTabExtract`（已存在则更新到最新版）；
4. 创建 `.venv` 并安装 `requirements.txt` 中的依赖。

安装完成后，在访达中打开 `~/GuitarTabExtract`，**双击 `start.command`** 即可启动并自动打开浏览器；或在终端用 `start.sh` / `stop.sh` 启动和停止（见“网页界面”一节）。以后想升级，再执行一次上面的安装命令即可，已有的视频、曲谱和设置不会受影响。

可选：`GTE_DIR=~/Apps/GuitarTab` 指定安装目录，例如 `curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | GTE_DIR=~/Apps/GuitarTab bash`。

### 已下载项目时（macOS）
在项目目录里执行 `./setup.sh`：检查/安装 `ffmpeg`、创建 `.venv`、安装依赖并建好 `mp4/`、`pdf/` 目录。

### 系统依赖
- **Python 3.10+**（macOS 自带的 Python 版本太旧，一键安装会用 Homebrew 装新版）
- **ffmpeg**（视频抽帧、音频波形必需）
- **tesseract**（可选，仅启用 `--check-measures` 时需要：`brew install tesseract`）

### 手动配置（其他系统，未经测试）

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

## 🌐 网页界面（推荐）

```bash
./start.sh                  # 前台运行：日志显示在终端，Ctrl+C 停止（访达中双击 start.command 效果相同）
./start.sh -b               # 后台运行：关掉终端也继续运行，日志写入 library/server.log
./start.sh -b --port 9000   # 其他参数原样传给服务；--no-open 不自动打开浏览器
./stop.sh                   # 一键停止（前台、后台启动的都能停）
```

启动后会自动打开浏览器（默认 http://127.0.0.1:8765）。服务已在运行时再次执行 `start.sh` 不会重复启动；进程号记录在 `library/server.pid`。

1. 点左上角 **刷新频道列表**，读取 SKY GUITAR 频道的全部曲目（之后会缓存在 `library/channel.json`），在搜索框输入曲名筛选。
2. 选中曲目后依次点击：**下载** → **提取** → 在“检查谱面”里点击排除不需要的行 → **生成 PDF**。下载完成后可直接播放视频；提取前在音频波形上点击定位到某个时间点（不会自动播放，可用播放器试听），用“设为当前位置”确定开始/结束时间（留空则自动识别）。
3. 生成后可在页面内预览，或“新窗口打开”后直接打印、下载；点 **保存到我的曲谱** 把 PDF 存到项目下的 `savedScores/`。
4. 顶部切换到 **PDF 清晰化**：选择本地的模糊乐谱 PDF → 预览并选择页面 → 提取 → 预览清晰化效果（去蓝色方块/高亮与灰底、放大到 300 DPI、锐化、二值化）→ 生成 PDF → 保存到“我的曲谱”。命令行版：`.venv/bin/python pdf_enhance.py "pdf/xxx.pdf" --pages 3-5 -o pdf/clear.pdf`。
5. 左侧三个标签页：**频道曲目**（频道全部视频）、**我的视频**（已下载的视频）、**我的曲谱**（已保存的 PDF，可查看、打印、下载、删除）。

右上角齿轮图标打开**设置**：下载分辨率（尽可能高 / 1080p / 720p（默认）/ 480p）、视频保存目录、曲谱保存目录（改目录只影响之后新保存的文件，已有文件照常可用）、网页端口号（重启服务后生效；命令行 `--port` 优先）和下载时使用的浏览器 cookies（默认不使用，仅在 YouTube 要求登录验证时启用），保存在 `library/settings.json`。

下载的视频默认按标题命名，保存在项目下的 `downloadedVideo/`（可在设置中修改），并记录在 `library/downloads.json`；重启后读取这个列表，已下载的视频不会重复下载（文件被手动删掉时会自动从列表移除）。

可选参数：`--port 9000` 改端口；`--cookies-from-browser chrome` 在 YouTube 要求登录/验证（如 “Sign in to confirm you’re not a bot”）时使用浏览器的登录状态；`--video-dir /path`（或环境变量 `GTE_VIDEO_DIR`）修改视频保存目录；环境变量 `GTE_LIBRARY=/path` 可把数据目录放到别处。

## 📖 命令行用法

### 第一步：从视频提取谱面 PDF（`tab_snap.py`）

```bash
# 本地视频：自动识别谱面区域和出现时间（推荐）
.venv/bin/python tab_snap.py mp4/test_canon.f399.mp4 -o pdf/sky_canon_tabs.pdf

# 在线链接（可加 --keep-video 保留下载的视频）
.venv/bin/python tab_snap.py "https://www.youtube.com/watch?v=VIDEO_ID" --keep-video -o pdf/sky_canon_tabs.pdf

# 手动指定时间段与裁切区域（非 SKY GUITAR 版式的视频）
.venv/bin/python tab_snap.py mp4/test_canon.f399.mp4 \
  --start 00:03:53 \
  --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" \
  --crop-top-pad 0.02 \
  -o pdf/sky_canon_tabs.pdf
```

### 第二步：去重、清洗高亮条、加标题并按 A4 排版（`dedup_tabs.py`）

```bash
.venv/bin/python dedup_tabs.py pdf/sky_canon_tabs.pdf \
  --title "CANON IN D" \
  --binarize 180 \
  --threshold 5 \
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
| `--start` / `--end` | 自动 | 抽帧起止时间；不指定时取谱面首次/最后出现的时间 |
| `--fps` | `2.0` | 每秒抽帧数 |
| `--crop` | 自动识别 | 手动指定 `ffmpeg` 裁切参数，如 `iw:ih*0.4:0:ih*0.6` |
| `--no-auto-crop` | 关闭 | 关闭自动识别（未给 `--crop` 时使用整个画面） |
| `--crop-top-pad` | `0.02` | 仅对手动 `--crop` 生效：上边界向上放宽的画面高度比例 |
| `--threshold` | `6` | pHash 去重阈值 |
| `--min-stable` | `2` | 同一画面至少连续出现几帧才保留（排除转场帧） |
| `--dpi` | `150.0` | 输出 PDF 分辨率 |
| `--keep-video` | 关闭 | 下载后保留源视频 |

### `dedup_tabs.py`
| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--binarize` | `180` | 算哈希前的二值化阈值 |
| `--threshold` | `5` | 判定为重复的 pHash 汉明距离上限 |
| `--drop-first` | `0` | 去重后优先移除的前 `N` 行乐谱 |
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
- **自动识别失败**（提示“没有在视频中找到浅色乐谱面板”）：该视频不是“下方浅色谱面”的版式，改用 `--crop` 手动指定，网页界面里在“高级参数”填写。
- **YouTube 下载报 403 或要求验证**：先 `pip install -U yt-dlp`；仍不行时加 `--cookies-from-browser chrome`（命令行和网页界面都支持）。
- **中文标题乱码或缺失**：通过 `--title-font` 指定支持中文的字体（如 macOS 的 `/System/Library/Fonts/PingFang.ttc`）。

## ⚠️ 版权声明

本工具仅为探索“从视频自动提取谱面”的技术而制作，只供个人学习、练习使用。视频及谱面的版权归 [SKY GUITAR](https://www.youtube.com/@SkyGuitar) 及原作者所有。严禁将提取的内容用于任何商业用途，严禁公开分发、转载、出售，或以其他方式侵害 SKY GUITAR 的知识产权。如果喜欢这些作品，请订阅 SKY GUITAR 频道，并通过其官方渠道获取正版谱面，支持创作者。

## 📄 License

GNU GPL v3（见 [LICENSE](LICENSE)）