"""Entry point for the portable Windows build.

The packaged executable starts the same Streamlit dashboard on a loopback port, without a
Python install, a virtual environment or a PowerShell step. Everything it needs - FFmpeg,
Chromium and yt-dlp - sits in the folder next to the exe, and so do ``data`` (settings,
history, logs) and the downloaded media.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

TITLE = "Universal Web Media Extractor"


def _base_dir() -> Path:
    """The folder the portable build lives in (the exe's folder, or the checkout)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _app_script(base: Path) -> Path:
    """Locate app.py: beside the launcher when frozen, otherwise in the checkout."""
    for candidate in (Path(getattr(sys, "_MEIPASS", base)) / "app.py", base / "app.py"):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("app.py is missing from this build")


def _pick_port(preferred: int | None) -> int:
    """Bind a loopback port, preferring 8501 so the URL is the same as in the docs."""
    candidates = [preferred] if preferred else []
    candidates += list(range(8501, 8511))
    for port in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _open_browser_when_ready(port: int) -> None:
    """Open the default browser once the server answers, without polling forever."""
    deadline = time.time() + 90
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                webbrowser.open(f"http://127.0.0.1:{port}")
                return
        time.sleep(0.25)


def _check(base: Path) -> int:
    """Print what the frozen build found and prove the browser stack launches."""
    from fb_reels import config as cfg

    print(f"{cfg.APP_NAME} {cfg.APP_VERSION}")
    print(f"frozen: {cfg.PORTABLE}  root: {cfg.ROOT}")
    print(f"ffmpeg: {cfg.find_ffmpeg()}")
    print(f"playwright chromium: {cfg.playwright_browser_installed()}")
    print(f"browsers path: {os.environ.get('PLAYWRIGHT_BROWSERS_PATH')}")
    print(f"bundled browsers: {cfg.BUNDLED_BROWSERS.is_dir()} ({cfg.BUNDLED_BROWSERS})")
    print(f"system browser: {cfg.system_browser()}")
    print(f"yt-dlp: {cfg.ytdlp_version()}")
    print(f"javascript runtime: {cfg.find_node() or 'none (YouTube offers fewer formats)'}")
    try:
        from yt_dlp import YoutubeDL
        from yt_dlp.extractor import gen_extractor_classes

        extractors = len(gen_extractor_classes())
        YoutubeDL({"format": "bestaudio/best", "quiet": True})
        print(f"yt-dlp extractors: {extractors}")
    except Exception as exc:  # noqa: BLE001 - this is the check
        print(f"yt-dlp: FAILED - {type(exc).__name__}: {exc}")
        return 1

    channel = None if cfg.playwright_browser_installed() else (cfg.system_browser() or (None,))[0]
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            if channel is None:
                print(f"chromium executable: {pw.chromium.executable_path}")
            browser = pw.chromium.launch(headless=True, channel=channel)
            print(f"browser launch: ok ({browser.version}, channel={channel or 'playwright'})")
            browser.close()
    except Exception as exc:  # noqa: BLE001 - this is the check
        print(f"browser launch: FAILED - {type(exc).__name__}: {exc}")
        return 1
    return 0


def _fatal(message: str) -> None:
    """Say why the app could not start, even when no console is attached."""
    try:
        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
    except Exception:  # noqa: BLE001 - best effort on non-Windows hosts
        print(message, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=TITLE, description="Portable launcher")
    parser.add_argument("--port", type=int, default=None, help="preferred loopback port")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    parser.add_argument(
        "--check", action="store_true", help="print diagnostics, test the browser, and exit"
    )
    args = parser.parse_args(argv)

    base = _base_dir()
    os.chdir(base)  # data/, vendor/ and the output folder resolve next to the exe
    os.environ["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
    os.environ["STREAMLIT_SERVER_HEADLESS"] = "true"

    try:
        ctypes.windll.kernel32.SetConsoleTitleW(TITLE)
    except Exception:  # noqa: BLE001 - console is optional
        pass

    if args.check:
        return _check(base)

    try:
        from streamlit.web import bootstrap

        from fb_reels import config as cfg

        script = _app_script(base)
        port = _pick_port(args.port)
        options = {
            "server.address": "127.0.0.1",
            "server.port": port,
            "server.headless": True,
            "server.fileWatcherType": "none",
            "browser.gatherUsageStats": False,
            "global.developmentMode": False,
        }
        bootstrap.load_config_options(flag_options=options)
        if not args.no_browser:
            threading.Thread(
                target=_open_browser_when_ready, args=(port,), daemon=True
            ).start()
        print(f"{cfg.APP_NAME} {cfg.APP_VERSION} - http://127.0.0.1:{port}")
        print("Keep this window open while you use the app. Close it to stop the app.")
        bootstrap.run(str(script), is_hello=False, args=[], flag_options=options)
    except Exception as exc:  # noqa: BLE001 - shown in a dialog, not a silent exit
        import traceback

        traceback.print_exc()
        _fatal(
            "Universal Web Media Extractor could not start.\n\n"
            f"{type(exc).__name__}: {exc}\n\n"
            "Start it from a terminal (Universal Web Media Extractor.exe) to see the full error."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
