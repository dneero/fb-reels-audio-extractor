"""Intelligent file naming from captions and local Whisper transcripts."""

from __future__ import annotations

import re
from datetime import date

from .utils import sanitize_filename

_URL_RE = re.compile(r"https?://\S+")
_TAG_RE = re.compile(r"[#@]\S+")
_SPACE_RE = re.compile(r"\s+")
_NON_WORD_RE = re.compile(r"[^\w\s\-.,()'&+]", re.UNICODE)
_FILLER = {"reel", "reels", "video", "watch", "facebook", "fb", "see more", "play"}


def clean_text(text: str) -> str:
    """Strip URLs, hashtags/handles and emoji from a caption or transcript."""
    value = _URL_RE.sub(" ", text or "")
    value = _TAG_RE.sub(" ", value)
    value = _NON_WORD_RE.sub("", value)
    return _SPACE_RE.sub(" ", value).strip()


def _is_useful(text: str) -> bool:
    stripped = clean_text(text)
    if len(stripped) < 3:
        return False
    if stripped.lower() in _FILLER:
        return False
    if re.fullmatch(r"[\d\s.,:%]+", stripped):
        return False
    return True


def _excerpt(text: str, max_words: int = 9, max_chars: int = 60) -> str:
    cleaned = clean_text(text)
    words = cleaned.split()
    snippet = " ".join(words[:max_words])
    if len(snippet) > max_chars:
        snippet = snippet[:max_chars].rstrip(" ,.-")
    return snippet


def _date_prefix(upload_date: str | None) -> str:
    """``upload_date`` is yt-dlp's YYYYMMDD format when available."""
    if upload_date and re.fullmatch(r"\d{8}", upload_date):
        return f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:]}"
    return date.today().isoformat()


def build_filename(
    *,
    author: str,
    caption: str,
    transcript: str,
    reel_id: str,
    upload_date: str | None = None,
    use_transcript: bool = True,
    max_length: int = 110,
) -> str:
    """Build ``YYYY-MM-DD - Author - Topic`` from caption, transcript or Reel id."""
    parts: list[str] = [_date_prefix(upload_date)]

    author_slug = _excerpt(author, max_words=4, max_chars=28)
    if author_slug:
        parts.append(author_slug)

    topic = ""
    if _is_useful(caption):
        topic = _excerpt(caption)
    elif use_transcript and _is_useful(transcript):
        topic = _excerpt(transcript)
    elif _is_useful(transcript):
        topic = _excerpt(transcript)
    if not topic:
        topic = f"Reel {reel_id}"

    parts.append(topic)
    name = " - ".join(part for part in parts if part)
    return sanitize_filename(name, max_length=max_length)
