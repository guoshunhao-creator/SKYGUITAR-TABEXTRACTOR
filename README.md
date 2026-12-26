[English](README.md) | [简体中文](README.zh-CN.md)

# GuitarTabExtract 🎸

A small guitar-score tool that runs on your own machine and is used from the browser:

- **Video → Score**: finds the score panel in videos from the YouTube **SKY GUITAR** channel (or any video with a scrolling score), captures every row of TAB + standard notation, removes duplicates and the highlight cursor, and lays the rows out as a print-ready **A4 PDF**.
- **PDF Enhance**: makes blurry score PDFs stitched together from screenshots readable. It removes blue boxes, colour highlights and grey backgrounds, upscales to 300 DPI and produces clean black-and-white pages. You can process just a few pages.
- **My Videos / My Scores**: everything you downloaded or saved is listed, survives restarts, and can be viewed, printed or deleted at any time.
- **Video + Score**: link a score to a video, then watch the performance while reading the score. You can slow the video down to practise along.
- **Video Download**: paste a YouTube or Bilibili link to download the video to your machine. Its folder is set separately from the SKY GUITAR video folder.
- **Video Subtitles (视频配音)**: automatically creates **Chinese, English or bilingual Chinese–English subtitles** (.srt) for English videos. Speech recognition and translation use Groq’s free tier, and the original video is never modified.

