# Changelog

All notable changes to FB Reels Audio Extractor are documented in this file.
This project follows [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-11-30

Multi-platform discovery plus single-URL conversion.

### Added

- **YouTube support** – the Discover tab now has a **Platform** selector with Facebook
  and YouTube. YouTube channel URLs (`/@handle`, `/channel/UC…`, `/c/…`, `/user/…`)
  open both the Videos and Shorts tabs, de-duplicate by video id, and read titles and
  view counts from the public channel page.
- **Single-URL mode** – choose *Single URL* instead of *Whole page / channel* and paste
  one Reel or video link (`/reel/`, `/reels/`, `/watch?v=`, `/videos/`, `youtu.be/…`,
  `/shorts/…`). The link goes straight to the preview table with platform and id, so a
  single item can be queued without opening a browser.
- **Platform column** in the preview and History tables, and platform tags on job cards.

### Changed

- Duplicate detection and history are keyed by `platform:media_id`; the history database
  gained a `platform` column (existing rows migrate to `facebook`) with a new unique
  index on `(platform, reel_id, bitrate)`.
- Discovery validates the URL for the selected platform and mode before opening a
  browser, with targeted error messages.
- Titles replace captions in the preview table; Facebook tiles still have no caption in
  the logged-out grid, so those are filled after download.

## [1.0.0] - 2026-11-30

First public release: a complete local Windows app for turning public Facebook
Reels into MP3 files.

### Added

- **Discovery** – Playwright opens the public Reels tab of a profile or page with a
  visible Chromium window, scrolls like a visitor, and collects unique Reel links.
  Reel ids are normalised (`/reel/<id>`, `/reels/<id>`, `/watch/?v=`, `/videos/`),
  de-duplicated, and view counts are read from the tile labels.
- **Preview and bulk selection** – selectable table with caption, views, author,
  id, history status and a direct link, plus *Select all* / *Clear*.
- **Downloading** – yt-dlp downloads the audio stream and FFmpeg extracts MP3 at
  128, 192, 256 or 320 kbps.
- **Live dashboard** – per-Reel progress, speed, ETA, queue metrics and an activity
  log, refreshed every two seconds.
- **Queue control** – per-job and global pause/resume (resume continues the retained
  `.part` file), cancel, retry, retry-all-failed and clear-finished.
- **History** – SQLite database (`data/history.db`) with per-Reel/bitrate upserts and
  CSV export including transcripts.
- **Naming** – `YYYY-MM-DD - Author - Caption or transcript excerpt`, sanitised for
  Windows, with collision-safe suffixes.
- **Optional local Whisper** – faster-whisper (CPU, int8) transcription, transcript
  based naming and optional `.txt` sidecars. No paid APIs anywhere.
- **Rate limiting and error handling** – minimum delay between downloads, yt-dlp
  sleep intervals, retry counts, friendly error messages for login walls, removed
  Reels, rate limits and timeouts.
- **Settings UI** – output directory with a native Windows folder picker, bitrate,
  parallelism, delays, scroll behaviour, Whisper options and live diagnostics with
  one-click installers for FFmpeg, Playwright Chromium and Whisper.
- **Windows packaging** – `install.bat` (venv, dependencies, Chromium, FFmpeg,
  optional Whisper) and `run.bat` (one-click launcher that installs on first run).

### Notes

- Only public content is accessed. The app never signs in, imports cookies or
  attempts to defeat anti-bot protections; a login gate stops the scan with a clear
  message.
- Facebook serves a limited anonymous grid (around 50 Reels, fewer in headless
  mode), so a scan is a sample of what a signed-out visitor can see.
- Captions are not present in the logged-out Reels grid and are filled from
  yt-dlp metadata after a Reel is downloaded.
