[English](README.md) | [简体中文](README.zh-CN.md)

# GuitarTabExtract 🎸

Extract guitar tabs (TAB + standard notation) from scrolling/playing videos (local MP4 or URLs) or existing PDFs, filter dark frames, deduplicate with binarized pHash, remove blue/green highlight bars, optionally verify measure numbers with OCR, add a title banner, and export print-ready **A4 PDFs**.

## ✨ Key Features

- **Web UI (`webapp/`)**
  - Lists every video of the **SKY GUITAR** YouTube channel with title search; other videos can be added by URL.
  - Step by step: download → extract tabs → include/exclude rows → generate a print-ready A4 PDF (preview, print, download).
- **Video Extraction & Dedup (`tab_snap.py`)**
  - Supports local video files (e.g., `mp4/test_canon.f399.mp4`) and video URLs via `yt-dlp`.
  - **Automatic tab-panel detection** (`panel_detect.py`): without `--crop`, it first finds the staff/TAB line groups and grows them to the whole light score panel, so the panel is found whether it sits at the bottom, the top or the top-left, together with the time range in which it appears. The crop edge is the panel edge, so tempo marks, position markers and circled numbers at the top are never clipped; the red-framed fingering diagram shown over the first row is painted out.
  - Binarized pHash dedup that ignores transition frames, keeping one image per row.
  - Manual time slicing (`--start` / `--end`), frame rate (`--fps`) and cropping (`--crop` with `--crop-top-pad`) are still available.
- **Deduplication, Cleanup & A4 Layout (`dedup_tabs.py`)**
  - **Direct PDF or image directory input**: Uses pure-Python `pypdf` to extract embedded bitmap pages with zero native build dependencies.
  - **Cursor-aware pHash deduplication**: Binarizes frames (`--binarize`) before computing pHash so translucent highlight cursors do not break duplicate detection.
  - **Drop leading rows**: `--drop-first N` removes the first N rows after dedup (default 0; automatic mode already handles the fingering-diagram overlay).
  - **Print-grade monochrome cleanup**: `--clean-highlight` strips semi-transparent blue/green playback bars and restores highlighted notes/numbers to dark/black.
  - **Gap & measure checks**: Optional `--check-measures` (requires `tesseract`) checks measure numbers, plus built-in frame-gap and pHash jump warnings.
  - **A4 layout & title banner**: `--a4` composes standard A4 pages with independent top/bottom margins (`--a4-margin-top-mm`, `--a4-margin-bottom-mm`), row spacing (`--a4-gap-mm`), optional fixed rows per page (`--per-page`), and a centered title on page 1 (`--title`, `--title-font`).

## 📁 Recommended Project Layout

```text
GuitarTabExtract/
├── tab_snap.py          # Step 1: download/load video, auto-detect panel, extract, dedup, PDF export
├── pdf_enhance.py       # Screenshot score PDF enhancement (remove colour boxes, upscale, sharpen, binarize)
├── panel_detect.py      # Automatic score-panel detection (position, time range, overlay box)
├── dedup_tabs.py        # Step 2: PDF/dir dedup, OCR check, highlight cleanup, title, A4 layout
├── webapp/              # Web UI (FastAPI backend + static frontend)
├── downloadedVideo/     # Videos downloaded by the web UI (named by title) + downloads.json (ignored in Git)
├── savedScores/        # PDFs saved in "My Scores" (ignored in Git)
├── library/             # Web UI data: channel list, extracted rows, PDFs (ignored in Git)
├── requirements.txt     # Python dependencies
├── install.sh           # One-click installer (macOS only): Homebrew/Python/ffmpeg, clone, setup
├── setup.sh             # Set up .venv and dependencies in a cloned project (macOS only)
├── start.sh             # One-click start (macOS only): foreground by default, -b for background
├── stop.sh              # One-click stop (macOS only): stops foreground or background servers
├── start.command        # Double-click in Finder to start (runs start.sh in the foreground)
├── README.md            # English documentation (default)
├── README.zh-CN.md      # Simplified Chinese documentation
├── mp4/                 # Local source videos (ignored in Git)
└── pdf/                 # Generated PDFs (ignored in Git)
```

## 📥 Downloading YouTube Videos

Use **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** to download YouTube videos reliably (YouTube player rules change often, so keep `yt-dlp` updated):

```bash
# Install / upgrade
pip install -U yt-dlp
# Or on macOS (Homebrew)
brew install yt-dlp

# Download and merge MP4 into mp4/
yt-dlp -f "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b" \
  --merge-output-format mp4 \
  -o "mp4/%(title)s.%(ext)s" \
  "https://www.youtube.com/watch?v=VIDEO_ID"
```

