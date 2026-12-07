"""Download with yt-dlp: MP3/FLAC/WAV audio or MP4 video, using FFmpeg."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import chapters
from .config import audio_codec, audio_suffix

ProgressCB = Callable[..., None]
LogCB = Callable[[str, str], None]


class PausedError(Exception):
    """Raised from a yt-dlp progress hook when the user pauses a job."""


class CanceledError(Exception):
    """Raised from a yt-dlp progress hook when the user cancels a job."""


class ChaptersFound(Exception):
    """Raised once the audio is on disk to ask: one file, or one file per chapter?

    The download itself is kept in the work folder, so the answer only re-runs the finish
    step instead of fetching the media again.
    """

    def __init__(self, spans: list[dict]) -> None:
        super().__init__(f"{len(spans)} chapters")
        self.chapters = spans


class DownloadFailure(RuntimeError):
    """A download failed for a reason we can explain to the user.

    ``status`` carries the HTTP status yt-dlp hit, when one is known, so callers can decide
    whether a retry is worth it without reading the user-facing message.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class DownloadRequest:
    url: str
    reel_id: str
    bitrate: int
    workdir: Path
    output_dir: Path
    ffmpeg_path: str | None
    format: str = "mp3"
    chapter_choice: str = ""
    video_quality: int = 720
    author: str = ""
    caption: str = ""
    transcribe: bool = False
    whisper_model: str = "base"
    whisper_language: str | None = None
    name_from_transcript: bool = True
    keep_transcript: bool = True
    sleep_interval: float = 1.0
    extra: dict = field(default_factory=dict)

    @property
    def is_video(self) -> bool:
        return (self.format or "mp3").lower() == "mp4"


# yt-dlp warns, in three different ways, that YouTube's player/challenge code did not run.
# None of them stops a download - some formats are simply not offered - so the message is
# reported once, calmly, instead of as an alarming warning with install instructions.
_JS_RUNTIME_NOTE = (
    "YouTube is being read without a JavaScript helper, so a few formats are left out. "
    "Downloads still work; nothing needs installing."
)
_JS_RUNTIME_HINTS = (
    "no supported javascript runtime",
    "challenge solver script",
    "n challenge solving failed",
)


class _YdlLogger:
    """Route yt-dlp messages into the application log."""

    def __init__(self, log: LogCB) -> None:
        self._log = log

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug]"):
            return
        self._log(str(msg), "debug")

    def info(self, msg: str) -> None:
        self._log(str(msg), "info")

    def warning(self, msg: str) -> None:
        text = str(msg)
        if any(hint in text.lower() for hint in _JS_RUNTIME_HINTS):
            self._log(_JS_RUNTIME_NOTE, "info")
            return
        self._log(text, "warning")

    def error(self, msg: str) -> None:
        self._log(str(msg), "error")


def _friendly_error(message: str) -> str:
    text = (message or "").strip()
    lowered = text.lower()
    if "login" in lowered or "logged in" in lowered or "cookies" in lowered:
        return (
            "This site requires a login for this item, so it cannot be downloaded as public content. "
            "This app does not bypass access restrictions."
        )
    if "private" in lowered or "not available" in lowered or "unavailable" in lowered:
        return "This item is no longer public or has been removed."
    if "no video" in lowered:
        return "This post has no video, so there is no audio or video to download."
    if "unsupported url" in lowered or "unable to extract" in lowered:
        return (
            "yt-dlp could not read this link. Update yt-dlp (Settings tab) and try again; "
            "the site may have changed its page structure."
        )
    if "http error 429" in lowered or "too many requests" in lowered:
        return "The site rate-limited the request. Increase the delay in Settings and retry later."
    if "timed out" in lowered or "timeout" in lowered:
        return "The connection timed out. Check your internet connection and retry."
    return text.removeprefix("ERROR: ").strip() or "Download failed for an unknown reason."


_RESTARTABLE_STATUSES = {401, 403, 410}
_STATUS_IN_TEXT = re.compile(r"http error (\d{3})", re.IGNORECASE)


def _partial_paths(workdir: Path, suffix: str | None) -> list[Path]:
    """yt-dlp's leftover state for a paused or failed transfer in this work folder.

    Separate video/audio streams keep format ids in the name (``source.f137.mp4.part``),
    which is why the whole ``source*`` family is inspected rather than one exact name.
    ``suffix`` is None for the original quality, whose container is only known afterwards.
    """
    finished = f"source{suffix}" if suffix else ""
    found: set[Path] = set()
    for path in workdir.glob("source*"):
        name = path.name
        if name == finished:
            continue
        if ".part" in name or ".temp" in name or name.endswith(".ytdl"):
            found.add(path)
    return list(found)


