# 🎵 FB Reels Audio Extractor

[![Version](https://img.shields.io/badge/version-1.0.0-blue?style=flat-square)](https://github.com/dneero/fb-reels-audio-extractor/releases/tag/v1.0.0)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/windows/)
[![Platform](https://img.shields.io/badge/platform-Windows%2011-0078D4?style=flat-square&logo=windows11&logoColor=white)](https://www.microsoft.com/windows/windows-11)

A local Windows 11 desktop app that turns **public** Facebook Reels into MP3 files.
It uses a real browser (Playwright) for discovery, yt-dlp for downloading, FFmpeg for
audio extraction, SQLite for history and Streamlit for the dashboard. Optional offline
transcription and smart naming use local Whisper (`faster-whisper`). No paid APIs, no
cloud services, no account required.

---

## Features

| Requirement | How it works |
| --- | --- |
| Public profile / page URL | Accepts `facebook.com/<name>` and builds the public `/reels/` tab URL |
| Discover Reels through permitted interactions | Chromium opens the page, accepts the cookie banner, scrolls like a visitor |
| Automatic scrolling | Configurable scroll steps and delay, stops after 4 rounds with no new links |
| Duplicate elimination | Reel ids are normalised and de-duplicated; queued/historical duplicates are skipped |
| Preview before downloading | Sortable, selectable table with caption, author, id and history status |
| Bulk selection | Checkbox column plus *Select all* / *Clear*, then one **Add to queue** button |
| MP3 extraction | yt-dlp + FFmpeg `FFmpegExtractAudio` post-processor |
| 128 / 192 / 256 / 320 kbps | Bitrate selector in the sidebar |
| Real-time progress | Live fragment dashboard: per-Reel progress, speed, ETA, queue metrics, log |
| SQLite history | `data/history.db`, upserted per Reel + bitrate |
| Pause / resume / retry | Per-job and global pause, resume continues the partial `.part` file, retry per job or all failed |
| Custom output directory | Text field plus native Windows folder picker |
| Optional local Whisper | faster-whisper (CPU, int8), used for transcription and naming; `.txt` sidecar optional |
| CSV metadata export | History tab export including transcript column (UTF-8 BOM for Excel) |
| Rate limiting + error handling | Minimum delay between downloads, yt-dlp sleep intervals, friendly error messages, retries |
| No bypassing of access restrictions | No login, no cookie injection, no CAPTCHA/anti-bot handling — a login wall stops the scan with a clear message |
| Local only | Everything runs on the machine; the dashboard binds to `127.0.0.1` |

---

## Screenshots

**1 · Discover** — scan a public profile or page, then preview and select the unique Reels it finds.

![Discover tab: Facebook profile URL field, Scan Reels button and empty results notice](docs/discover.png)

**2 · Downloads** — live progress, queue controls and the activity log, refreshed every two seconds.

![Downloads tab: active, queued, completed and failed counters with pause, resume and retry controls](docs/downloads.png)

**3 · Settings & Diagnostics** — parallelism, rate limiting, scroll behaviour, optional local Whisper and one-click tool installers.

![Settings tab: processing sliders, Whisper options and FFmpeg, Chromium and Whisper diagnostics](docs/settings.png)

---

## Installation

1. Install **Python 3.10+** for Windows (tick *Add python.exe to PATH*).
2. Double-click **`install.bat`**.

The installer creates `.venv`, installs the packages from `requirements.txt`, downloads the
Playwright Chromium build, downloads a static FFmpeg build into `vendor\ffmpeg\bin`, and
optionally installs `faster-whisper` for offline transcription.

## Running

Double-click **`run.bat`** (a one-click launcher — it runs the installer automatically if
`.venv` is missing). The dashboard opens at <http://127.0.0.1:8501>.
Close the console window to stop the app.

---

## Usage

1. **Discover** – paste a public profile or page URL (`https://www.facebook.com/somepage`),
   press **Scan Reels**. Chromium opens visibly by default; keep the window untouched while
   it scrolls. Every unique Reel link is listed once.
2. **Select** – tick the Reels you want (or *Select all*) and press **Add to queue**.
3. **Downloads** – watch live progress, pause/resume per Reel or everything, retry failures.
   MP3 files appear in the output folder (default `Music\FB Reels Audio Extractor`).
4. **History** – browse recorded downloads and export the metadata as CSV.
5. **Settings** – bitrate, parallelism, delays (rate limiting), scroll behaviour, Whisper
   options, diagnostics and one-click repair buttons for FFmpeg / Chromium / Whisper.

### File naming

```
YYYY-MM-DD - Author - Caption or transcript excerpt.mp3
```

If a caption is empty, the first words of the local transcript are used (when enabled);
otherwise `Reel <id>` is used. Names are sanitised for Windows and never overwrite an
existing file — duplicates get ` (2)`.

### Pause and resume

Pausing interrupts the transfer between progress callbacks. The partial `.part` file is kept
in `data\work\<reel id>\`, so **Resume** continues from the same byte instead of restarting.
Transcription and the FFmpeg conversion step are short and finish before a pause takes effect.

---

## Compliance and limits

* Only **public** content is accessed. The app never logs in, never imports cookies and never
  attempts to defeat rate limits, CAPTCHAs or other anti-bot protections.
* If Facebook shows a login wall, the scan stops and reports it. Reels that need a login
  cannot be downloaded through this app.
* Rate limiting defaults to 3 seconds between downloads with additional internal delays.
* You are responsible for respecting Facebook's terms of service and copyright. Only download
  content you have the right to use.
* Facebook changes its markup frequently. If discovery stops working, update yt-dlp
  (`.venv\Scripts\pip install -U yt-dlp`) and keep the browser window visible during scans.
* A signed-out visitor sees a limited grid: typically around 50 Reels per page, and only
  about 10 tiles when the browser runs headless (which is why the window is visible by
  default). The scan reports when it reaches that cap.
* Captions are not part of the logged-out Reels grid. The preview shows the view count and
  link; the caption is filled from yt-dlp metadata once a Reel is downloaded.

---

## Project layout

```
app.py                      Streamlit dashboard (discovery, downloads, history, settings)
fb_reels/config.py          Settings dataclass, paths, FFmpeg/Chromium discovery
fb_reels/scraper.py         Playwright discovery, login-wall detection, rate-limited scrolling
fb_reels/downloader.py      yt-dlp download, FFmpeg MP3 extraction, pause/cancel hooks
fb_reels/engine.py          Worker-thread queue: concurrency, pause/resume/retry, live state
fb_reels/transcriber.py     Optional local Whisper (faster-whisper)
fb_reels/naming.py          Intelligent file naming
fb_reels/db.py              SQLite history + CSV export
fb_reels/utils.py           URL parsing, filename sanitising, rate limiter, logging
scripts/install_ffmpeg.ps1  FFmpeg downloader used by install.bat and the UI
install.bat / run.bat       Automated setup and one-click launcher
data/                       config.json, history.db, logs, temp work dirs, Whisper models
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `FFmpeg was not found` | Settings → **Install / repair FFmpeg**, or `winget install Gyan.FFmpeg`, then restart |
| `Chromium is not installed for Playwright` | Settings → **Install Playwright Chromium** |
| `Facebook is asking for a login` | The page is not public; this app does not sign in |
| `No public Reels were found` | Page has no Reels or Facebook served a limited page — retry with the browser visible |
| Downloads fail with "Unable to extract" | Update yt-dlp: `.venv\Scripts\pip install -U yt-dlp` |
| Port 8501 already in use | Close the other app, or run `run.bat` after editing the port |
| Whisper is slow | Use a smaller model (`tiny`/`base`); the first run downloads the model into `data\models` |