Downloading to `mp4/` first and passing the local file to `tab_snap.py` is recommended when re-tuning `--crop`, `--start`, or `--fps`, or when dealing with auth/rate limits.

## 🚀 Installation (macOS only for now)

> ⚠️ The one-click installer `install.sh`, the setup script `setup.sh` and the start/stop scripts `start.sh`, `stop.sh`, `start.command` **currently support macOS only** (Apple Silicon / Intel). Linux and Windows are untested; see “Manual Setup” below if you want to try.

### One-click install (recommended)
Open Terminal and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | bash
```

The script will:
1. Check/install the Xcode Command Line Tools (for `git`) and [Homebrew](https://brew.sh) (first install asks for your login password);
2. Install **Python 3.10+** and **ffmpeg** via Homebrew;
3. Clone the project into `~/GuitarTabExtract` (or update it if it already exists);
4. Create `.venv` and install `requirements.txt`.

Then open `~/GuitarTabExtract` in Finder and **double-click `start.command`** — the server starts and your browser opens automatically. Or use `start.sh` / `stop.sh` in Terminal (see “Web UI”). To upgrade later, just run the install command again; your videos, scores and settings are kept.

Optional: set `GTE_DIR` to choose the install folder, e.g. `curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | GTE_DIR=~/Apps/GuitarTab bash`.

### Already cloned (macOS)
Run `./setup.sh` in the project folder: checks/installs `ffmpeg`, creates `.venv`, installs dependencies and creates `mp4/` and `pdf/`.

### System Requirements
- **Python 3.10+** (the Python bundled with macOS is too old; the installer gets a newer one from Homebrew)
- **ffmpeg** (required for frame extraction and waveforms)
- **tesseract** (optional, only for `--check-measures`: `brew install tesseract`)

### Manual Setup (other systems, untested)

```bash
# 1. Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1

# 2. Upgrade pip and install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# 3. Create working folders
mkdir -p mp4 pdf

# 4. Install ffmpeg
# macOS:   brew install ffmpeg
# Ubuntu:  sudo apt update && sudo apt install -y ffmpeg
# Windows: winget install Gyan.FFmpeg
```

## 🌐 Web UI (recommended)

```bash
./start.sh                  # foreground: logs in the terminal, Ctrl+C to stop (same as double-clicking start.command)
./start.sh -b               # background: keeps running after the terminal closes, logs to library/server.log
./start.sh -b --port 9000   # other options are passed to the server; --no-open skips opening the browser
./stop.sh                   # stop the server (foreground or background)
```

The browser opens automatically (default http://127.0.0.1:8765). Running `start.sh` again while the server is up does nothing; the PID is kept in `library/server.pid`.

1. Click **Refresh channel list** (top left) to load all SKY GUITAR videos (cached in `library/channel.json`), then filter by title.
2. Select a video and click through: **Download** → **Extract** → click rows to exclude them → **Generate PDF**. After downloading you can play the video in the page; before extracting, click the audio waveform to place the cursor (it does not start playback; use the player to listen) and use "set to current position" for start/end (leave empty for auto-detection).
3. Preview the PDF in the page, or open it in a new window to print or download; click **Save to My Scores** to keep it in `savedScores/`.
4. Switch to **PDF Enhance** (top bar): pick a blurry score PDF → preview and select pages → extract → preview the result (removes blue boxes/highlights and grey background, upscales to 300 DPI, sharpens, binarizes) → generate the PDF → save it to My Scores. CLI: `.venv/bin/python pdf_enhance.py "pdf/xxx.pdf" --pages 3-5 -o pdf/clear.pdf`.
5. The sidebar has three tabs: **Channel** (all channel videos), **My Videos** (downloaded videos) and **My Scores** (saved PDFs: view, print, download, delete).

The gear icon (top right) opens **Settings**: download resolution (highest / 1080p / 720p (default) / 480p), the video folder, the score folder (changing a folder only affects files saved afterwards; existing files keep working) the web port (takes effect after a restart; `--port` on the command line wins) and browser cookies for downloads (off by default; enable only when YouTube asks you to sign in), stored in `library/settings.json`.

Downloaded videos are named after their title, saved under `downloadedVideo/` (configurable in Settings) and recorded in `library/downloads.json`, so after a restart already-downloaded videos are never fetched again (entries whose file was deleted are dropped automatically).

Options: `--port 9000`; `--cookies-from-browser chrome` when YouTube asks you to sign in ("Sign in to confirm you're not a bot"); `--video-dir /path` (or env var `GTE_VIDEO_DIR`) changes the video folder; env var `GTE_LIBRARY=/path` moves the data directory.

## 📖 Command-line Usage

### Step 1: Extract frames from video (`tab_snap.py`)

```bash
# Local video: automatic panel and time-range detection (recommended)
.venv/bin/python tab_snap.py mp4/test_canon.f399.mp4 -o pdf/sky_canon_tabs.pdf

