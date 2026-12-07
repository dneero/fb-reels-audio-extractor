# 🎵 Universal Web Media Extractor

[![Version](https://img.shields.io/badge/version-1.6.0-blue?style=flat-square)](https://github.com/dneero/fb-reels-audio-extractor/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/windows/)
[![Platform](https://img.shields.io/badge/platform-Windows%2011-0078D4?style=flat-square&logo=windows11&logoColor=white)](https://www.microsoft.com/windows/windows-11)

A local Windows 11 desktop app that turns **public** Facebook Reels, **YouTube** videos and
**Instagram** Reels into **MP3, FLAC or WAV audio** (or the site's own untouched stream) or **MP4
video**. It uses a real browser (Playwright) for
discovery, yt-dlp for downloading, FFmpeg for audio extraction and MP4 merging, SQLite
for history and Streamlit for the dashboard. Optional offline transcription and smart
naming use local Whisper (`faster-whisper`). No paid APIs, no cloud services, no account
required.

---

## ⬇ Download

**[Download the latest release](https://github.com/dneero/fb-reels-audio-extractor/releases/latest)** — no installer, no Python, no admin rights. Unzip and double-click
`Universal Web Media Extractor.exe`.

| Build | Download | Size | Use it when |
| --- | --- | --- | --- |
| **Portable (slim)** | [UniversalWebMediaExtractor-1.6.0-portable-slim-win64.zip](https://github.com/dneero/fb-reels-audio-extractor/releases/latest/download/UniversalWebMediaExtractor-1.6.0-portable-slim-win64.zip) | ~170 MB | Your PC has **Microsoft Edge** (every Windows 11 machine) or Google Chrome — discovery borrows that browser |
| **Portable with Chromium** | [UniversalWebMediaExtractor-1.6.0-portable-win64.zip](https://github.com/dneero/fb-reels-audio-extractor/releases/latest/download/UniversalWebMediaExtractor-1.6.0-portable-win64.zip) | ~490 MB | No Edge or Chrome installed, or you want discovery to use its own bundled browser |

Windows SmartScreen may warn about the unsigned exe on first launch: choose **More info →
Run anyway**. Settings, history and logs stay in `data\` beside the exe, so the folder can be
copied or moved as a whole. Close the console window to stop the app.

Building it yourself is covered in [Portable build](#portable-build-no-installation); the
source install below is for development.

---

## Features

| Requirement | How it works |
| --- | --- |
| Three platforms | Platform selector: **Facebook** (Reels), **YouTube** (Videos + Shorts) and **Instagram** (Reels) |
| Single link or whole collection | Mode switch: *Single URL* converts one Reel/video, *Whole page / channel* scans all public items |
| Facebook page URL | Accepts `facebook.com/<name>` and builds the public `/reels/` tab URL |
| YouTube channel URL | Accepts `@handle`, `/channel/UC…`, `/c/…` and `/user/…`, then reads the Videos and Shorts tabs |
| Instagram profile URL | Accepts `instagram.com/<username>` and scans the profile's public `/reels/` tab |
| Single Reel / video link | Accepts `/reel/<id>`, `/watch?v=`, `/videos/…`, `youtu.be/<id>`, `/shorts/<id>`, `instagram.com/reel/<code>` and `instagram.com/p/<code>` |
| Discover through permitted interactions | Chromium opens the public page, accepts the cookie banner, scrolls like a visitor |
| Automatic scrolling | Configurable scroll steps and delay, stops after 4 rounds with no new links |
| Duplicate elimination | Items are keyed by `platform:id`, so the same id on two platforms stays distinct |
| Preview before downloading | Sortable, selectable table with platform, title, views, author, id and history status |
| Bulk selection | Checkbox column plus *Select all* / *Clear*, then one **Add to queue** button |
| Output formats | **MP3 / FLAC / WAV (audio)** or **MP4 (video)**, chosen in the sidebar before queuing |
| Audio extraction | yt-dlp + FFmpeg `FFmpegExtractAudio`: MP3, lossless FLAC or uncompressed WAV |
| Audio quality | 128 / 192 / 256 / 320 kbps MP3, **FLAC (lossless)** and **WAV (uncompressed)** for bitrates above 320, or **Original** (the site's own stream, no re-encode) |
| Chaptered audio | An item with chapters (YouTube videos) pauses and asks in a popup: keep one file, or save one file per chapter, cut losslessly from the audio already downloaded (the job's card keeps the same buttons if the popup is dismissed) |
| MP4 video | Best video stream + audio merged into one MP4 by FFmpeg |
| MP4 quality | 360p / 480p / 720p / 1080p / Best available — the bitrate follows the resolution |
| Real-time progress | Live fragment dashboard: per-Reel progress, speed, ETA, queue metrics, log |
| SQLite history | `data/history.db`, upserted per platform + item + format + quality |
| Pause / resume / retry | Per-job and global pause, resume continues the partial `.part` file, retry per job or all failed |
| Custom output directory | Text field plus native Windows folder picker |
| Optional local Whisper | faster-whisper (CPU, int8), used for transcription and naming; `.txt` sidecar optional |
| CSV metadata export | History tab export including transcript column (UTF-8 BOM for Excel) |
| Fast transfers | DASH fragments download 8 at a time, so long videos finish in seconds rather than minutes |
| Rate limiting + error handling | Minimum delay between items, friendly error messages, retries |
| No bypassing of access restrictions | No login, no cookie injection, no CAPTCHA/anti-bot handling — a login wall stops the scan with a clear message |
| Local only | Everything runs on the machine; the dashboard binds to `127.0.0.1` |
| Material Design | Google Material 3 palette, typography, tonal cards and pill buttons; Discover, Downloads, History and Settings are isolated tabs that render only the open panel |
| Smart URL detection | Pasting a link selects its platform and whether it is a single item or a whole page/channel; both selectors stay editable, so the detection can always be overridden |

---

## Screenshots

**1 · Discover** — pick a platform and mode, then scan a page/channel or paste a single link.

![Discover tab: platform and mode selectors, URL field and empty results notice](docs/discover.png)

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

## Portable build (no installation)

`build_portable.bat` freezes the app into one folder you can copy anywhere:

```
dist\Universal Web Media Extractor Portable\
    Universal Web Media Extractor.exe
    _internal\     Python runtime and libraries (do not edit)
    ffmpeg\bin\   bundled FFmpeg
    data\         settings, history, logs - created on first run
```

Double-click the exe: no installer, no admin rights, no Python, no `pip`. It starts the same
dashboard on <http://127.0.0.1:8501>, opens your browser, and keeps `data\` beside the exe, so
copying the folder copies your settings and history too. The console window it opens is the
stop button - close it to quit the app.

The build reuses the `.venv`, so run `install.bat` once before building. FFmpeg is copied in
from `vendor\`; when it is missing the script says so and the build still runs without it.
Discovery reuses a browser that is already on the machine - Playwright's Chromium if it is
installed, otherwise the **Microsoft Edge** that ships with Windows 11 or an installed Google
Chrome - so no browser is bundled and the folder stays around 450 MB. Build with
`scripts\build_portable.ps1 -WithChromium` to carry Playwright's Chromium and headless shell
too (about 1.2 GB) for machines without any of them.

Optional Whisper is left out to keep the folder small, so transcription remains a
source-install feature. `Universal Web Media Extractor.exe --check` prints what the build
found (FFmpeg, browsers, yt-dlp) and launches the browser once to prove discovery works.

Memory is the same as `run.bat`: one Python process with Streamlit and pandas. About 150 MB
of working set while idle, more while a scan drives a browser; the browser itself is the
largest part of a scan.

The build is a one-folder executable rather than a single file: a one-file exe re-extracts the
whole runtime to `%TEMP%` on every launch, which is slower and uses more disk.

---

## Usage

0. **Output** – in the sidebar pick **Format**: *MP3 (audio)* with an audio quality, or *MP4
   (video)* with a quality preset. The choice applies to everything you queue next, and each
   format keeps its own selection.
1. **Discover** – choose a **Platform** (Facebook, YouTube or Instagram) and a mode. With
   *Whole page / channel*, paste a public page, channel or profile URL
   (`https://www.facebook.com/somepage`, `https://www.youtube.com/@NASA`,
   `https://www.instagram.com/username`) and press **Scan**; Chromium opens visibly by default, so
   keep the window untouched while it scrolls. With *Single URL*, paste one Reel or video link and
   press **Add URL** — no browser is opened.
2. **Select** – tick the items you want (or *Select all*) and press **Add to queue**.
3. **Downloads** – watch live progress, pause/resume per Reel or everything, retry failures.
   Files appear in the output folder (default `Music\Universal Web Media Extractor`).
4. **History** – browse recorded downloads and export the metadata as CSV.
5. **Settings** – audio quality, parallelism, delays (rate limiting), scroll behaviour, Whisper
   options, diagnostics (including installed versus latest yt-dlp) and one-click buttons to
   update yt-dlp or repair FFmpeg / Chromium / Whisper. yt-dlp ships new extractors constantly,
   so updating it is the first fix for a link that suddenly fails.

### File naming

```
YYYY-MM-DD - Author - Caption or transcript excerpt.mp3
YYYY-MM-DD - Author - Caption or transcript excerpt.flac
YYYY-MM-DD - Author - Caption or transcript excerpt.wav
YYYY-MM-DD - Author - Caption or transcript excerpt.m4a
YYYY-MM-DD - Author - Caption or transcript excerpt.mp4
```

The extension follows the selected **Format** and audio quality; *Original* keeps the container
the site served, so it is usually `.m4a`. The text part is built the same way for every format.

If a caption is empty, the first words of the local transcript are used (when enabled);
otherwise `Reel <id>` is used. Names are sanitised for Windows and never overwrite an
existing file — duplicates get ` (2)`.

### Pause and resume

Pausing interrupts the transfer between progress callbacks. The partial `.part` file is kept
in `data\work\<reel id>\`, so **Resume** continues from the same byte instead of restarting.
Transcription and the FFmpeg conversion step are short and finish before a pause takes effect.

MP4 downloads are split into many fragments whose signed links expire after a while. When a
video transfer is rejected with `HTTP 401`, `403` or `410`, the item drops its stale fragments
and restarts once from the beginning with fresh links, instead of failing. MP3 resumes keep
their progress, and a job that finally fails deletes its leftover fragments so `data\work`
does not fill with dead `.part` files.

---

## Compliance and limits

* Only **public** content is accessed. The app never logs in, never imports cookies and never
  attempts to defeat rate limits, CAPTCHAs or other anti-bot protections.
* If Facebook or Instagram shows a login wall, the scan stops and reports it. Items that need
  a login cannot be downloaded through this app. Public YouTube channels need no sign-in;
  Instagram gates most profiles and some Reels for signed-out visitors, so expect that often.
* Rate limiting defaults to 3 seconds between downloads with additional internal delays.
* You are responsible for respecting Facebook's, YouTube's and Instagram's terms of service and
  copyright.
  Only download content you have the right to use.
* Both sites change their markup frequently. If discovery stops working, update yt-dlp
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
fb_reels/platforms.py       Platform registry: URL detection, ids, single/collection targets
fb_reels/scraper.py         Playwright discovery for Facebook, YouTube and Instagram, login-wall detection
fb_reels/downloader.py      yt-dlp download, MP3/FLAC/WAV extraction / MP4 merge, pause/cancel hooks
fb_reels/engine.py          Worker-thread queue: concurrency, pause/resume/retry, live state
fb_reels/transcriber.py     Optional local Whisper (faster-whisper)
fb_reels/naming.py          Intelligent file naming
fb_reels/db.py              SQLite history + CSV export
fb_reels/utils.py           Filename sanitising, rate limiter, formatting, logging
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
| `No public Reels were found` | Page/profile has no Reels or the site served a limited page — retry with the browser visible |
| `Instagram shows its login gate` | The profile is not viewable signed out; this app does not sign in. Try another public profile |
| `That does not look like a YouTube URL` | Use a channel URL (`youtube.com/@handle`) for a whole channel, or a video link for *Single URL* |
| YouTube shows no titles | Scroll state differs by run; rescan, and update yt-dlp. Titles are read from the public grid |
| Downloads fail with "Unable to extract" | Update yt-dlp: `.venv\Scripts\pip install -U yt-dlp` |
| Log says YouTube runs without a JavaScript runtime | Expected and harmless: downloads work, a few exotic YouTube formats are left out. Nothing needs installing. Installing Deno is optional and yt-dlp picks it up automatically |
| Port 8501 already in use | Close the other app, or run `run.bat` after editing the port |
| Whisper is slow | Use a smaller model (`tiny`/`base`); the first run downloads the model into `data\models` |