def clear_partials(workdir: Path, suffix: str | None) -> int:
    """Delete yt-dlp's leftover transfer state and report how many files went away."""
    removed = 0
    for path in _partial_paths(workdir, suffix):
        try:
            path.unlink()
        except OSError:
            continue
        removed += 1
    return removed


def _source_file(workdir: Path, suffix: str | None) -> Path | None:
    """The downloaded media in this work folder, or None before it exists.

    With no suffix (the original quality) the site decides the container, so the finished
    ``source*`` file is picked out of the folder instead of being predicted.
    """
    if suffix:
        path = workdir / f"source{suffix}"
        return path if path.is_file() else None
    for path in sorted(workdir.glob("source.*")):
        if path.is_file() and not path.name.endswith((".part", ".ytdl", ".temp")):
            return path
    return None


def _http_status(exc: BaseException) -> int | None:
    """The HTTP status yt-dlp hit, read through the layers that wrap it.

    ``DownloadError`` keeps the original exception in ``exc_info``, extractors keep theirs in
    ``exc_info`` and ``cause``, and only ``HTTPError`` carries the status itself.
    """
    seen: set[int] = set()
    pending: list[object] = [exc]
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        status = getattr(current, "status", None)
        if isinstance(status, int) and 400 <= status <= 599:
            return status
        info = getattr(current, "exc_info", None)
        if isinstance(info, tuple) and len(info) == 3:
            pending.append(info[1])
        for attr in ("cause", "__cause__", "__context__"):
            pending.append(getattr(current, attr, None))
    return None


def _download_failure(exc: BaseException) -> DownloadFailure:
    """Wrap a yt-dlp exception, keeping its HTTP status (from the object, else its message)."""
    status = _http_status(exc)
    if status is None:
        match = _STATUS_IN_TEXT.search(str(exc) or "")
        status = int(match.group(1)) if match else None
    return DownloadFailure(_friendly_error(str(exc)), status=status)


