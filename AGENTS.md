# AGENTS.md

Guidance for contributors and coding agents working on FB Reels Audio Extractor.

## What this is

A local Windows 11 app: a Streamlit dashboard, Playwright discovery, yt-dlp + FFmpeg MP3
extraction and SQLite history. Everything runs on the user's machine. There is no cloud
service, no paid AI API and no server beyond Streamlit bound to `127.0.0.1`.

## Project structure

```
app.py                      Streamlit UI: sidebar + 4 tabs (Discover, Downloads, History, Settings)
fb_reels/config.py          Settings dataclass, paths, FFmpeg/Chromium/Whisper discovery
fb_reels/scraper.py         Playwright discovery, login-gate detection, rate-limited scrolling
fb_reels/downloader.py      yt-dlp download, FFmpeg MP3 extraction, pause/cancel hooks
fb_reels/engine.py          Worker-thread queue: concurrency, pause/resume/retry, live state
fb_reels/db.py              SQLite history and CSV export
fb_reels/naming.py          File naming from captions and transcripts
fb_reels/transcriber.py     Optional local faster-whisper transcription
fb_reels/utils.py           URL parsing, filename sanitising, rate limiter, logging
scripts/install_ffmpeg.ps1  FFmpeg download into vendor/ffmpeg/bin
install.bat / run.bat       Automated setup and the one-click launcher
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

## Verify changes

Minimum for any change:

```bat
.venv\Scripts\python.exe -m compileall -q app.py fb_reels
```

then load the app (HTTP 200 at `/`) and confirm the tab you touched renders without a
Streamlit exception.

- **Scraper changes** – call `scrape_profile(url, headless=False, ...)` against a real public page.
  Expect roughly 50 Reels for an anonymous visitor and only about 10 tiles in headless mode, so
  test with a visible browser. Login gates on some pages are normal, not bugs.
- **Download changes** – exercise `download_audio` against a file served locally
  (`python -m http.server`) instead of a third-party site, and check the MP3 duration and bitrate
  with `ffprobe`.
- **Queue changes** – stub `fb_reels.engine.download_audio` to test pause/resume/retry without network.

## No-login / no-bypass rule

Never add: signing in, cookie import or export, user-agent or fingerprint spoofing, CAPTCHA
solving, proxy rotation, or anything else meant to get around Facebook's access controls.
If Facebook shows a login gate, discovery must stop and raise `ScrapeError` with a clear message
that the UI displays. Scope is limited to public content a signed-out visitor can already see.

## Conventions

- Python 3.10+. New runtime dependencies need `requirements.txt` and `install.bat` updated too.
- Settings live in `fb_reels.config.Settings`, persist to `data/config.json`, and reach workers
  through `engine.apply_settings`.
- Downloads run on daemon worker threads. The UI reads state only via `engine.snapshot()` and
  changes it only through engine methods (`add_reels`, `pause_job`, `resume_job`, `retry_job`, ...).
- History writes go through `HistoryDB`; keep the `(reel_id, bitrate)` upsert behaviour.
- `.bat` files must stay CRLF (`.gitattributes` enforces it) and self-locate with `cd /d "%~dp0"`.
- The version lives in `fb_reels/config.py` (`APP_VERSION`), `pyproject.toml` and `CHANGELOG.md`.
  Bump all three for a release and tag it `vX.Y.Z`.
- Never commit `.venv/`, `vendor/` or `data/`.
- Keep UI copy in English and keep the footer line (copyright + "Powered by Meghdigital").
