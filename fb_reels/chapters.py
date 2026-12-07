"""Chapter detection and per-chapter audio splitting.

A download whose source carries chapters (YouTube videos do) is saved once, then either kept
as one file or cut into one file per chapter. The cut is a stream copy, so the chapter files
hold exactly the audio that was downloaded - no second encode, no quality loss.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable

from .utils import sanitize_filename, unique_path

MIN_CHAPTERS = 2
CHOICE_SINGLE = "single"
CHOICE_SPLIT = "split"
CHOICES = (CHOICE_SINGLE, CHOICE_SPLIT)
CHOICE_LABELS = {CHOICE_SINGLE: "one file", CHOICE_SPLIT: "one file per chapter"}

_CHAPTER_TITLE_MAX = 60
# Chapter files append the chapter title to the item's full name, so they get more room than a
# plain download; the title is the part worth keeping intact.
_CHAPTER_NAME_MAX = 180
LogCB = Callable[[str, str], None]
ProgressCB = Callable[..., None]


def normalize(raw: Any) -> list[dict[str, Any]]:
    """yt-dlp's ``chapters`` as ordered spans.

    Sites sometimes leave ``end_time`` out or repeat it, so a chapter's end falls back to the
    next chapter's start. An end of 0.0 means "to the end of the file", which FFmpeg reads as
    no ``-t`` limit at all.
    """
    spans: list[dict[str, Any]] = []
    for entry in raw or []:
        if not isinstance(entry, dict):
            continue
        try:
            start = float(entry.get("start_time") or 0.0)
            end = float(entry.get("end_time") or 0.0)
        except (TypeError, ValueError):
            continue
        if start < 0:
            continue
        spans.append({"title": str(entry.get("title") or "").strip(), "start": start, "end": end})
    if not spans:
        return []

    spans.sort(key=lambda span: span["start"])
    tiled: list[dict[str, Any]] = []
    for position, span in enumerate(spans):
        start = float(span["start"])
        if position + 1 < len(spans):
            # Chapters tile the media, so a gap between two of them still belongs to the first.
            end = float(spans[position + 1]["start"])
        else:
            end = float(span["end"])
            if end <= start:
                end = 0.0  # 0 = run to the end of the file
        span["end"] = end
        if end == 0.0 or end > start:
            tiled.append(span)

    for position, span in enumerate(tiled, start=1):
        if not span["title"]:
            span["title"] = f"Chapter {position}"
    return tiled


def _ffmpeg_exe(folder: str | None) -> str:
    """The ``ffmpeg`` executable inside the folder ``config.find_ffmpeg`` reports."""
    if folder:
        base = Path(folder)
        for name in ("ffmpeg.exe", "ffmpeg"):
            candidate = base / name
            if candidate.is_file():
                return str(candidate)
    return "ffmpeg"


def split_audio(
    source: Path,
    output_dir: Path,
    base_name: str,
    spans: list[dict[str, Any]],
    ffmpeg_path: str | None,
    *,
    on_log: LogCB | None = None,
    on_progress: ProgressCB | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[Path]:
    """Write one audio file per chapter and return the files that were created.

    The source is never modified. ``base_name`` already carries the date, author and topic, so
    each chapter becomes ``<base_name> - 01 <chapter title><suffix>``.
    """
    log = on_log or (lambda message, level="info": None)
    progress = on_progress or (lambda **fields: None)
    canceled = should_cancel or (lambda: False)

    exe = _ffmpeg_exe(ffmpeg_path)
    suffix = source.suffix or ".mp3"
    output_dir.mkdir(parents=True, exist_ok=True)
    total = len(spans)
    files: list[Path] = []

    for index, span in enumerate(spans, start=1):
        if canceled():
            break
        progress(
            phase="finalize",
            stage=f"Splitting chapter {index} of {total}",
            progress=0.94 + 0.04 * (index - 1) / max(1, total),
        )
        start = float(span["start"])
        end = float(span.get("end") or 0.0)
        title = sanitize_filename(str(span.get("title") or f"Chapter {index}"), _CHAPTER_TITLE_MAX)
        target = unique_path(
            output_dir,
            f"{base_name} - {index:02d} {title}",
            suffix,
            max_length=_CHAPTER_NAME_MAX,
        )

        command = [
            exe,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(source),
        ]
        if end > start:
            command += ["-t", f"{end - start:.3f}"]
        # A stream copy keeps the downloaded encoding exactly as it is.
        command += ["-map", "0:a:0", "-c", "copy", str(target)]

        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=900,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:  # noqa: BLE001 - one bad chapter must not lose the rest
            log(f"Chapter {index} ({title}) could not be split: {exc}", "warning")
            continue

        if proc.returncode == 0 and target.is_file() and target.stat().st_size > 0:
            files.append(target)
            continue

        detail = (proc.stderr or "").strip().splitlines()
        log(
            f"Chapter {index} ({title}) was skipped: "
            + (detail[-1] if detail else "FFmpeg wrote no audio"),
            "warning",
        )
        target.unlink(missing_ok=True)

    if not files:
        raise RuntimeError("FFmpeg could not split this audio into chapter files.")
    log(f"Split into {len(files)} chapter file(s) as {suffix.lstrip('.').upper()}.", "info")
    return files