> ⚠️ The install and start scripts **currently support macOS only** (Apple Silicon / Intel). On other systems, see [Manual setup](#manual-setup-other-systems-untested).
>
> For personal study and practice only. Please read the [Copyright Notice](#️-copyright-notice) at the end.

---

## Contents

- [Quick Start](#-quick-start)
- [Web UI Guide](#-web-ui-guide)
  - [Layout](#layout)
  - [Video → Score](#video--score)
  - [PDF Enhance](#pdf-enhance)
  - [My Videos and My Scores](#my-videos-and-my-scores)
  - [Video + Score: watch while you read](#video--score-watch-while-you-read)
  - [Video Download: YouTube / Bilibili](#video-download-youtube--bilibili)
  - [Video Subtitles: Chinese / English subtitles](#video-subtitles-chinese--english-subtitles)
  - [Settings](#settings)
  - [Where data is stored](#where-data-is-stored)
- [Installation & Startup Details](#-installation--startup-details)
- [Command-line Tools](#-command-line-tools)
- [How It Works](#-how-it-works)
- [FAQ](#-faq)
- [Project Structure](#-project-structure)
- [Copyright Notice](#️-copyright-notice)

---

## 🚀 Quick Start

**1. One-click install**: open Terminal and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | bash
```

The script installs everything needed (Homebrew, Python, ffmpeg, deno) and puts the project in `~/GuitarTabExtract`.

**2. Start**: open `~/GuitarTabExtract` in Finder and **double-click `start.command`**, or run in Terminal:

```bash
cd ~/GuitarTabExtract
./start.sh        # foreground, Ctrl+C to stop
./start.sh -b     # background, keeps running after you close the terminal
./stop.sh         # stop
```

Then open http://127.0.0.1:8765 in your browser.

**3. Upgrade**: stop the server with `./stop.sh`, then run the install command from step 1 again to update to the latest release. Your videos, scores, subtitles and settings are kept. The current version is shown next to the title in the top-left of the web page and on the first line of the startup log. What changed in each version: [Releases](https://github.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/releases).

**4. (Optional) Video Subtitles**: to create subtitles, sign up for free at [console.groq.com/keys](https://console.groq.com/keys), create an API key and enter it as **Groq API Key** under **⚙ Settings** in the web page. Skip this if you only use the other features.

---

## 🌐 Web UI Guide

> The UI is currently in Chinese. Button names below are given as “English (中文)”.

### Layout

| Area | Purpose |
| --- | --- |
| Top: **Video → Score (视频提取曲谱) / PDF Enhance (PDF 清晰化)** | Switch between the two tools |
| Top right: **⚙ gear** | Settings (resolution, folders, Groq API key, port, cookies) |
| Top: **Video Subtitles (视频配音)**, leftmost | Opens the subtitle page: Chinese / English / bilingual subtitles for English videos |
| Top: **Video Download (视频下载)**, left of Video → Score | Opens the download page for YouTube / Bilibili links; click **Video → Score** or **PDF Enhance** at the top to go back |
| Left: four tabs | **Channel (频道曲目)**, **My Videos (我的视频)**, **My Scores (我的曲谱)**, **Video + Score (视频+曲谱)**. Each tab keeps its own search text and scroll position. The last three have a **Sort (排序)** button: **by download / creation time (下载时间 / 生成时间)**, **by title (标题)** or **by popularity (查看热度)**, which is how many times you opened the item from the list, counted on this machine only. Pick the current option again to reverse the order. Each tab remembers its choice |
| The thin **‹ / ›** strip at the list’s right edge | Collapse / expand the left list to give videos and scores more room; the choice is remembered |
| Right: workspace | After choosing a video, follow steps 1 → 4 |

### Video → Score

**Pick a song**
- The first time, click **Refresh channel list (刷新频道列表)** to load every SKY GUITAR video. The list is stored locally and searches run locally after that; refresh by hand when the channel posts new videos.
- Type in the search box to filter, e.g. `canon`, `chopin`.
- For videos from other channels, paste a YouTube link or video ID under **Add a video by link (按链接添加其他视频)**.

**① Download (下载视频)**
- Click **Download (下载)**. The video is downloaded at the resolution in Settings (720p by default) and can be played in the page.
- Files are named after the video title and saved in `downloadedVideo/`. A video is never downloaded twice, even after a restart.
- **Delete video file (删除视频文件)** removes only the video. Extracted rows and PDFs are kept.

**② Extract (提取谱面)**
- Just click **Extract (提取)**. The panel position (bottom, top or top-left) and the time range where it appears are detected automatically.
- To extract only part of the video, set start and end times:
  1. Click on the audio waveform to seek. This only seeks; it does not start playback, so you can listen with the player first.
  2. Click **Use current position (设为当前位置)** to fill in the start or end time.
  3. **Clear (清空（自动识别）)** goes back to automatic detection.
- **Advanced (高级参数)**: frames per second, dedup threshold, manual crop in ffmpeg crop format. Use these only if detection fails or the video does not use the SKY GUITAR layout.

**③ Review (检查谱面)**
- After extraction the rows are first **de-duplicated automatically by the bar number at the top-left of each row**: rows with the same bar number are the same row (including rows the video scrolls back to on a repeat), and only the cleanest one of each group is kept (copies covered by red circles or download banners go first). The first row usually has no bar number, so the leading rows without one form a group. Blurry outro or transition frames are excluded as well. When the score has no bar numbers, only the blur check runs.
- Auto-excluded rows are not deleted; they are just unticked, with the reason shown (e.g. “duplicate of row 1 (same bar number)”). Click a row to exclude or restore it, or use **Restore auto dedup (恢复自动去重)** / **Select all (全选)** / **Select none (全不选)**.

**④ Generate PDF (生成可打印 PDF)**
- Options: title, top / bottom / side margins, row gap, rows per page, DPI, **clean blue/green highlights to black-and-white**, **A4 landscape**. Factory defaults: top 20, bottom 15, sides 12, row gap 6 mm.
- Click **Save as default (保存为默认)** to use the current options (except the title) every time the page opens; they are stored in `library/settings.json`. **Restore default (恢复默认)** goes back to the saved values, **Factory settings (恢复出厂设置)** clears them.
- Layout: each row is scaled proportionally to the page width minus the side margins, so all rows are the same width. With rows per page = 0 the rows fill each page by height; if a fixed number of rows doesn’t fit, the whole page is scaled down proportionally.
- Click **Generate PDF (生成 PDF)**, then preview it in the page, or open it in a new window to print or download.
- Click **Save to My Scores (保存到我的曲谱)** to keep the PDF. Saving the same video again replaces the old version.

### PDF Enhance

Use this for PDFs stitched together from video screenshots: blurry text, blue boxes or highlight bars, grey backgrounds. Click **PDF Enhance (PDF 清晰化)** at the top.

**① Choose a PDF (选择 PDF 文件)**
- Click **Choose file (选择文件…)** and pick a PDF on your computer.
- Processed files appear under **Recent files (最近处理过的文件)**, so you can come back to them later. Deleting an entry removes its working copy; anything saved to My Scores is kept.

**② Preview and select pages (预览并选择页面)**
- All pages are shown as thumbnails. Click a thumbnail to select or deselect it; Shift-click selects a range.
- Or type a range such as `3-5,8` in the **page range (页码范围)** box. The thumbnails and the box stay in sync.
- Click **Extract selected pages (提取选中页面)**. Only these pages go on to the next step, and you can download the extracted PDF on its own.

**③ Enhance (清晰化)**
- **Remove blue boxes, colour highlights and grey background (去除蓝色方块、彩色高亮和灰色底色)** (on by default): light colour boxes turn white; highlighted notes and numbers turn black.
- **Output resolution (输出分辨率)**: 200 / 300 (recommended) / 400 DPI. Higher is sharper but makes bigger files.
- **Stroke weight (笔画粗细)**: move right for bolder strokes, so thin lines and small digits are kept; move left for thinner strokes and less leftover grey noise.
- Before generating, pick a page and click **Preview (预览效果)**: original on the left, enhanced on the right. Click the images to zoom to full size; both sides scroll together.
- When you are happy, click **Generate enhanced PDF (生成清晰化 PDF)**. It takes about 2–3 seconds per page.

**④ Save (保存)**
- Enter a title and click **Save to My Scores (保存到我的曲谱)**, or open it in a new window (to print) or download it.

### My Videos and My Scores

- **My Videos**: every video you downloaded. Open one to continue where you left off.
- **My Scores**: every PDF you saved. View, print, download or delete them in the page.
  - **Rename (重命名)**: click the button or double-click the title. This renames the actual PDF file on disk (`.pdf` is added for you). Names can’t contain `\ / : * ? " < > |` or clash with another file in the folder. Once renamed, saving that score again keeps the new file name and only updates the content.
  - Scores made from a video have an **Open video (打开对应视频)** button.
  - Scores made with PDF Enhance have a **Back to PDF Enhance (回到清晰化工具)** button.

### Video + Score: watch while you read

**Linking**: a score and a video are linked one-to-one.
- Open a score in **My Scores** and click **🔗 Link video (连接视频…)** to choose one of your downloaded videos.
- Or open a video in **My Videos** and click **🔗 Link score (连接曲谱…)** to choose one of your saved scores.
- A score generated and saved from a video is **linked to that video automatically**.
- A link can be **changed (更换)** or **removed (解除连接)**. If the video (or score) you pick is already linked to something else, you are asked first; that old link is then removed.
- Removing a link never deletes the score or the video.

**Watching**:
- Open the **Video + Score (视频+曲谱)** tab on the left. It lists every linked pair; click one to open it, with the video on the left and the PDF on the right.
- Or click **▶ Watch with score (边看视频边看谱)** in the link bar of a score or video page.
- **Playback speed (播放速度)**: 0.5× / 0.75× / 1× / 1.25×, for slow practice.
- **Stacked / side by side (上下排列 / 左右排列)** switches the layout and remembers your choice; narrow windows stack automatically.
- If the video file has been deleted, a **Download (去下载)** button appears; once it is downloaded again you can watch.

### Video Download: YouTube / Bilibili

Click **Video Download (视频下载)** at the top, to the left of **Video → Score**. Videos downloaded here are kept apart from the SKY GUITAR tracks: they don’t appear in My Videos and go to their own folder.

- **① Analyse the link**: paste a link and press Enter or click **Analyse (解析链接)**. The title, length, thumbnail and **the resolutions actually available** are read first; nothing is downloaded yet. To analyse several, put one link per line (Shift+Enter for a new line).
  - Supported links: YouTube (`youtube.com`, `youtu.be`) and Bilibili (`bilibili.com`, `b23.tv`). Other sites are rejected.
  - A video link with a playlist parameter (`watch?v=…&list=…`) downloads just that video; a pure playlist / collection link asks you to use a single video’s link instead; for a multi-part Bilibili video, the part given by `?p=` in the link.
- **② Choose a resolution and download**: each result has a drop-down listing the resolutions this video really offers (e.g. 2160p, 1080p60, 720p …) with an estimated file size, plus **audio only (只要音频)** in the site’s original format (usually m4a). Pick one and click **Download (下载)**, or **Download all (全部下载)** when several are listed.
  - The resolution you used last time is preselected; if the video doesn’t have it, the highest one below it is chosen.
  - Videos are merged into mp4. Sizes are the site’s estimates and may differ slightly.
  - If analysing fails, the reason is shown and you can click **Retry (重新解析)**; **Remove (移除)** drops a result.
- **History (下载记录)**: shows title, site, uploader, length, resolution and file size, with a progress bar while downloading. Up to two downloads run at once without slowing down score extraction. For each entry you can:
  - **Play (播放)** it in the page;
  - **Save to computer (另存到电脑)**: download another copy through the browser to a place you choose;
  - **Source page (原网页)**: open the original link;
  - **Retry (重试)** after an error or an interrupted download;
  - **Delete (删除)** the entry, optionally together with the file on disk.
- **Folder**: `downloads/` in the project by default. Change it with **Folder for the Video Download page** in Settings; it is independent of the SKY GUITAR video folder. Files are named by title; on a name clash the video ID or a number is added.
- **Quality and sign-in**: without signing in, Bilibili usually gives at most 480p–720p. For 1080p and above or members-only videos, set **Use browser cookies for downloads** in Settings to a browser signed in to Bilibili. Do the same when YouTube returns 403 or asks you to sign in (see the [FAQ](#-faq)).

> Only download videos you have the right to keep, for personal study, and follow each site’s terms of service and copyright rules.

### Video Subtitles: Chinese / English subtitles

Click **Video Subtitles (视频配音)**, the leftmost button at the top. The program recognises the English speech in a video, translates it into Chinese with a large language model, and writes `.srt` subtitle files. **The original video is only read, never changed**; subtitles are separate files.

**Before you start**: enter a **Groq API Key** under **⚙ Settings** (create one for free at [console.groq.com/keys](https://console.groq.com/keys)), then click **Test translation (测试翻译)** to check it works. Recognition and translation both run within Groq’s free tier and need an internet connection.

- **① Choose a video**:
  - **Browse downloaded videos (浏览已下载视频)**: lists videos from the Video Download page and from SKY GUITAR, with a search box; videos that already have subtitles are marked “已有字幕”.
  - **Browse other videos on this Mac (浏览本机其他视频)**: opens a file browser with shortcuts (home, Desktop, Downloads, Movies, external drives), or type a folder path. Only audio / video files are shown (mp4, mkv, mov, webm, mp3, m4a, …).
  - Once loaded, the video plays right in the page. Formats the browser can’t play (mkv, avi, …) can’t be previewed, but subtitles still work.
- **② Create subtitles**: tick **Chinese (中文字幕)**, **English (英文字幕)** and/or **Bilingual (中英双语字幕)** (several at once; your choice is remembered) and click **Create subtitles (生成字幕)**. Choosing bilingual also creates separate Chinese and English subtitles, three files in all. Progress is shown, and you can **Stop (停止)** at any time.
  - Steps: extract the audio → recognise English (split into subtitle lines at sentences and pauses) → join lines that split a sentence back into whole sentences, and translate as many sentences per call as Groq’s per-minute quota allows (usually 60–100 per batch, about a dozen calls for a 1000-sentence video), with the previous two sentences as context → cut each Chinese sentence back into its original subtitle lines in proportion to the English lengths, preferring punctuation and particles and never splitting English phrases or 《》 titles (no LLM involved) → write the subtitle files.
  - Recognition and translation results are cached: creating another kind of subtitle, or clicking **Create subtitles** again after stopping or an error, carries on from where it was without recognising again. To start over, tick **Recognise and translate again (重新识别和翻译)**.
  - When done, buttons right below the player — **Subtitles: off / Chinese / English / bilingual (不显示 / 中文 / 英文 / 中英双语)** — switch the subtitles with one click, and your choice is remembered; each file can be saved with **Save to computer (另存到电脑)**.
  - **Copy next to the video (复制到视频所在文件夹)**: copies the subtitles into the video’s folder with the same name as the video (e.g. `Lesson.zh.srt`), so players such as IINA and VLC load them automatically. You are asked before an existing file is overwritten.
- **Subtitle history (字幕记录)**: lists the videos you processed and their subtitles, with **Load (载入)** and **Delete (删除)**. When deleting you choose whether to delete the subtitle files too; the video itself is never deleted.
- **Location**: `subtitles/<video file name>/` in the project by default, with files such as `<video>.zh.srt`, `.en.srt` and `.zh-en.srt` (bilingual: Chinese on top, English below). Change it with **Subtitle folder (“视频配音”字幕保存目录)** in Settings.
- **Recognition**: **Groq Whisper** (`whisper-large-v3`, cloud, fast and accurate) by default. In Settings you can switch to **local faster-whisper** instead: it works offline but must be installed first (`.venv/bin/pip install faster-whisper`), downloads a model on first use, and its speed depends on your computer. Translation always needs Groq.
- **Translation models**: `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`, in that order. Groq’s free tier is counted per model: when one is rate-limited the program **switches to the next one at once** and goes back to it once it recovers; it only waits when every model is rate-limited. Before sending, it checks the remaining quota Groq reported and switches models or waits instead of getting rejected; with qwen, whose single-response limit is small, batches shrink to about 20 sentences. The live log shows how many tokens each batch used, how many are left this minute and how many requests remain today. Recognition works the same way: `whisper-large-v3` falls back to `whisper-large-v3-turbo`. To change the models or their order, edit `llm.local.json` in the project folder (format in `llm.example.json`); no restart needed.

> The audio track is uploaded to Groq for recognition. Only process videos you have the right to use; subtitles are for personal study only.

### Settings

Open with the gear icon at the top right. Settings are stored in `library/settings.json` (except the Groq API key, see the table).

| Setting | Default | Notes |
| --- | --- | --- |
| Download resolution | 720p | Best available, 1080p, 720p or 480p. 720p is enough for panel detection |
| Video folder | `downloadedVideo/` in the project | Affects new downloads only; existing videos keep working |
| Score folder | `savedScores/` in the project | Affects newly saved scores only; existing ones keep working |
| Folder for the Video Download page | `downloads/` in the project | Used only by the **Video Download** page (YouTube / Bilibili links), separate from the SKY GUITAR video folder above; affects new downloads only |
| Subtitle folder | `subtitles/` in the project | Affects newly created subtitles only |
| Speech recognition for Video Subtitles | Groq Whisper | Or local faster-whisper (install separately), with a choice of local model (base.en / small.en / medium.en / large-v3) |
| Groq API Key | none | Needed for recognition and translation in Video Subtitles. Stored in `llm.local.json` in the project folder (readable only by you, not in git). Leave empty to keep it; tick “清除” to remove it |
| Use browser cookies for downloads | Off | If YouTube asks you to confirm you’re not a bot or to sign in, choose the browser you use YouTube in (Chrome, Safari, …) |
| Web port | 8765 | Takes effect after a restart; `--port` on the command line wins |

### Where data is stored

All of these files and folders are listed in `.gitignore`, so they never go into the repository.

| Location | Contents |
| --- | --- |
| `downloadedVideo/` | Downloaded videos (named by title) |
| `savedScores/` | PDFs in My Scores |
| `downloads/` | YouTube / Bilibili videos from the **Video Download** page |
| `subtitles/` | Subtitles from **Video Subtitles**, one folder per video |
| `llm.local.json` | Groq API key and translation model settings |
| `library/channel.json` | Channel video list |
| `library/downloads.json`, `library/scores.json` | Download list, score list |
| `library/settings.json` | Settings |
| `library/links.json` | Score–video links (only those you set by hand; video scores are linked automatically) |
| `library/dl_history.json` | History of the **Video Download** page |
| `library/sub_history.json`, `library/subs/<record ID>/` | **Video Subtitles** history, and cached recognition / translation results |
| `library/views.json` | How many times each video, score and video + score was opened from the list (for sorting by popularity) |
| `library/videos/<video id>/` | Extracted rows, generated PDF and waveform for each video |
| `library/enhance/<job id>/` | PDF Enhance working files: a copy of the uploaded file, extracted pages, result |
| `library/server.log`, `library/server.pid` | Log and process ID when running in the background |

---

## 🧰 Installation & Startup Details

### What the installer does

`install.sh` does the following, in order:

1. Checks for / installs the Xcode Command Line Tools (for `git`) and [Homebrew](https://brew.sh). The first Homebrew install asks for your login password.
2. Installs **Python 3.11+**, **ffmpeg** and **deno** with Homebrew. The Python that ships with macOS is too old; deno is the JavaScript runtime yt-dlp needs to download YouTube videos (skipped if node is installed).
3. Clones the project into `~/GuitarTabExtract` and checks out the **latest release** (the highest `vX.Y.Z` tag), or updates an existing copy to it. It prints the installed version at the end.
4. Creates a `.venv` virtual environment and installs `requirements.txt`; on the first install it creates `llm.local.json` from `llm.example.json`.

It is safe to run again: anything already installed is skipped, and your data, settings and Groq API key are kept.

To install somewhere else, set `GTE_DIR`:

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | GTE_DIR=~/Apps/GuitarTab bash
```

To install a specific version, or the latest development code (may be unstable), set `GTE_VERSION`:

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | GTE_VERSION=v0.3.0 bash   # a specific version
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | GTE_VERSION=main bash     # latest development code
```

### Already cloned with git

Run `./setup.sh` in the project folder. It checks for / installs ffmpeg and deno, creates `.venv`, and installs or upgrades the dependencies. Run it again after updating the code (`git pull`) so that new dependencies get installed.

### Start and stop

| Command | Notes |
| --- | --- |
| `./start.sh` | Foreground: logs in the terminal, Ctrl+C to stop. Same as double-clicking `start.command` |
| `./start.sh -b` | Background: keeps running after the terminal closes; logs go to `library/server.log` |
| `./start.sh --open` | Also open the browser (off by default; can be combined with `-b`) |
| `./start.sh -b --port 9000` | Other options are passed to the server (see below) |
| `./stop.sh` | Stops the server, whether it runs in the foreground or the background |

Running `start.sh` while the server is already up only reports that it is running; it does not start a second copy.

Server options (you can also start it directly with `.venv/bin/python -m webapp.server`):

| Option | Notes |
| --- | --- |
| `--port 9000` | Port (wins over the port in Settings) |
| `--host 0.0.0.0` | Allow other devices on your network (default: this machine only) |
| `--cookies-from-browser chrome` | Use the browser’s login for downloads (wins over Settings) |
| `--video-dir /path` | Default video folder (or the `GTE_VIDEO_DIR` environment variable) |
| `--open` | Open the browser after starting |

The `GTE_LIBRARY=/path` environment variable moves the `library/` data folder. `GTE_SCORE_DIR`, `GTE_DL_DIR` and `GTE_SUB_DIR` set the default score folder, the default folder for the Video Download page and the default subtitle folder (a folder chosen in Settings wins). `GROQ_API_KEY` can replace the Groq API key in Settings (if set, it wins); `GTE_LLM_CONFIG=/path/llm.json` moves the Groq config file.

### Requirements

- **Python 3.11+**
- **ffmpeg**: needed for frame extraction, waveforms, and extracting audio for Video Subtitles.
- **deno** (or node): needed to download YouTube videos; yt-dlp uses it to solve YouTube’s signature challenge. Without it, YouTube downloads often fail with 403.
- **Groq API Key**: needed only for Video Subtitles; free to create.
- **faster-whisper**: optional, only for local recognition in Video Subtitles: `.venv/bin/pip install faster-whisper`.
- **tesseract**: optional, only needed for the command-line `--check-measures`; install with `brew install tesseract`.

### Manual setup (other systems, untested)

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
# install ffmpeg — Ubuntu: sudo apt install -y ffmpeg; Windows: winget install Gyan.FFmpeg
# install deno (for YouTube downloads) — see https://docs.deno.com/runtime/getting_started/installation/
cp llm.example.json llm.local.json   # for Video Subtitles; the API key can be entered in Settings
python -m webapp.server --open
```

---

## 💻 Command-line Tools

Everything in the web UI also works from the command line, which is handy for batch jobs or tuning parameters. Run these commands in the project folder.

### Extract rows from a video: `tab_snap.py`

```bash
# Local video: detect the panel and its time range automatically (recommended)
.venv/bin/python tab_snap.py mp4/test_canon.mp4 -o pdf/canon_tabs.pdf

# Online link (--keep-video keeps the downloaded file)
.venv/bin/python tab_snap.py "https://www.youtube.com/watch?v=VIDEO_ID" --keep-video -o pdf/canon_tabs.pdf

# Manual time range and crop (videos that do not use the SKY GUITAR layout)
.venv/bin/python tab_snap.py mp4/test_canon.mp4 --start 00:03:53 --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" --crop-top-pad 0.02 -o pdf/canon_tabs.pdf
```

| Option | Default | Notes |
| --- | --- | --- |
| `--start` / `--end` | auto | Start / end time; by default, when the panel first / last appears |
| `--fps` | `2.0` | Frames sampled per second |
| `--crop` | auto | Manual ffmpeg crop, e.g. `iw:ih*0.4:0:ih*0.6` |
| `--no-auto-crop` | off | Disable detection (uses the whole frame if no `--crop` is given) |
| `--crop-top-pad` | `0.02` | Manual `--crop` only: how far to extend the top edge upwards (fraction of frame height) |
| `--threshold` | `6` | pHash dedup threshold |
| `--min-stable` | `2` | A frame must stay unchanged this many frames to be kept (drops transitions) |
| `--dpi` | `150` | Output PDF resolution |
| `--cookies-from-browser` | none | Use the browser’s login for downloads, e.g. `chrome` |
| `--keep-video` | off | Keep the downloaded video |

### Dedup, clean and A4 layout: `dedup_tabs.py`

The input can be a PDF from `tab_snap.py` or a folder of images.

```bash
.venv/bin/python dedup_tabs.py pdf/canon_tabs.pdf --title "CANON IN D" \
  --clean-highlight --a4 --a4-margin-top-mm 18 --a4-margin-bottom-mm 10 --a4-gap-mm 6 \
  -o pdf/canon_A4_print.pdf
```

| Option | Default | Notes |
| --- | --- | --- |
| `--binarize` | `180` | Binarization threshold before hashing (keeps the cursor from affecting dedup) |
| `--threshold` | `5` | Max pHash Hamming distance counted as a duplicate |
| `--drop-first` | `0` | Drop the first N rows after dedup |
| `--clean-highlight` | off | Remove blue/green highlight bars and convert to black-and-white |
| `--a4` / `--a4-landscape` | off | A4 portrait / landscape layout |
| `--a4-margin-mm` | `12` | Page margin (mm); set top and bottom separately with `--a4-margin-top-mm`, `--a4-margin-bottom-mm` |
| `--a4-gap-mm` | `6` | Gap between rows (mm) |
| `--per-page` | `0` | Rows per page (`0` = fill by height) |
| `--title` / `--title-font` | none / auto | First-page title and font file |
| `--check-measures` | off | OCR the measure numbers to catch missing rows (needs tesseract) |
| `--dpi` | `200` | Output resolution |
| `--dry-run` | off | Preview only, write nothing |

### Enhance a PDF: `pdf_enhance.py`

```bash
.venv/bin/python pdf_enhance.py "pdf/Sky Guitar.pdf" --pages 3-5,8 -o pdf/clear.pdf
```

| Option | Default | Notes |
| --- | --- | --- |
| `--pages` | all | Page range, e.g. `1-3,5` or `8-` (page 8 to the end) |
| `--dpi` | `300` | Output resolution |
| `--keep-color` | off | Keep colour boxes (removed by default) |
| `--strength` | `0` | -30 to 30: positive gives bolder strokes, negative thinner |

### Download a video by hand: yt-dlp

The web UI downloads videos for you. If you want a local copy first, so you can tune parameters on the command line:

```bash
.venv/bin/yt-dlp -f "bv*[height<=720]+ba/b" --merge-output-format mp4 \
  -o "mp4/%(title)s.%(ext)s" "https://www.youtube.com/watch?v=VIDEO_ID"
```

---

## 🔬 How It Works

- **Panel detection** (`panel_detect.py`): looks for groups of evenly spaced horizontal staff lines (5-line staves / 6-line TAB) in sampled frames, then grows each group out to the whole light-coloured panel. Taking the median over many frames gives a stable crop and the time range where the panel appears. The crop follows the panel edge, so tempo and position marks at the top are not cut off, and the red fingering-chart overlay at the start is detected and dropped.
- **Dedup** (`tab_snap.py`): each frame is binarized before computing a perceptual hash (pHash), so the semi-transparent playback cursor doesn’t matter. Frames are split into segments by comparing each one with the previous frame; only frames that stay stable are kept, one per score row.
- **Bar-number dedup** (`sheet_dedup.py`): finds the top staff line and the left end of the system, picks out the digits (the bar number) above and to the left of them, normalizes the digit shapes and compares them. No OCR is needed and the number is never read. Rows with the same bar number form a group; the copy with the least coloured clutter is kept, chosen only from the first consecutive appearance of that row so the PDF order stays right. Frames much less sharp than the others count as blurry. Run `.venv/bin/python sheet_dedup.py <sheets folder>` to see the analysis on its own (files are not changed).
- **Clean and layout** (`dedup_tabs.py`): blue/green highlight bars go back to a white background and highlighted notes back to black; the rows are then laid out on A4 pages with a title.
- **PDF enhancement** (`pdf_enhance.py`):
  1. Takes each page’s original image.
  2. Uses the minimum of the R, G and B channels as the grey level, so light colour boxes turn white and coloured notes turn black.
  3. Estimates the background brightness and divides it out, removing grey backgrounds and shadows.
  4. Upscales with Lanczos to the target resolution, sharpens, and binarizes with an Otsu threshold, keeping a narrow transition at the edges so they don’t look jagged.

---

## 🛠 FAQ

**A YouTube download fails with 403, or says “Sign in to confirm you’re not a bot”**
1. Upgrade yt-dlp first: `.venv/bin/python -m pip install -U yt-dlp`.
2. Make sure deno is installed: run `deno --version` in Terminal; if it is missing, run `brew install deno` and restart the server. A “未找到 deno / node” warning in the startup log means it is missing.
3. If it still fails, set “Use browser cookies for downloads” in Settings to a browser where you are signed in to YouTube. The first time Chrome cookies are read, macOS asks for your keychain password.

**Video Subtitles says “没有设置 Groq API Key” (no Groq API key) or “API Key 无效（401）” (invalid key)**
Enter the Groq API key again under **⚙ Settings** (create one at [console.groq.com/keys](https://console.groq.com/keys)), save, then click **Test translation** to check.

**Video Subtitles shows “被限流，N 秒后重试” (rate-limited, retrying in N seconds)**
This is just a log message, not an error. Groq’s free tier has per-minute and per-day limits for each model; when one model is rate-limited the program switches to another straight away and returns to it once it recovers. If every model has used up the day’s quota, it stops and tells you; finished parts are saved, so click **Create subtitles** again the next day to carry on.

**Video Subtitles says “没有识别到英文语音” (no English speech found)**
The video has no voice (instrumental only), or the speech isn’t English. Purely instrumental parts never get subtitles.

**“没有在视频中找到浅色乐谱面板” (no light score panel found in the video)**
The video doesn’t use the usual light-panel layout. Enter a manual crop under **Advanced**, e.g. `iw:ih*0.45:0:ih*0.55`, which takes the bottom 45% of the frame.

**Extracted rows are duplicated or missing**
- Duplicates: raise the dedup threshold a little (e.g. 8).
- Missing rows: lower the dedup threshold (e.g. 4), or set frames per second to 3–4.
- Extra rows can simply be excluded in the Review step; if auto dedup got one wrong, one click restores it.

**Thin lines break / small digits are hard to read after enhancement**
Move “Stroke weight” to the right (e.g. +10), or use 400 DPI.

**Grey specks remain after enhancement**
Move “Stroke weight” to the left (e.g. -10).

**The server doesn’t start because the port is in use**
Choose another port in Settings, or run `./start.sh --port 9000`.

**ffmpeg not found**
The app looks for ffmpeg in PATH, the Homebrew folders (`/opt/homebrew/bin`, `/usr/local/bin`) and every Anaconda / Miniconda environment (listed in `~/.conda/environments.txt`, so installs on external drives are found too). The one it uses is printed in the startup log (`ffmpeg：…`). If it is still not found:
- run `brew install ffmpeg`, or
- point to it with an environment variable: `GTE_FFMPEG=/path/to/bin/ffmpeg ./start.sh`.

**deno / node not found**
Run `brew install deno`, then restart the server.

**A Chinese title shows up as boxes**
Add `--title-font /System/Library/Fonts/PingFang.ttc` on the command line.

---

## 📁 Project Structure

```text
GuitarTabExtract/
├── webapp/              # Web UI: FastAPI backend (server.py), Video Subtitles (subtitles.py) + static frontend (static/)
├── tab_snap.py          # Video download/load, frame extraction, dedup, PDF export
├── panel_detect.py      # Automatic panel detection (position, time range, fingering overlay)
├── dedup_tabs.py        # Second-pass dedup, highlight cleanup, OCR check, title & A4 layout
├── pdf_enhance.py       # Screenshot score PDF enhancement
├── sheet_dedup.py       # Automatic row dedup by the top-left bar number
├── install.sh           # One-click installer (macOS only)
├── setup.sh             # Set up .venv and dependencies in a cloned project (macOS only)
├── start.sh / stop.sh   # Start (foreground / -b background) and stop (macOS only)
├── start.command        # Double-click in Finder to start
├── requirements.txt     # Python dependencies
├── llm.example.json     # Sample Groq config for Video Subtitles (llm.local.json is the real local config, not in git)
├── downloadedVideo/     # Downloaded videos (not in git)
├── savedScores/         # My Scores (not in git)
├── downloads/           # Videos from the Video Download page (not in git)
├── subtitles/           # Subtitles from Video Subtitles (not in git)
├── library/             # Web UI data (not in git)
├── mp4/ · pdf/          # Input / output folders for the command line (not in git)
└── README.md · README.zh-CN.md
```

---

## ⚠️ Copyright Notice

This tool was made only to explore techniques for automatically extracting scores from videos, and is for personal study and practice only. The videos and scores are copyrighted by [SKY GUITAR](https://www.youtube.com/@SkyGuitar) and the original authors. Do not use extracted content for any commercial purpose, and do not publicly distribute, repost or sell it, or otherwise infringe SKY GUITAR’s intellectual property. If you enjoy these works, please subscribe to the SKY GUITAR channel and get the official scores through its official channels to support the creator.

## 📄 License

GNU GPL v3 (see [LICENSE](LICENSE))
