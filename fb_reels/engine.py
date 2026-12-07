"""Threaded download queue with pause, resume, retry and live progress."""

from __future__ import annotations

import shutil
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import chapters, config
from .db import HistoryDB
from .downloader import (
    CanceledError,
    ChaptersFound,
    DownloadFailure,
    DownloadRequest,
    PausedError,
    clear_partials,
    download_audio,
)
from .platforms import canonical_url, item_key, platform_for
from .utils import RateLimiter, write_log

ACTIVE_STATUSES = {"preparing", "downloading", "transcribing", "finalizing"}
PHASE_STATUS = {
    "download": "downloading",
    "convert": "finalizing",
    "transcribe": "transcribing",
    "finalize": "finalizing",
}

STATUS_LABELS = {
    "queued": "Queued",
    "preparing": "Preparing",
    "downloading": "Downloading",
    "transcribing": "Transcribing",
    "finalizing": "Finalising",
    "awaiting_choice": "Needs a choice",
    "done": "Done",
    "failed": "Failed",
    "paused": "Paused",
    "canceled": "Canceled",
}


def _history_quality(format: str, bitrate: int, video_quality: int) -> int:
    """History rows store the audio quality key, or the MP4 height, as the quality key."""
    return int(video_quality if format == "mp4" else bitrate)


def _history_bitrate(snapshot: dict[str, Any]) -> int:
    return _history_quality(
        str(snapshot.get("format") or "mp3"),
        int(snapshot.get("bitrate") or 0),
        int(snapshot.get("video_quality") or 0),
    )