def _duration(info: dict) -> float:
    try:
        return float(info.get("duration") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def download_audio(
    req: DownloadRequest,
    *,
    on_progress: ProgressCB,
    should_pause: Callable[[], bool],
    should_cancel: Callable[[], bool],
    on_log: LogCB,
) -> dict:
    """Download one item as audio or MP4 video, optionally transcribe, and place it in the output dir.

    Audio becomes MP3 at the chosen bitrate, lossless FLAC, uncompressed WAV, or - for the
    original quality - stays in the container the site served it in.
    """
    try:
        import yt_dlp
    except ImportError as exc:  # pragma: no cover - install issue
        raise DownloadFailure("yt-dlp is not installed. Run install.bat to set up the app.") from exc

    if not req.ffmpeg_path:
        raise DownloadFailure(
            "FFmpeg was not found. Run install.bat (or Settings → Install FFmpeg) and try again."
        )

    req.workdir.mkdir(parents=True, exist_ok=True)
    req.output_dir.mkdir(parents=True, exist_ok=True)

    suffix = ".mp4" if req.is_video else audio_suffix(req.bitrate)
    media_path = _source_file(req.workdir, suffix)
    meta_path = req.workdir / "meta.json"
    meta: dict = {}

    if media_path is not None and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        on_log(f"Reusing already downloaded file for reel {req.reel_id}.", "info")
        on_progress(phase="finalize", stage="Finishing up", progress=0.9)
    else:
        # A paused video keeps its .part/.ytdl state, and the site's signed fragment URLs
        # expire while it sits there. Re-extracting resolves fresh links, but yt-dlp would
        # still resume against the old fragment state and fail again, so drop that state and
        # restart the item once from the beginning.
        resuming = bool(_partial_paths(req.workdir, suffix)) if req.is_video else False
        try:
            meta = _download(req, on_progress=on_progress, should_pause=should_pause,
                             should_cancel=should_cancel, on_log=on_log)
        except DownloadFailure as exc:
            stale = _partial_paths(req.workdir, suffix) if req.is_video else []
            if not stale or exc.status not in _RESTARTABLE_STATUSES:
                raise
            if resuming:
                reason = "The paused video's fragment links had expired"
            else:
                reason = "The site rejected this video partway through the transfer"
            on_log(
                f"{reason} (HTTP {exc.status}). Restarting this item once with freshly "
                "resolved links.",
                "warning",
            )
            clear_partials(req.workdir, suffix)
            on_progress(
                phase="download",
                stage="Restarting with fresh links",
                progress=0.02,
                speed=0,
                eta=None,
            )
            meta = _download(req, on_progress=on_progress, should_pause=should_pause,
                             should_cancel=should_cancel, on_log=on_log)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        # The original quality keeps whatever container the site served, so the file can
        # only be named once the transfer has finished.
        media_path = _source_file(req.workdir, suffix)

    if media_path is None:
        leftovers = sorted(p.name for p in req.workdir.iterdir() if p.is_file())
        label = (suffix or "audio").lstrip(".").upper()
        raise DownloadFailure(
            f"FFmpeg did not produce the {label} file. Details: "
            + (", ".join(leftovers) or "no files")
        )

    # Audio can also arrive in the site's own container (.m4a, .webm, .opus).
    out_suffix = media_path.suffix.lower() or ".bin"

    if should_cancel():
        raise CanceledError()
    if should_pause():
        raise PausedError()

    # Chapters are only a question for audio: one file, or one file per chapter. The answer is
    # remembered on the job, so a retry after a failed split does not ask again. MP4 downloads
    # keep their single merged file.
    spans = chapters.normalize(meta.get("chapters"))
    split_chapters = False
    if len(spans) >= chapters.MIN_CHAPTERS and not req.is_video:
        choice = str(req.chapter_choice or "").strip().lower()
        if choice not in chapters.CHOICES:
            raise ChaptersFound(spans)
        split_chapters = choice == chapters.CHOICE_SPLIT

    # ---------------------------------------------------------------- transcript
    transcript = ""
    if req.transcribe:
        from . import transcriber

        if not transcriber.is_available():
            on_log("Whisper is not installed - skipping transcription for this Reel.", "warning")
        else:
            on_progress(
                phase="transcribe",
                stage=f"Transcribing locally with Whisper ({req.whisper_model})",
                progress=0.92,
                downloaded=media_path.stat().st_size,
                total=media_path.stat().st_size,
            )
            try:
                result = transcriber.transcribe(
                    media_path,
                    model_size=req.whisper_model,
                    language=req.whisper_language,
                    on_log=on_log,
                )
                transcript = result.get("text", "")
                on_log(f"Transcribed {len(transcript)} characters.", "info")
            except Exception as exc:  # transcription is optional – never fail the download
                on_log(f"Transcription failed, keeping the audio anyway: {exc}", "warning")

    if should_cancel():
        raise CanceledError()

    # --------------------------------------------------------------- intelligent name
    from .naming import build_filename
    from .utils import unique_path

    base_name = build_filename(
        author=req.author or meta.get("uploader", ""),
        caption=req.caption or meta.get("title", ""),
        transcript=transcript,
        reel_id=req.reel_id,
        upload_date=meta.get("upload_date"),
        use_transcript=req.name_from_transcript,
    )
    chapter_count = 0
    if split_chapters:
        try:
            chapter_files = chapters.split_audio(
                media_path,
                req.output_dir,
                base_name,
                spans,
                req.ffmpeg_path,
                on_log=on_log,
                on_progress=on_progress,
                should_cancel=should_cancel,
            )
        except RuntimeError as exc:
            raise DownloadFailure(str(exc)) from exc
        if should_cancel():
            raise CanceledError()
        chapter_count = len(chapter_files)
        final_path = chapter_files[0]
        file_name = f"{base_name} - {chapter_count} chapter files"
        size = sum(path.stat().st_size for path in chapter_files if path.is_file())
        transcript_target = unique_path(req.output_dir, base_name, ".txt")
        stage = f"Saved {chapter_count} chapter files"
    else:
        on_progress(phase="finalize", stage=f"Writing {out_suffix.lstrip('.').upper()}", progress=0.98)
        final_path = unique_path(req.output_dir, base_name, out_suffix)
        shutil.move(str(media_path), str(final_path))
        file_name = final_path.name
        try:
            size = final_path.stat().st_size
        except OSError:
            size = 0
        transcript_target = final_path.with_suffix(".txt")
        stage = "Done"

    # One transcript covers the whole item, so a split item writes it once beside its chapters.
    if req.keep_transcript and transcript:
        try:
            transcript_target.write_text(transcript, encoding="utf-8")
        except OSError as exc:
            on_log(f"Could not write the transcript file: {exc}", "warning")

    on_progress(phase="finalize", stage=stage, progress=1.0, downloaded=size, total=size, speed=0)
    return {
        "file_path": str(final_path),
        "filename": file_name,
        "duration": _duration(meta),
        "filesize": size,
        "format": req.format,
        "transcript": transcript,
        "author": req.author or meta.get("uploader", ""),
        "caption": req.caption or meta.get("title", ""),
        "chapter_files": chapter_count,
    }


def _download(
    req: DownloadRequest,
    *,
    on_progress: ProgressCB,
    should_pause: Callable[[], bool],
    should_cancel: Callable[[], bool],
    on_log: LogCB,
) -> dict:
    import yt_dlp

    sleep_interval = max(0.0, float(req.sleep_interval or 0))
    if req.is_video:
        height = int(req.video_quality or 0)
        limit = f"[height<={height}]" if height else ""
        selector = (
            f"bv*{limit}[ext=mp4]+ba[ext=m4a]/b{limit}[ext=mp4]/"
            f"bv*{limit}+ba/b{limit}/b"
        )
        postprocessors: list[dict] = []
        finish_stage = "Merging MP4 with FFmpeg"
    else:
        codec = audio_codec(req.bitrate)
        selector = "bestaudio/best"
        if codec == "copy":
            # Original quality: keep the bytes the site serves, container and all.
            postprocessors = []
            finish_stage = "Saving the original audio stream"
        else:
            extract = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
            if codec == "mp3":  # FLAC and WAV are lossless, so they take no bitrate
                extract["preferredquality"] = str(int(req.bitrate))
            postprocessors = [extract]
            finish_stage = f"Encoding {codec.upper()} with FFmpeg"

    def hook(status: dict) -> None:
        # Raising from the hook aborts the transfer cleanly and keeps the .part file,
        # so resuming continues where it stopped instead of starting over.
        if should_cancel():
            raise CanceledError()
        if should_pause():
            raise PausedError()
        state = status.get("status")
        if state == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            downloaded = status.get("downloaded_bytes") or 0
            fraction = (downloaded / total) if total else 0.0
            on_progress(
                phase="download",
                stage="Downloading video" if req.is_video else "Downloading audio",
                progress=0.04 + 0.84 * min(max(fraction, 0.0), 1.0),
                downloaded=int(downloaded or 0),
                total=int(total or 0),
                speed=float(status.get("speed") or 0.0),
                eta=status.get("eta"),
            )
        elif state == "finished":
            size = int(status.get("downloaded_bytes") or 0)
            on_progress(
                phase="convert",
                stage=finish_stage,
                progress=0.9,
                downloaded=size,
                total=size,
                speed=0,
                eta=None,
            )
    options = {
        "format": selector,
        "merge_output_format": "mp4",
        "outtmpl": str(req.workdir / "source.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "no_color": True,
        "overwrites": True,
        "continuedl": True,
        "windowsfilenames": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 3,
        "ffmpeg_location": req.ffmpeg_path,
        "postprocessors": postprocessors,
        "progress_hooks": [hook],
        "logger": _YdlLogger(on_log),
        # Inter-item rate limiting lives in the engine's RateLimiter. Sleeping between every
        # fragment request here throttled long videos to a crawl, so fragments run in parallel
        # instead; a single short pause before each item keeps the polite behaviour.
        "sleep_interval": min(sleep_interval, 1.0),
        "concurrent_fragment_downloads": 8,
    }

    on_progress(phase="download", stage="Contacting the site", progress=0.02, speed=0, eta=None)

    info: dict = {}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(req.url, download=True) or {}
            if isinstance(info, dict) and info.get("entries"):
                entries = list(info.get("entries") or [])
                info = entries[0] if entries else info
    except (PausedError, CanceledError):
        raise
    except yt_dlp.utils.DownloadError as exc:
        raise _download_failure(exc) from exc
    except Exception as exc:  # noqa: BLE001 - surfaced to the dashboard
        raise _download_failure(exc) from exc

    if should_cancel():
        raise CanceledError()

    return {
        "title": info.get("title") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "description": (info.get("description") or "")[:2000],
        "duration": _duration(info),
        "upload_date": info.get("upload_date") or "",
        "webpage_url": info.get("webpage_url") or req.url,
        "thumbnail": info.get("thumbnail") or "",
        "id": str(info.get("id") or req.reel_id),
        # Kept in meta.json so a reused download still knows its chapters after a restart.
        "chapters": info.get("chapters") or [],
    }
