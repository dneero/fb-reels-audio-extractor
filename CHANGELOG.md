# Changelog

All notable changes to Universal Web Media Extractor are documented in this file.
This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.6.0] - 2026-12-07

A Material Design dashboard, chapter splitting for long videos, and discovery that reads the pasted URL.

### Changed

- **Material Design UI** – the dashboard now uses Google's Material 3 palette, typography,
  surfaces and shapes: Roboto-first text, tonal metric cards, elevated content cards, pill
  buttons and an understated sidebar. The palette lives in `.streamlit/config.toml` (also copied
  into the portable build) and the component styling in `app.py`.
- **Material icons** – emoji glyphs are replaced by Google Material Symbols throughout the
  dashboard: sidebar and page heading, every action button, row actions, diagnostics, toasts,
  notices and the chapter dialog. The icon font ships with Streamlit, so nothing is downloaded.
- **10px button radius** – filled, outlined and text buttons all use the same 10px corner radius
  (theme `buttonRadius` plus the component CSS), and the tab bar matches it.
- **Settings fits its labels** – checkbox labels wrap instead of ellipsising, the headless
  toggle and the four install/update buttons each get room for their full text, and the FFmpeg
  diagnostic shows its version number instead of the whole banner wrapped into code chips.
- **Isolated tabs** – Discover, Downloads, History and Settings are Material tabs that render
  only the selected panel, instead of `st.tabs` building all four on every rerun. The open tab
  is a filled purple tab with white text, and its content sits on a light lavender panel. No tab
  can run another tab's code, share its widgets or leak state into it; the chapter popup keeps
  working on every tab through a small watcher outside the bar.

### Added

- **Platform and mode detected from the URL** – pasting a link into the URL field now picks the
  matching platform (Facebook, YouTube, Instagram) and whether it is a single item or a whole
  page/channel, so a scan needs no selector work. Both selectors remain manual overrides — a
  choice made after pasting is kept until a different link is entered — and a caption states
  what was detected. A link that matches nothing shows a warning under the field, so a
  platform mismatch is visible before the button is pressed.
- **Chapter detection** – a downloaded audio item whose source has chapters (YouTube videos do)
  stops once the audio is on disk and asks in a popup dialog - with the same two buttons on the
  job's card when the popup is dismissed - whether to keep it as one file or save one file per
  chapter. Chapter files are cut from the downloaded audio with a stream copy,
  so nothing is re-encoded, and are named `<date> - <author> - <topic> - 01 <chapter title>`.
  The downloaded audio is reused for the cut, so the answer never downloads the item twice; a
  transcript sidecar is written once for the whole item. MP4 downloads are unchanged.

## [1.5.1] - 2026-12-07

A sortable Downloads list that keeps the newest finished job on top.

### Changed

- **Downloads order** – finished jobs are listed newest first, so the Reel that just finished is
  at the top instead of the bottom of the list. Running and queued jobs still come first, in queue
  order.
- **Downloads sorting** – a *Sort by* selector orders the finished jobs by latest (default),
  largest size, longest media, media type (MP3, MP4, FLAC, WAV, Original) or source platform.

## [1.5.0] - 2026-12-02

Higher-quality audio than MP3 allows, and an option that leaves the source untouched.

### Added

- **FLAC and WAV audio** – the sidebar's audio selector no longer stops at 320 kbps. MP3 itself
  cannot go above 320, so the new tiers use a lossless encoder instead: *FLAC (lossless)* lands
  around 700-1100 kbps and *WAV (uncompressed)* is 16-bit/44.1 kHz stereo PCM at 1,411 kbps.
- **Original quality** – the stream the site serves is saved exactly as it arrived, container and
  all (usually `.m4a`), with no re-encode, so nothing is lost to a transcode. If the site only
  offers a low-bitrate audio track, that is what lands in the file.
- **Download timestamps** – every completed job in Downloads shows when it started, when it ended,
  the date and how long it took, next to the saved path.

### Changed

- **Audio selector** – renamed *Audio quality*, with MP3 (128 / 192 / 256 / 320 kbps), FLAC, WAV
  and Original listed together. History keeps the tiers apart through the existing per-quality
  key, so switching quality still downloads an item again instead of skipping it, and the History
  *Format* column names the real container (MP3, FLAC, WAV or ORIGINAL) rather than always MP3.
- **Queue** – a quality of 0 (Original) now means the original stream rather than falling back to
  the saved bitrate.
- **Add to queue** – the button is larger and green, and a successful add switches to the
  Downloads tab so the new job and its progress are visible straight away.

## [1.4.2] - 2026-12-01

Portable Windows builds, a folder picker that cannot freeze the page, and quality-aware skips.

### Added

