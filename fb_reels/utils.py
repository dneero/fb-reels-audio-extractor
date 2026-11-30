"""Small shared helpers: URLs, filenames, rate limiting, formatting."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlparse

FACEBOOK_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.com", "www.fb.com"}
_REEL_PATH_RE = re.compile(r"/(?:reel|reels)/(\d+)")
_WATCH_RE = re.compile(r"[?&]v=(\d+)")
_VIDEO_PATH_RE = re.compile(r"/videos/(?:[^/]+/)?(\d+)")
_RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {
    f"lpt{i}" for i in range(1, 10)
}
_LOG_LOCK = threading.Lock()
_LOGGER: logging.Logger | None = None


# --------------------------------------------------------------------------- URLs


def _host_ok(host: str) -> bool:
    host = (host or "").lower().split(":")[0]
    return host in FACEBOOK_HOSTS or host.endswith(".facebook.com")


def reel_id_from_url(url: str) -> str | None:
    """Extract the numeric Reel/Video id from any Facebook URL form."""
    if not url:
        return None
    for pattern in (_REEL_PATH_RE, _VIDEO_PATH_RE, _WATCH_RE):
        match = pattern.search(url)
        if match:
            return match.group(1)
    return None


def canonical_reel_url(reel_id: str) -> str:
    return f"https://www.facebook.com/reel/{reel_id}"


def parse_profile_url(url: str) -> tuple[str, str]:
    """Validate a public profile/page URL.

    Returns ``(clean_url, slug)`` where slug is the path segment used to build
    the Reels tab URL. Raises ``ValueError`` with a user-friendly message.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Enter a public Facebook profile or page URL.")
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    if not _host_ok(parsed.netloc):
        raise ValueError("That does not look like a Facebook URL. Example: https://www.facebook.com/somepage")

    segments = [s for s in parsed.path.split("/") if s]
    if not segments:
        raise ValueError("Use a profile or page URL, for example https://www.facebook.com/somepage")

    # Reject direct reel / video URLs – discovery works from a profile or page.
    if segments[0].lower() in {"reel", "reels", "watch", "video", "videos", "stories", "story"}:
        raise ValueError("That is a single Reel link. Paste the profile or page URL instead.")

    slug = segments[0]
    if slug.lower() in {"login", "checkpoint", "privacy", "policies", "help", "settings", "home.php"}:
        raise ValueError("That Facebook URL is not a public profile or page.")
    if slug.lower() == "profile.php":
        raise ValueError(
            "Numeric profile.php links are not supported. Open the page in a browser and copy its "
            "vanity URL (facebook.com/<name>) instead."
        )

    clean = f"https://www.facebook.com/{slug}"
    return clean, slug


def reels_tab_url(clean_profile_url: str) -> str:
    return clean_profile_url.rstrip("/") + "/reels/"


# ----------------------------------------------------------------------- filenames


def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Make a string safe for Windows file names."""
    text = (name or "").strip()
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if not text:
        text = "untitled"
    if text.split(".")[0].lower() in _RESERVED_NAMES:
        text = f"_{text}"
    if len(text) > max_length:
        text = text[:max_length].rstrip(" .")
    return text or "untitled"


def unique_path(directory: Path, base_name: str, suffix: str = ".mp3") -> Path:
    """Return a non-colliding path inside ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(base_name)
    candidate = directory / f"{safe}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{safe} ({counter}){suffix}"
        counter += 1
        if counter > 9999:
            break
    return candidate


# ---------------------------------------------------------------------- formatting


def human_bytes(value: float | int | None) -> str:
    if not value:
        return "—"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def human_duration(seconds: float | int | None) -> str:
    if not seconds or seconds < 0:
        return "—"
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def human_count(value: float | int | None) -> str:
    """Format a view-count-like number as 1.2M / 168K."""
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        number = 0
    if number <= 0:
        return "—"
    if number >= 1_000_000_000:
        return f"{number / 1_000_000_000:.1f}B"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M"
    if number >= 1_000:
        return f"{number / 1_000:.1f}K"
    return str(number)


def human_speed(bytes_per_second: float | None) -> str:
    if not bytes_per_second:
        return "—"
    return f"{human_bytes(bytes_per_second)}/s"


# --------------------------------------------------------------------- rate limits


class RateLimiter:
    """Enforces a minimum interval between network operations (thread-safe)."""

    def __init__(self, interval: float) -> None:
        self._interval = max(0.0, float(interval))
        self._last = 0.0
        self._lock = threading.Lock()

    def set_interval(self, interval: float) -> None:
        with self._lock:
            self._interval = max(0.0, float(interval))

    @property
    def interval(self) -> float:
        return self._interval

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            gap = self._interval - (now - self._last)
            if gap > 0:
                time.sleep(gap)
            self._last = time.monotonic()


# ------------------------------------------------------------------------- logging


def get_logger() -> logging.Logger:
    global _LOGGER
    with _LOG_LOCK:
        if _LOGGER is not None:
            return _LOGGER
        from . import config

        config.ensure_dirs()
        logger = logging.getLogger("fb_reels")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = RotatingFileHandler(
                config.LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            logger.addHandler(handler)
        _LOGGER = logger
        return logger


def write_log(message: str, level: str = "info") -> None:
    logger = get_logger()
    getattr(logger, level if level in {"debug", "info", "warning", "error"} else "info")(message)


def open_in_explorer(path: str | Path) -> None:
    target = Path(os.path.expandvars(os.path.expanduser(str(path))))
    if not target.exists() and not target.suffix:
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    if os.name == "nt":
        os.startfile(str(target))  # noqa: S606 - local desktop app
    else:
        import subprocess

        subprocess.Popen(["xdg-open", str(target)])