@dataclass
class Job:
    job_id: str
    reel_id: str
    url: str
    platform: str = "facebook"
    author: str = ""
    caption: str = ""
    bitrate: int = 320
    format: str = "mp3"
    chapter_choice: str = ""
    chapter_files: int = 0
    chapters: list[dict[str, Any]] = field(default_factory=list)
    video_quality: int = 720
    status: str = "queued"
    phase: str = ""
    stage: str = "Queued"
    progress: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed: float = 0.0
    eta: int | None = None
    filename: str = ""
    file_path: str = ""
    duration: float = 0.0
    transcript: str = ""
    error: str = ""
    attempts: int = 0
    added_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    pause_flag: threading.Event = field(default_factory=threading.Event, repr=False)
    cancel_flag: threading.Event = field(default_factory=threading.Event, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "reel_id": self.reel_id,
            "platform": self.platform,
            "url": self.url,
            "author": self.author,
            "caption": self.caption,
            "bitrate": self.bitrate,
            "format": self.format,
            "chapter_choice": self.chapter_choice,
            "chapter_files": self.chapter_files,
            "chapters": self.chapters,
            "video_quality": self.video_quality,
            "status": self.status,
            "status_label": STATUS_LABELS.get(self.status, self.status.title()),
            "stage": self.stage,
            "progress": self.progress,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "speed": self.speed,
            "eta": self.eta,
            "filename": self.filename,
            "file_path": self.file_path,
            "duration": self.duration,
            "transcript": self.transcript,
            "error": self.error,
            "attempts": self.attempts,
            "added_at": self.added_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class DownloadEngine:
    """Runs downloads in background worker threads and reports live state."""

    MAX_WORKERS = 4

    def __init__(self, settings: config.Settings, db: HistoryDB) -> None:
        self._settings = settings
        self._db = db
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._pause_all = False
        self._stopping = False
        self._limiter = RateLimiter(settings.request_delay)
        self._logs: deque[tuple[str, str, str]] = deque(maxlen=800)
        self._workers = [
            threading.Thread(target=self._worker_loop, name=f"fb-reels-worker-{i}", daemon=True)
            for i in range(self.MAX_WORKERS)
        ]
        self._started = False

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            for worker in self._workers:
                worker.start()
        self.log("Download engine ready.", "info")

    def apply_settings(self, settings: config.Settings) -> None:
        with self._lock:
            self._settings = settings
        self._limiter.set_interval(settings.request_delay)

    @property
    def settings(self) -> config.Settings:
        return self._settings

    def log(self, message: str, level: str = "info") -> None:
        stamp = time.strftime("%H:%M:%S")
        with self._lock:
            self._logs.append((stamp, level, message))
        write_log(message, level if level in {"info", "warning", "error", "debug"} else "info")

    def log_text(self, limit: int = 200) -> str:
        with self._lock:
            entries = list(self._logs)[-limit:]
        return "\n".join(f"{stamp}  {level.upper():<7} {message}" for stamp, level, message in entries)

    # ---------------------------------------------------------------- queue input

    def add_reels(
        self,
        reels: Iterable[dict[str, Any]],
        *,
        bitrate: int | None = None,
        format: str | None = None,
        video_quality: int | None = None,
        skip_known: bool = True,
    ) -> dict[str, int]:
        # An explicit 0 is the original quality, so only None falls back to the setting.
        bitrate = int(self._settings.bitrate if bitrate is None else bitrate)
        fmt = str(format or getattr(self._settings, "format", "mp3"))
        quality = int(video_quality or getattr(self._settings, "video_quality", 720))
        wanted = _history_quality(fmt, bitrate, quality)
        added = duplicate = known = 0
        with self._cond:
            queued = {
                (item_key(job.platform, job.reel_id), job.format,
                 _history_quality(job.format, job.bitrate, job.video_quality))
                for job in self._jobs.values()
                if job.status not in {"done", "canceled"}
            }
            # History keeps one row per format and quality, so an item already saved at
            # another bitrate or height is a new download rather than a skip.
            done = self._db.completed_qualities(fmt) if skip_known else set()
            for reel in reels:
                reel_id = str(reel.get("reel_id") or "").strip()
                if not reel_id:
                    continue
                platform = str(reel.get("platform") or "facebook")
                media = item_key(platform, reel_id)
                if (media, fmt, wanted) in queued:
                    duplicate += 1
                    continue
                if (media, wanted) in done:
                    known += 1
                    continue
                job = Job(
                    job_id=uuid.uuid4().hex[:8],
                    reel_id=reel_id,
                    url=reel.get("url") or canonical_url(platform, reel_id),
                    platform=platform,
                    author=(reel.get("author") or "").strip(),
                    caption=(reel.get("caption") or "").strip(),
                    bitrate=bitrate,
                    format=fmt,
                    video_quality=quality,
                )
                self._jobs[job.job_id] = job
                self._order.append(job.job_id)
                queued.add((media, fmt, wanted))
                added += 1
            self._cond.notify_all()
        if added:
            quality_text = config.quality_summary(fmt, bitrate, quality)
            self.log(f"Queued {added} {fmt.upper()} item(s) at {quality_text}.", "info")
        if duplicate:
            self.log(f"Skipped {duplicate} item(s) already in the queue.", "info")
        if known:
            self.log(f"Skipped {known} item(s) already downloaded at this quality.", "info")
        return {"added": added, "duplicate": duplicate, "known": known}

    # ------------------------------------------------------------- job controls

    def _get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def pause_job(self, job_id: str) -> None:
        with self._cond:
            job = self._get(job_id)
            if job is None:
                return
            job.pause_flag.set()
            if job.status in {"queued", "preparing"}:
                job.status = "paused"
                job.stage = "Paused"
            self._cond.notify_all()
        self.log(f"Pause requested for Reel {job.reel_id}.", "info")

    def resume_job(self, job_id: str) -> None:
        with self._cond:
            job = self._get(job_id)
            if job is None:
                return
            job.pause_flag.clear()
            job.cancel_flag.clear()
            if job.status == "paused":
                job.status = "queued"
                job.stage = "Queued again - resuming where it stopped"
            self._cond.notify_all()
        self.log(f"Resume requested for Reel {job.reel_id}.", "info")

    def cancel_job(self, job_id: str) -> None:
        with self._cond:
            job = self._get(job_id)
            if job is None:
                return
            job.cancel_flag.set()
            job.pause_flag.set()
            awaiting = job.status == "awaiting_choice"
            if awaiting or job.status in {"queued", "paused", "preparing"}:
                job.status = "canceled"
                job.stage = "Canceled"
                job.finished_at = time.time()
            self._cond.notify_all()
        if awaiting:
            # No worker is running this job, so its downloaded audio must go away here.
            shutil.rmtree(config.WORK_DIR / job.reel_id, ignore_errors=True)
        self.log(f"Cancel requested for Reel {job.reel_id}.", "info")

    def choose_chapters(self, job_id: str, choice: str) -> None:
        """Answer the chapter question for a job that is waiting on it."""
        choice = str(choice or "").strip().lower()
        if choice not in chapters.CHOICES:
            return
        with self._cond:
            job = self._get(job_id)
            if job is None or job.status != "awaiting_choice":
                return
            job.chapter_choice = choice
            job.status = "queued"
            job.stage = (
                "Queued - splitting into chapter files"
                if choice == chapters.CHOICE_SPLIT
                else "Queued - keeping one file"
            )
            self._cond.notify_all()
        self.log(
            f"Reel {job.reel_id}: keeping {chapters.CHOICE_LABELS[choice]}.",
            "info",
        )

    def retry_job(self, job_id: str) -> None:
        with self._cond:
            job = self._get(job_id)
            if job is None:
                return
            job.pause_flag.clear()
            job.cancel_flag.clear()
            job.error = ""
            job.progress = 0.0
            job.downloaded_bytes = 0
            job.total_bytes = 0
            job.speed = 0.0
            job.eta = None
            job.stage = "Queued for retry"
            job.status = "queued"
            job.started_at = None
            job.finished_at = None
            self._cond.notify_all()
        self.log(f"Retry queued for Reel {job.reel_id}.", "info")

    def pause_all(self) -> None:
        with self._cond:
            self._pause_all = True
            for job in self._jobs.values():
                job.pause_flag.set()
                if job.status == "queued":
                    job.status = "paused"
                    job.stage = "Paused"
            self._cond.notify_all()
        self.log("All downloads paused.", "warning")

    def resume_all(self) -> None:
        with self._cond:
            self._pause_all = False
            for job in self._jobs.values():
                job.pause_flag.clear()
                if job.status == "paused":
                    job.status = "queued"
                    job.stage = "Queued again - resuming where it stopped"
            self._cond.notify_all()
        self.log("Downloads resumed.", "info")

    def retry_failed(self) -> int:
        failed = [job.job_id for job in self._jobs.values() if job.status == "failed"]
        for job_id in failed:
            self.retry_job(job_id)
        return len(failed)

    def clear_finished(self) -> int:
        with self._cond:
            removable = [
                job_id
                for job_id, job in self._jobs.items()
                if job.status in {"done", "canceled"}
            ]
            for job_id in removable:
                self._jobs.pop(job_id, None)
            if removable:
                self._order = [jid for jid in self._order if jid in self._jobs]
            self._cond.notify_all()
        return len(removable)

    # ------------------------------------------------------------------- snapshot

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            jobs = [self._jobs[jid].as_dict() for jid in self._order if jid in self._jobs]
            pause_all = self._pause_all
            limit = self._settings.concurrency
            bitrate = self._settings.bitrate
        counts = {status: 0 for status in STATUS_LABELS}
        for job in jobs:
            counts[job["status"]] = counts.get(job["status"], 0) + 1
        active = [job for job in jobs if job["status"] in ACTIVE_STATUSES]
        return {
            "jobs": jobs,
            "pause_all": pause_all,
            "concurrency": limit,
            "bitrate": bitrate,
            "counts": counts,
            "active": len(active),
            "queued": counts.get("queued", 0) + counts.get("paused", 0),
            "done": counts.get("done", 0),
            "failed": counts.get("failed", 0),
            "paused": counts.get("paused", 0),
            "total": len(jobs),
            "speed": sum(float(job["speed"] or 0) for job in active),
            "downloaded_bytes": sum(int(job["downloaded_bytes"] or 0) for job in jobs),
        }

    # -------------------------------------------------------------------- workers

    def _worker_loop(self) -> None:
        while True:
            job = self._claim_job()
            if job is None:
                return
            try:
                self._run_job(job)
            except PausedError:
                self._mark_paused(job)
            except CanceledError:
                self._mark_canceled(job)
            except ChaptersFound as exc:
                self._await_chapters(job, exc.chapters)
            except DownloadFailure as exc:
                self._mark_failed(job, str(exc))
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                self._mark_failed(job, f"Unexpected error: {exc}")
            finally:
                with self._cond:
                    self._cond.notify_all()

    def _claim_job(self) -> Job | None:
        with self._cond:
            while True:
                if self._stopping:
                    return None
                active = sum(1 for job in self._jobs.values() if job.status in ACTIVE_STATUSES)
                limit = max(1, int(self._settings.concurrency))
                if not self._pause_all and active < limit:
                    for job_id in self._order:
                        job = self._jobs.get(job_id)
                        if job is not None and job.status == "queued":
                            job.status = "preparing"
                            job.stage = "Preparing"
                            job.error = ""
                            job.attempts += 1
                            job.started_at = time.time()
                            job.finished_at = None
                            return job
                self._cond.wait(timeout=0.6)

    def _run_job(self, job: Job) -> None:
        settings = self._settings
        self._limiter.wait()
        if job.pause_flag.is_set() or self._pause_all:
            raise PausedError()
        if job.cancel_flag.is_set():
            raise CanceledError()

        quality_text = config.quality_summary(job.format, job.bitrate, job.video_quality)
        self.log(f"Starting {job.platform} item {job.reel_id} ({job.format.upper()} {quality_text}).", "info")
        with self._lock:
            job.status = "downloading"
            job.stage = f"Contacting {platform_for(job.platform).label}"
            job.downloaded_bytes = 0
            job.total_bytes = 0
            job.progress = 0.0

        request = DownloadRequest(
            url=job.url,
            reel_id=job.reel_id,
            bitrate=job.bitrate,
            format=job.format,
            chapter_choice=job.chapter_choice,
            video_quality=job.video_quality,
            workdir=config.WORK_DIR / job.reel_id,
            output_dir=Path(settings.output_path()),
            ffmpeg_path=config.find_ffmpeg(),
            author=job.author,
            caption=job.caption,
            transcribe=settings.transcribe,
            whisper_model=settings.whisper_model,
            whisper_language=settings.whisper_language or None,
            name_from_transcript=settings.name_from_transcript,
            keep_transcript=settings.keep_transcript,
            sleep_interval=max(1.0, float(settings.request_delay)),
        )

        result = download_audio(
            request,
            on_progress=lambda **fields: self._on_progress(job, **fields),
            should_pause=lambda: job.pause_flag.is_set() or self._pause_all,
            should_cancel=lambda: job.cancel_flag.is_set(),
            on_log=self.log,
        )

        with self._lock:
            job.status = "done"
            job.stage = "Done"
            job.progress = 1.0
            job.speed = 0.0
            job.eta = 0
            job.finished_at = time.time()
            job.filename = result["filename"]
            job.file_path = result["file_path"]
            job.duration = result["duration"]
            job.transcript = result["transcript"]
            job.chapter_files = int(result.get("chapter_files") or 0)
            job.error = ""
            if result.get("author"):
                job.author = result["author"]
            if result.get("caption") and not job.caption:
                job.caption = result["caption"]
            snapshot = job.as_dict()

        try:
            self._db.record(
                reel_id=snapshot["reel_id"],
                platform=snapshot["platform"],
                format=snapshot["format"],
                url=snapshot["url"],
                author=snapshot["author"],
                caption=snapshot["caption"],
                filename=snapshot["filename"],
                file_path=snapshot["file_path"],
                bitrate=_history_bitrate(snapshot),
                duration=snapshot["duration"],
                filesize=int(result.get("filesize") or snapshot["downloaded_bytes"] or 0),
                transcript=snapshot["transcript"],
                status="done",
            )
        except Exception as exc:  # noqa: BLE001 - history must not break downloads
            self.log(f"Could not write history for Reel {job.reel_id}: {exc}", "warning")

        shutil.rmtree(config.WORK_DIR / job.reel_id, ignore_errors=True)
        self.log(f"Saved {result['filename']}", "info")

    def _on_progress(self, job: Job, **fields: Any) -> None:
        with self._lock:
            phase = fields.get("phase")
            if phase:
                job.phase = phase
                job.status = PHASE_STATUS.get(phase, job.status)
            if fields.get("stage"):
                job.stage = fields["stage"]
            if fields.get("progress") is not None:
                job.progress = max(0.0, min(1.0, float(fields["progress"])))
            if fields.get("downloaded") is not None:
                job.downloaded_bytes = int(fields["downloaded"] or 0)
            if fields.get("total") is not None:
                job.total_bytes = int(fields["total"] or 0)
            if fields.get("speed") is not None:
                job.speed = float(fields["speed"] or 0)
            if "eta" in fields:
                job.eta = fields["eta"]

    def _await_chapters(self, job: Job, spans: list[dict[str, Any]]) -> None:
        """Park a job whose audio is downloaded until the user picks a chapter layout."""
        with self._lock:
            job.chapters = spans
            job.status = "awaiting_choice"
            job.stage = f"Downloaded - {len(spans)} chapters found"
            job.progress = 0.9
            job.speed = 0.0
            job.eta = None
            job.finished_at = None
        self.log(
            f"Reel {job.reel_id} has {len(spans)} chapters - waiting for one file or one file "
            "per chapter.",
            "warning",
        )

    def _mark_paused(self, job: Job) -> None:
        with self._lock:
            job.status = "paused"
            job.stage = "Paused - press Resume to continue"
            job.speed = 0.0
            job.eta = None
        self.log(f"Paused Reel {job.reel_id}. Partial data kept for resume.", "warning")

    def _mark_canceled(self, job: Job) -> None:
        with self._lock:
            job.status = "canceled"
            job.stage = "Canceled"
            job.speed = 0.0
            job.progress = 0.0
            job.finished_at = time.time()
        shutil.rmtree(config.WORK_DIR / job.reel_id, ignore_errors=True)
        self.log(f"Canceled Reel {job.reel_id}.", "warning")

    def _mark_failed(self, job: Job, error: str) -> None:
        with self._lock:
            job.status = "failed"
            job.stage = "Failed"
            job.error = error
            job.speed = 0.0
            job.eta = None
            job.finished_at = time.time()
            snapshot = job.as_dict()
        self.log(f"Reel {job.reel_id} failed: {error}", "error")
        try:
            self._db.record(
                reel_id=snapshot["reel_id"],
                platform=snapshot["platform"],
                format=snapshot["format"],
                url=snapshot["url"],
                author=snapshot["author"],
                caption=snapshot["caption"],
                bitrate=_history_bitrate(snapshot),
                status="failed",
                error=error,
            )
        except Exception as exc:  # noqa: BLE001
            self.log(f"Could not record the failure in history: {exc}", "warning")
        # Nothing will resume a failed job on its own, so its half-downloaded fragments are
        # dead weight in data/work; a retry starts from freshly resolved links anyway.
        suffix = ".mp4" if job.format == "mp4" else config.audio_suffix(job.bitrate)
        removed = clear_partials(config.WORK_DIR / job.reel_id, suffix)
        if removed:
            self.log(f"Removed {removed} leftover partial file(s) for Reel {job.reel_id}.", "debug")