- **Portable Windows build** – `build_portable.bat` freezes the app into
  `dist\Universal Web Media Extractor Portable`, a folder with the exe, Python runtime and FFmpeg
  that runs on any Windows 11 machine without installing anything. Settings, history and logs stay
  in `data\` beside the exe, so the folder can be copied to a USB stick. Discovery uses the
  Microsoft Edge already on the machine, and `-WithChromium` bundles Playwright's Chromium for
  machines without it.

### Changed

- **YouTube JavaScript runtime warning** – yt-dlp's three warnings about a missing JavaScript
  runtime are now one calm log note explaining that downloads still work and nothing needs
  installing. No runtime is bundled: Node already ships with Playwright, and the extra formats a
  runtime unlocks also need a solver script yt-dlp fetches on demand, so the size cost would not
  buy anything.

### Fixed

- **Browse for output folder no longer hangs the page** – the chooser is an in-page dialog
  now. The old native Windows dialog ran synchronously inside the Streamlit script, so the
  browser stopped answering (and looked crashed) until it was closed, and every extra click left
  another hidden dialog behind.
- **Folder chooser opens only on Browse, and hides dotfolders** – closing it with Escape, the
  close button or a click outside no longer brings it back on the next rerun, and names such as
  `.cache`, `.config` or `.cargo` are left out of the listing.
- **Skip already downloaded** – the check now compares the requested format and bitrate (or
  MP4 quality) with the history row, so asking for a higher bitrate no longer skips an item that
  is only present at a lower one.
- **Out-of-range settings file** – `max_scrolls` is clamped to the Settings slider's 5-200 range
  on load, so a hand-edited or stale `data\config.json` no longer makes the app fail to render.

## [1.4.1] - 2026-12-01

Resume decisions no longer depend on error wording, and yt-dlp updates from Settings.

### Added

- **One-click yt-dlp update** – Settings shows the installed yt-dlp version beside the latest
  release on PyPI, flags when one is newer, and has an **Update yt-dlp** button that runs the
  pip upgrade. Extractor drift is the usual reason a link that worked last week starts failing.

### Changed

- The paused-video recovery now triggers on the HTTP status behind the failure (401, 403 or
  410) instead of matching the user-facing error text, so rewording the user-facing messages can no
  longer disable it, and the log only blames expired links when the job really was a resume.

### Fixed

- Failed downloads delete their leftover `.part`/`.ytdl` fragments, so `data\work` no longer
  keeps dead transfer state for jobs that will not resume on their own.

## [1.4.0] - 2026-11-30

Instagram joins the platform selector, and a resumed video recovers instead of failing.

### Added

- **Instagram support** – the Platform selector now offers Instagram alongside Facebook and
  YouTube. Single Reel, post and IGTV links (`/reel/`, `/p/`, `/tv/`) go straight to the
  preview, and a profile URL scans its public `/reels/` tab. Downloads use the same MP3/MP4
  pipeline and history keys. Instagram gates most profiles for signed-out visitors; the scan
  stops with a clear message instead of signing in, as for Facebook.

### Changed

- Download errors and the "Contacting …" job stage no longer name Facebook specifically, so
  the messages are correct for every platform.

### Fixed

- **Resuming a paused MP4** – a paused video kept its partial fragment files, but the site's
  signed fragment links expire while the job sits paused, so resume failed with
  `HTTP 403: Forbidden`. A resume that hits that error now drops the stale partial state and
  restarts the item once with freshly resolved links. MP3 resumes still continue from the
  same byte, and real errors are not retried.

## [1.3.0] - 2026-11-30

New name, and video downloads are several times faster.

### Changed

- **Renamed to Universal Web Media Extractor** – dashboard title, browser tab, installer,
  launcher window and CSV export name all use the new name. The Python package stays
  `fb_reels` and existing settings and history are untouched; only new installs get the
  default output folder `Music\Universal Web Media Extractor`.
- **Faster video downloads** – yt-dlp no longer sleeps up to 3 seconds before every
  fragment request (that throttle was the main slowdown on long videos); fragments now
  download 8 at a time. The engine's per-item delay still spaces out downloads.

### Performance

- Measured on a 1:28 1080p YouTube video saved at 720p: **38.6 s → 8.1 s** (6.9 s on a
  repeat run) for the same 9.1 MB file.

## [1.2.0] - 2026-11-30

Output formats: MP4 video downloads next to the existing MP3 audio.

### Added

- **Format selector** – the sidebar chooses **MP3 (audio)** or **MP4 (video)** before
  anything is queued. Each format remembers its own quality setting.
- **MP4 quality presets** – 360p, 480p, 720p, 1080p and *Best available*; the video
  bitrate follows the resolution the site serves, and *Best available* keeps the
  highest-bitrate stream.
- **Video downloading** – yt-dlp downloads the best video stream plus audio and FFmpeg
  merges them into one MP4, with the same naming, pause/resume, retry, history and
  optional local Whisper transcription as audio downloads.

### Changed

- History records the output **format**; audio and video count as separate downloads, so
  the same item can be kept as MP3 and as MP4, and *skip already downloaded* applies per
  format. The unique index is now `(platform, reel_id, format, bitrate)` and a migration
  adds the `format` column (existing rows become `mp3`).
- Preview and history tables show the format and the chosen quality (`320 kbps` or
  `720p`), and job cards label each download the same way.
- The MP3 bitrate selector no longer resets when switching formats: both quality controls
  stay mounted, with the inactive one disabled.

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
