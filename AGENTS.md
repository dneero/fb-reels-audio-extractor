# AGENTS.md

Guidance for contributors and coding agents working on Universal Web Media Extractor.

## What this is

A local Windows 11 app: a Streamlit dashboard, Playwright discovery, yt-dlp + FFmpeg audio
extraction (MP3, FLAC, WAV or the site's untouched stream) and MP4 merging, and SQLite history. Discovery supports Facebook Reels,
YouTube (channels and single videos) and Instagram (profiles and single Reels/posts). Everything runs on the user's machine. There is no
cloud service, no paid AI API and no server beyond Streamlit bound to `127.0.0.1`.

The app was renamed from "FB Reels Audio Extractor" in 1.3.0. The display name lives in
`config.APP_NAME`; the Python package stays `fb_reels` and the GitHub repository keeps its
old slug, so imports and history paths must not be renamed casually.

## Project structure

```
app.py                      Streamlit UI: sidebar + Material tab bar (only the selected panel renders)
.streamlit/config.toml      Material 3 palette, radii and fonts; also copied by the portable build
portable_launcher.py        Entry point of the frozen portable build (starts Streamlit in-process)
fb_reels/config.py          Settings dataclass, paths, FFmpeg/Chromium/Whisper discovery
fb_reels/platforms.py       Platform registry: detection, id parsing, single/collection targets
fb_reels/scraper.py         Playwright discovery for Facebook, YouTube and Instagram, login-gate detection
fb_reels/downloader.py      yt-dlp download, MP3/FLAC/WAV extraction / MP4 merge, pause/cancel hooks
fb_reels/chapters.py        Chapter spans, and lossless per-chapter FFmpeg splitting
fb_reels/engine.py          Worker-thread queue: concurrency, pause/resume/retry, live state
fb_reels/db.py              SQLite history and CSV export
fb_reels/naming.py          File naming from captions and transcripts
fb_reels/transcriber.py     Optional local faster-whisper transcription
fb_reels/utils.py           Filename sanitising, rate limiter, formatting, logging
scripts/install_ffmpeg.ps1  FFmpeg download into vendor/ffmpeg/bin
scripts/build_portable.ps1  PyInstaller build + FFmpeg/Chromium copy into dist/
packaging/portable.spec     PyInstaller spec for the one-folder portable build
build_portable.bat          One-click portable build
requirements-build.txt      PyInstaller only; never needed at runtime
install.bat / run.bat       Automated setup and the one-click launcher
docs/PORTABLE.txt           Readme copied into the portable folder
docs/                       README screenshots
data/                       runtime state: config.json, history.db, logs, work, models (git-ignored)
vendor/                     downloaded FFmpeg build (git-ignored)
```

## Run locally

```bat
install.bat   REM once: .venv, dependencies, Chromium, FFmpeg, optional Whisper
run.bat       REM starts the app at http://127.0.0.1:8501
```

The same steps by hand:

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_ffmpeg.ps1
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Always bind to `127.0.0.1`, never `0.0.0.0`.

## Portable build

`build_portable.bat` runs `scripts/build_portable.ps1`: PyInstaller on `packaging/portable.spec`,
then FFmpeg from `vendor\ffmpeg\bin` is copied next to the exe. Chromium is only bundled with `-WithChromium`; otherwise `PLAYWRIGHT_BROWSERS_PATH` points at a Chromium Playwright
already installed on the machine, and `scraper._launch_browser` falls back to Edge or Chrome
(`channel="msedge"` then `"chrome"`). That keeps the folder around 450 MB. `Universal Web Media Extractor.exe --check` prints the resolved paths and launches the
browser once, which is the quickest way to confirm a frozen build can still discover. `config.ROOT` points beside the exe when `sys.frozen` is set, so
`data\`, `ffmpeg\` and `browsers\` travel with the folder, and `cfg.PORTABLE` disables the
pip/PowerShell maintenance buttons that only make sense for a source install. Never bundle
the dev venv, `data\` or logs into the build. Verify a build by starting
`Universal Web Media Extractor.exe --no-browser --port 86xx`, loading that URL and checking
the tabs render.

## Verify changes

Minimum for any change:

```bat
.venv\Scripts\python.exe -m compileall -q app.py fb_reels
```

then load the app (HTTP 200 at `/`) and confirm the tab you touched renders without a
Streamlit exception.

- **Scraper changes** – call `discover("facebook", url, headless=False, ...)` against a real public
  page and `discover("youtube", channel_url, headless=True, ...)` against a real channel. Expect
  roughly 50 Reels for an anonymous Facebook visitor and only about 10 tiles in headless mode, so
  test Facebook with a visible browser. Instagram is usually gated for signed-out visitors, so a
  `ScrapeError` about its login gate is the normal outcome; the collector's URL patterns can be
  checked against the public HTML. Login gates on some pages are normal, not bugs.
- **Platform changes** – exercise `fb_reels.platforms` directly: detection, `single_item` for
  every supported URL shape (including `/reel/`, `/p/` and `/tv/` Instagram links),
  `collection_targets` for channels/profiles, and rejection of a collection URL in single mode
  (it raises `ValueError`).
- **Download changes** – exercise `download_audio` against a file served locally
  (`python -m http.server`) instead of a third-party site, and check the duration and bitrate of
  every audio quality with `ffprobe` (MP3 bitrate, FLAC/WAV lossless, original keeps its codec). For MP4, pass `format="mp4"`/`video_quality=360` and confirm one merged file with
  a video and an audio stream whose height is within the requested limit.
- **Queue changes** – stub `fb_reels.engine.download_audio` to test pause/resume/retry without network.

## No-login / no-bypass rule

Never add: signing in, cookie import or export, user-agent or fingerprint spoofing, CAPTCHA
solving, proxy rotation, or anything else meant to get around Facebook's, YouTube's or
Instagram's access controls. If a site shows a login gate, discovery must stop and raise `ScrapeError` with a clear
message that the UI displays. Scope is limited to public content a signed-out visitor can see.

## Conventions

- Python 3.10+. New runtime dependencies need `requirements.txt` and `install.bat` updated too.
- Settings live in `fb_reels.config.Settings`, persist to `data/config.json`, and reach workers
  through `engine.apply_settings`.
- Downloads run on daemon worker threads. The UI reads state only via `engine.snapshot()` and
  changes it only through engine methods (`add_reels`, `pause_job`, `resume_job`, `retry_job`, ...).
- History writes go through `HistoryDB`; keep the `(platform, reel_id, format, bitrate)` upsert
  behaviour and the `platform:media_id` dedupe key from `fb_reels.platforms.item_key`. The `bitrate`
  column holds the audio quality key for audio rows (`128`-`320` MP3, `1000` FLAC, `1411` WAV,
  `0` original) and the height (e.g. 720) for video rows.
- Output format lives in `config.FORMATS` (`mp3`/`mp4`), `config.AUDIO_QUALITIES` and
  `config.VIDEO_QUALITIES`; `config.audio_codec`/`audio_suffix` map an audio quality key to the
  FFmpeg encoder and output extension, and the downloader branches on `DownloadRequest.is_video`.
  Keep audio and MP4 downloads separate in history.
- Platform-specific URL knowledge belongs in `fb_reels/platforms.py`, not in the UI or utils.
  The Discover URL field uses `platforms.url_mode()` to preselect the platform and
  single/collection mode; the selectors keep working as manual overrides.
- `.bat` files must stay CRLF (`.gitattributes` enforces it) and self-locate with `cd /d "%~dp0"`.
- The version lives in `fb_reels/config.py` (`APP_VERSION`), `pyproject.toml` and `CHANGELOG.md`.
  Bump all three for a release and tag it `vX.Y.Z`.
- Never commit `.venv/`, `vendor/` or `data/`.
- Keep UI copy in English and keep the footer line (copyright + "Powered by Meghdigital").
