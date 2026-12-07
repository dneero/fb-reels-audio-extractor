"""Application configuration, paths and tool discovery."""

from __future__ import annotations

import json
import os
import shutil
import sys
import urllib.request
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_NAME = "Universal Web Media Extractor"
APP_VERSION = "1.6.0"

def _app_root() -> Path:
    """Folder that holds ``data``, ``vendor`` and the bundled tools.

    A PyInstaller build keeps the Python code in a temporary bundle, so the folder next to the
    exe is the root; a source checkout uses the repository root.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_root()
PORTABLE = bool(getattr(sys, "frozen", False))
DATA_DIR = ROOT / "data"
LOG_DIR = DATA_DIR / "logs"
WORK_DIR = DATA_DIR / "work"
MODEL_DIR = DATA_DIR / "models"
CONFIG_PATH = DATA_DIR / "config.json"
DB_PATH = DATA_DIR / "history.db"
VENDOR_DIR = ROOT / "vendor"
FFMPEG_DIR = VENDOR_DIR / "ffmpeg" / "bin"
BUNDLED_BROWSERS = ROOT / "browsers"
LIBRARY_BROWSERS = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "ms-playwright"
)
if BUNDLED_BROWSERS.is_dir():  # portable build ships its own Chromium
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(BUNDLED_BROWSERS))
elif PORTABLE:
    # A frozen Playwright driver looks for browsers inside its own bundle, so point it at the
    # browsers Playwright installed on this machine (or at the folder that is checked below).
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(LIBRARY_BROWSERS))

# Audio quality. MP3 stops at 320 kbps, so the tiers above it are lossless containers, and
# "original" keeps the stream the site serves instead of re-encoding it at all.
BITRATES = (128, 192, 256, 320)
FLAC_QUALITY = 1000  # history key for a lossless FLAC encode (roughly 700-1100 kbps)
WAV_QUALITY = 1411  # 16-bit/44.1 kHz stereo PCM, the bitrate every WAV file has
ORIGINAL_QUALITY = 0  # no re-encode: the downloaded stream is saved as it came
AUDIO_QUALITIES = (*BITRATES, FLAC_QUALITY, WAV_QUALITY, ORIGINAL_QUALITY)
FORMATS = ("mp3", "mp4")
FORMAT_LABELS = {"mp3": "MP3 (audio)", "mp4": "MP4 (video)"}
VIDEO_QUALITIES = (360, 480, 720, 1080, 0)  # 0 = best stream the site serves
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3")

DEFAULT_OUTPUT_DIR = Path.home() / "Music" / APP_NAME


@dataclass
class Settings:
    """User settings, persisted as JSON in ``data/config.json``."""

    # Output
    output_dir: str = str(DEFAULT_OUTPUT_DIR)
    bitrate: int = 320
    format: str = "mp3"
    video_quality: int = 720
    concurrency: int = 2
    request_delay: float = 3.0
    skip_known: bool = True

    # Discovery
    headless: bool = False
    max_scrolls: int = 30
    scroll_delay: float = 2.0

    # Optional local Whisper
    transcribe: bool = False
    whisper_model: str = "base"
    whisper_language: str = ""  # empty = auto detect
    name_from_transcript: bool = True
    keep_transcript: bool = True

    def normalized(self) -> "Settings":
        s = Settings(**asdict(self))
        s.bitrate = int(s.bitrate) if int(s.bitrate) in AUDIO_QUALITIES else 320
        s.format = s.format if s.format in FORMATS else "mp3"
        s.video_quality = (
            int(s.video_quality) if int(s.video_quality) in VIDEO_QUALITIES else 720
        )
        s.concurrency = max(1, min(4, int(s.concurrency)))
        s.request_delay = max(0.0, min(120.0, float(s.request_delay)))
        # Keep inside the slider's own range (5-200, steps of 5): a hand-edited or stale
        # config.json must not hand a widget a value it refuses to render.
        s.max_scrolls = max(5, min(200, int(s.max_scrolls) // 5 * 5))
        s.scroll_delay = max(0.5, min(20.0, float(s.scroll_delay)))
        if s.whisper_model not in WHISPER_MODELS:
            s.whisper_model = "base"
        s.output_dir = str(s.output_dir or DEFAULT_OUTPUT_DIR).strip() or str(DEFAULT_OUTPUT_DIR)
        s.whisper_language = (s.whisper_language or "").strip()
        return s

    def output_path(self) -> Path:
        return Path(os.path.expandvars(os.path.expanduser(self.output_dir)))


def format_label(fmt: str) -> str:
    return FORMAT_LABELS.get(str(fmt or "mp3"), str(fmt).upper())


def quality_label(height: int) -> str:
    return "Best available" if not int(height or 0) else f"{int(height)}p"


def audio_codec(bitrate: int) -> str:
    """Encoder for an audio quality: ``mp3``, ``flac``, ``wav`` or ``copy`` (no re-encode)."""
    value = int(bitrate or 0)
    if value == ORIGINAL_QUALITY:
        return "copy"
    if value == FLAC_QUALITY:
        return "flac"
    if value == WAV_QUALITY:
        return "wav"
    return "mp3"


def audio_suffix(bitrate: int) -> str | None:
    """Extension of an audio quality's output file, or None to keep the site's container."""
    return {"mp3": ".mp3", "flac": ".flac", "wav": ".wav"}.get(audio_codec(bitrate))


def bitrate_label(bitrate: int) -> str:
    """Sidebar label for one audio quality option."""
    value = int(bitrate or 0)
    if value == ORIGINAL_QUALITY:
        return "Original (no re-encode)"
    if value == FLAC_QUALITY:
        return "FLAC (lossless)"
    if value == WAV_QUALITY:
        return "WAV (uncompressed)"
    return f"MP3 · {value} kbps"


def quality_summary(fmt: str, bitrate: int, video_quality: int) -> str:
    """Human label for the chosen output quality ("320 kbps", "FLAC (lossless)", "720p")."""
    if fmt == "mp4":
        return quality_label(video_quality)
    value = int(bitrate or 0)
    if value == ORIGINAL_QUALITY:
        return "Original quality"
    if value == FLAC_QUALITY:
        return "FLAC (lossless)"
    if value == WAV_QUALITY:
        return "WAV (uncompressed)"
    return f"{value} kbps"


def audio_format_name(bitrate: int) -> str:
    """Format column label for an audio row: MP3, FLAC, WAV or ORIGINAL."""
    codec = audio_codec(bitrate)
    return "ORIGINAL" if codec == "copy" else codec.upper()


def ensure_dirs() -> None:
    for path in (DATA_DIR, LOG_DIR, WORK_DIR, MODEL_DIR):
        path.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    ensure_dirs()
    raw: dict = {}
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
    known = {f.name for f in fields(Settings)}
    values = {k: v for k, v in raw.items() if k in known}
    try:
        return Settings(**values).normalized()
    except TypeError:
        return Settings()


def save_settings(settings: Settings) -> None:
    ensure_dirs()
    payload = asdict(settings.normalized())
    CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def find_ffmpeg() -> str | None:
    """Return the folder that contains ffmpeg(.exe), or None when unavailable."""
    candidates = [
        FFMPEG_DIR,
        VENDOR_DIR / "ffmpeg",
        ROOT / "ffmpeg" / "bin",
    ]
    for folder in candidates:
        if (folder / "ffmpeg.exe").exists() or (folder / "ffmpeg").exists():
            return str(folder)
    found = shutil.which("ffmpeg")
    if found:
        return str(Path(found).parent)
    try:  # optional convenience dependency, only used as a last resort
        import imageio_ffmpeg  # type: ignore

        return str(Path(imageio_ffmpeg.get_ffmpeg_exe()).parent)
    except Exception:
        return None


def find_node() -> str | None:
    """JavaScript runtime for yt-dlp's YouTube extraction.

    Playwright already ships Node for its driver, so pointing yt-dlp at that copy needs no
    extra download and nothing to bundle; a Node on PATH is the fallback.
    """
    try:
        import playwright

        candidate = Path(playwright.__file__).resolve().parent / "driver" / "node.exe"
        if candidate.is_file():
            return str(candidate)
    except Exception:  # noqa: BLE001 - Playwright may be absent in a trimmed install
        pass
    return shutil.which("node")


def ffmpeg_version() -> str | None:
    folder = find_ffmpeg()
    if not folder:
        return None
    exe = Path(folder) / "ffmpeg.exe"
    if not exe.exists():
        exe = Path(folder) / "ffmpeg"
    try:
        import subprocess

        out = subprocess.run(
            [str(exe), "-version"],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        first = (out.stdout or "").splitlines()[0] if out.stdout else ""
        return first.strip() or None
    except Exception:
        return None


PYPI_YTDLP = "https://pypi.org/pypi/yt-dlp/json"


def ytdlp_version() -> str | None:
    """Installed yt-dlp version, or None when it is missing.

    Package metadata is read first so a pip upgrade shows up immediately, even in a process
    that already imported the old module.
    """
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("yt-dlp")
        except PackageNotFoundError:
            return None
    except Exception:  # noqa: BLE001 - fall back to the module below
        pass
    try:
        from yt_dlp.version import __version__
    except ImportError:
        return None
    return __version__


def ytdlp_latest(timeout: float = 4.0) -> str | None:
    """Newest yt-dlp release on PyPI, or None when offline."""
    try:
        request = urllib.request.Request(
            PYPI_YTDLP, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return str(json.load(response)["info"]["version"])
    except Exception:  # noqa: BLE001 - offline is normal, the UI says so
        return None


def ytdlp_behind(installed: str | None, latest: str | None) -> bool:
    """True when PyPI has a newer release than the installed one."""
    if not installed or not latest:
        return False
    return _version_parts(installed) < _version_parts(latest)


def _version_parts(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in version.replace("-", ".").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


_SYSTEM_BROWSERS = (
    ("msedge", "Microsoft Edge", ("Microsoft", "Edge", "Application", "msedge.exe")),
    ("chrome", "Google Chrome", ("Google", "Chrome", "Application", "chrome.exe")),
)


def system_browser() -> tuple[str, str] | None:
    """An installed Chromium-family browser Playwright can drive: ``(channel, label)``.

    A portable build can leave Playwright's Chromium out and use the Edge or Chrome already
    on a Windows 11 machine instead of downloading a second copy.
    """
    for channel, label, parts in _SYSTEM_BROWSERS:
        for variable in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            folder = os.environ.get(variable)
            if folder and Path(folder).joinpath(*parts).exists():
                return channel, label
    return None


def playwright_browser_installed() -> bool:
    """Best-effort check for a downloaded Playwright Chromium build."""
    base = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or LIBRARY_BROWSERS)
    try:
        return any(p.name.startswith("chromium-") for p in base.iterdir())
    except OSError:
        return False


def db_path() -> Path:
    return DB_PATH