# Direct URL (with --keep-video to cache the download)
.venv/bin/python tab_snap.py "https://www.youtube.com/watch?v=VIDEO_ID" --keep-video -o pdf/sky_canon_tabs.pdf

# Manual time range and crop (for videos with a different layout)
.venv/bin/python tab_snap.py mp4/test_canon.f399.mp4 \
  --start 00:03:53 \
  --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" \
  --crop-top-pad 0.02 \
  -o pdf/sky_canon_tabs.pdf
```

### Step 2: Deduplicate, clean highlight bars, add title, and export A4 PDF (`dedup_tabs.py`)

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

## ⚙️ Options Reference

### `tab_snap.py`
| Option | Default | Description |
| --- | --- | --- |
| `--start` / `--end` | auto | Time range; defaults to when the score panel first/last appears |
| `--fps` | `2.0` | Frames extracted per second |
| `--crop` | auto-detect | Manual `ffmpeg` crop expression, e.g., `iw:ih*0.4:0:ih*0.6` |
| `--no-auto-crop` | off | Disable detection (full frame when no `--crop`) |
| `--crop-top-pad` | `0.02` | Manual `--crop` only: ratio of frame height to expand top crop upward |
| `--threshold` | `6` | pHash deduplication threshold |
| `--min-stable` | `2` | Minimum consecutive frames for a row to be kept (drops transitions) |
| `--dpi` | `150.0` | Output PDF DPI |
| `--keep-video` | Off | Keep downloaded video file |

### `dedup_tabs.py`
| Option | Default | Description |
| --- | --- | --- |
| `--binarize` | `180` | Binarization threshold used before pHash comparison |
| `--threshold` | `5` | Max pHash Hamming distance treated as duplicate |
| `--drop-first` | `0` | Remove the first `N` rows after deduplication |
| `--clean-highlight` | Off | Remove blue/green highlight bars and convert to monochrome |
| `--a4` | Off | Compose pages onto standard A4 canvas |
| `--a4-landscape` | Off | Use landscape A4 orientation (with `--a4`) |
| `--a4-margin-mm` | `12.0` | Default margin in mm (`--a4-margin-mm 12` applies to all sides unless overridden) |
| `--a4-margin-top-mm` | Same as default | Override top A4 margin in mm |
| `--a4-margin-bottom-mm` | Same as default | Override bottom A4 margin in mm |
| `--a4-gap-mm` | `6.0` | Vertical spacing between rows in mm |
| `--per-page` | `0` | Fixed rows per A4 page (`0` = auto-fit by height) |
| `--title` | None | Title drawn centered on page 1, e.g., `"CANON IN D"` |
| `--title-font` | Auto | Path to custom `.ttf`/`.ttc` font file |
| `--check-measures` | Off | Enable OCR measure-number verification (requires `tesseract`) |
| `--dry-run` | Off | Preview actions without moving, deleting, or exporting |

## 🛠 Troubleshooting

- **Missing `pypdf`**: Run `.venv/bin/python -m pip install "pypdf>=4.0.0"`.
- **Vector-only PDFs**: `pypdf` extracts embedded images; for vector PDFs, extract from source frames or render pages first.
- **Residual highlight tint**: Widen the color check in `clean_highlight_bar()` (for example `b > 165 and (b - r) > 8`).
- **Panel detection fails** ("no light score panel found"): the video uses a different layout; pass `--crop` manually (in the web UI: "Advanced parameters").
- **YouTube 403 / sign-in required**: run `pip install -U yt-dlp`; if it persists, add `--cookies-from-browser chrome` (CLI and web UI).
- **CJK title rendering**: Pass a CJK-capable font via `--title-font` (e.g., `/System/Library/Fonts/PingFang.ttc` on macOS).

## ⚠️ Copyright Notice

This tool was built only to explore the technique of extracting tabs from videos automatically, and is intended for personal study and practice. The videos and scores are copyrighted by [SKY GUITAR](https://www.youtube.com/@SkyGuitar) and the original authors. Do not use extracted content commercially, and do not publicly distribute, repost or sell it, or otherwise infringe SKY GUITAR's intellectual property. If you enjoy their work, subscribe to the SKY GUITAR channel and get the official scores through their official channels to support the creators.

## 📄 License

GNU GPL v3 (see [LICENSE](LICENSE))