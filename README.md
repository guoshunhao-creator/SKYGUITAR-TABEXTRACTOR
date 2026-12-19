[English](README.md) | [简体中文](README.zh-CN.md)

# GuitarTabExtract 🎸

Extract guitar tabs (TAB + standard notation) from scrolling/playing videos (local MP4 or URLs) or existing PDFs, filter dark frames, deduplicate with binarized pHash, remove blue/green highlight bars, optionally verify measure numbers with OCR, add a title banner, and export print-ready **A4 PDFs**.

## ✨ Key Features

- **Video Extraction & Initial Dedup (`tab_snap.py`)**
  - Supports local video files (e.g., `mp4/test_canon.f399.mp4`) and video URLs via `yt-dlp`.
  - Supports time slicing (`--start` / `--end`), frame rate (`--fps`), and cropping (`--crop`).
  - Built-in `--crop-top-pad` (default `0.02`, roughly half a letter height) expands the top crop boundary with `ffmpeg` comma escaping (`\,`) so position markers, circled numbers, and symbols are not clipped.
- **Deduplication, Cleanup & A4 Layout (`dedup_tabs.py`)**
  - **Direct PDF or image directory input**: Uses pure-Python `pypdf` to extract embedded bitmap pages with zero native build dependencies.
  - **Cursor-aware pHash deduplication**: Binarizes frames (`--binarize`) before computing pHash so translucent highlight cursors do not break duplicate detection.
  - **Drop occluded leading rows**: Uses `--drop-first 1` (after deduplication) to remove rows blocked by hands at the start.
  - **Print-grade monochrome cleanup**: `--clean-highlight` strips semi-transparent blue/green playback bars and restores highlighted notes/numbers to dark/black.
  - **Gap & measure checks**: Optional `--check-measures` (requires `tesseract`) checks measure numbers, plus built-in frame-gap and pHash jump warnings.
  - **A4 layout & title banner**: `--a4` composes standard A4 pages with independent top/bottom margins (`--a4-margin-top-mm`, `--a4-margin-bottom-mm`), row spacing (`--a4-gap-mm`), optional fixed rows per page (`--per-page`), and a centered title on page 1 (`--title`, `--title-font`).

## 📁 Recommended Project Layout

```text
GuitarTabExtract/
├── tab_snap.py          # Step 1: download/load video, crop, initial pHash dedup, PDF export
├── dedup_tabs.py        # Step 2: PDF/dir dedup, OCR check, highlight cleanup, title, A4 layout
├── requirements.txt     # Python dependencies
├── setup.sh             # One-click local setup script (macOS / Linux)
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

## 🚀 Automatic & Manual Local Setup

### System Requirements
- **Python 3.10+**
- **ffmpeg** (required for video frame extraction)
- **tesseract** (optional, only required for `--check-measures`)

### Automatic Setup (macOS / Linux)
Run the included `setup.sh` script to check/install `ffmpeg`, create `.venv`, install `requirements.txt`, and create `mp4/` and `pdf/`:

```bash
chmod +x setup.sh
./setup.sh
```

### Manual Setup (including Windows)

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

## 📖 Usage

### Step 1: Extract frames from video (`tab_snap.py`)

```bash
# Local video
.venv/bin/python tab_snap.py mp4/test_canon.f399.mp4 \
  --start 00:03:53 \
  --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" \
  --crop-top-pad 0.02 \
  --dpi 200 \
  -o pdf/sky_canon_tabs-2.pdf

# Direct URL (with --keep-video to cache the download)
.venv/bin/python tab_snap.py "https://www.youtube.com/watch?v=VIDEO_ID" \
  --start 00:03:53 \
  --fps 2 \
  --crop "iw:ih*0.4:0:ih*0.6" \
  --keep-video \
  -o pdf/sky_canon_tabs-2.pdf
```

### Step 2: Deduplicate, clean highlight bars, add title, and export A4 PDF (`dedup_tabs.py`)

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

## ⚙️ Options Reference

### `tab_snap.py`
| Option | Default | Description |
| --- | --- | --- |
| `--start` / `--end` | `00:00:00` / None | Start and optional end timestamps |
| `--fps` | `1.0` | Frames extracted per second |
| `--crop` | None | `ffmpeg` crop expression, e.g., `iw:ih*0.4:0:ih*0.6` |
| `--crop-top-pad` | `0.02` | Ratio of frame height to expand top crop upward |
| `--threshold` | `6` | Initial pHash deduplication threshold |
| `--dpi` | `150.0` | Output PDF DPI |
| `--keep-video` | Off | Keep downloaded video file |

### `dedup_tabs.py`
| Option | Default | Description |
| --- | --- | --- |
| `--binarize` | `180` | Binarization threshold used before pHash comparison |
| `--threshold` | `5` | Max pHash Hamming distance treated as duplicate |
| `--drop-first` | `1` | Drop the first `N` deduplicated rows (`0` to keep all) |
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
- **CJK title rendering**: Pass a CJK-capable font via `--title-font` (e.g., `/System/Library/Fonts/PingFang.ttc` on macOS).

## 📄 License

MIT License