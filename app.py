"""Universal Web Media Extractor - local Streamlit dashboard."""

from __future__ import annotations

import queue
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from fb_reels import chapters
from fb_reels import config as cfg
from fb_reels import transcriber
from fb_reels.db import HistoryDB, export_csv
from fb_reels.engine import ACTIVE_STATUSES, DownloadEngine
from fb_reels.naming import clean_text
from fb_reels.platforms import (
    MODE_SINGLE,
    PLATFORM_LABELS,
    collection_targets,
    item_key,
    platform_for,
    platform_from_label,
    single_item,
    url_mode,
)
from fb_reels.utils import (
    human_bytes,
    human_count,
    human_duration,
    human_speed,
    open_in_explorer,
    write_log,
)

# Material Design 3. ``.streamlit/config.toml`` supplies the palette (primary, surfaces, text);
# this styles what a palette cannot reach: typography, the tab bar, cards, buttons and the footer.
_MATERIAL_CSS = """
<style>
:root {
    --md-primary: #6750A4;
    --md-primary-container: #EADDFF;
    --md-surface: #FEF7FF;
    --md-surface-container: #F3EDF7;
    --md-surface-tint: #F3EFFF;
    --md-on-surface: #1D1B20;
    --md-on-surface-variant: #49454F;
    --md-outline: #79747E;
    --md-outline-variant: #CAC4D0;
}
html, body, .stApp, [data-testid="stSidebar"], button, input, textarea,
[data-baseweb="select"], [data-baseweb="input"] {
    font-family: "Roboto", "Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", Arial, sans-serif;
}
[data-testid="stAppViewContainer"] { background: var(--md-surface); }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stDecoration"] { display: none; }
/* Streamlit gives headings their own font, which the theme's body font cannot replace. */
/* Material icon spans keep their own glyph font, so they are excluded from the heading font. */
h1, h2, h3, h4, h5, h6,
[data-testid^="stHeading"] *:not([data-testid="stIconMaterial"]):not(span[role="img"]) {
    font-family: "Roboto", "Segoe UI Variable Display", "Segoe UI", Arial, sans-serif !important;
    font-weight: 500 !important;
    color: var(--md-on-surface);
    letter-spacing: -0.01em;
}
h1 { font-size: 2rem !important; }
h2 { font-size: 1.35rem !important; }
h3 { font-size: 1.15rem !important; }
h4 { font-size: 1.05rem !important; letter-spacing: 0.01em; }
p, li, label { color: var(--md-on-surface-variant); }
button p, button span { color: inherit; }
a { color: var(--md-primary); }
[data-testid="stSidebar"] {
    background: var(--md-surface-container);
    border-right: 1px solid var(--md-outline-variant);
}
[data-testid="stSidebar"] hr { border-color: var(--md-outline-variant); }
/* M3 buttons: filled primary, outlined secondary, text tertiary */
button[kind="primary"], [data-testid="stBaseButton-primary"] {
    background: var(--md-primary); color: #fff; border: none; border-radius: 10px;
    box-shadow: 0 1px 2px rgba(0, 0, 0, .12); font-weight: 500; letter-spacing: .01em;
}
button[kind="secondary"], [data-testid="stBaseButton-secondary"] {
    background: transparent; color: var(--md-primary);
    border: 1px solid var(--md-outline); border-radius: 10px; font-weight: 500;
}
button[kind="secondary"]:hover:not(:disabled) {
    background: rgba(103, 80, 164, .08); border-color: var(--md-primary);
}
button[kind="tertiary"], [data-testid="stBaseButton-tertiary"] {
    background: transparent; border: none; color: var(--md-primary);
    border-radius: 10px; font-weight: 500;
}
/* Main tab bar: Material tabs, with the open one filled */
.st-key-main_tabs { border-bottom: 1px solid var(--md-outline-variant); margin-bottom: 0; }
/* The open tab's content sits on its own light tonal panel, flush under the tab bar. */
.st-key-tab_panel {
    background: var(--md-surface-tint, #F1F1F1);
    border-radius: 0 0 18px 18px; padding: 1.15rem 1.25rem .4rem;
}
.st-key-main_tabs [data-testid="stHorizontalBlock"] { gap: .25rem; }
.st-key-main_tabs button {
    background: transparent !important; border: none !important; box-shadow: none !important;
    border-radius: 10px 10px 0 0 !important; padding: .65rem .9rem !important; min-height: 0 !important;
}
.st-key-main_tabs button p { font-size: .95rem; font-weight: 500; letter-spacing: .015em; }
/* Selected tab: a filled pill, so the open tab is obvious at a glance. */
.st-key-main_tabs button[kind="primary"],
.st-key-main_tabs button[kind="primary"]:hover,
.st-key-main_tabs button[kind="primary"]:focus:not(:active) {
    background: var(--md-primary) !important;
    color: #fff !important;
    /* Rounded at the top only, so the tab sits flush on the divider like a file tab. */
    border-radius: 10px 10px 0 0 !important;
    box-shadow: 0 1px 3px rgba(29, 27, 32, .24) !important;
}
.st-key-main_tabs button[kind="primary"]:hover { background: #7a63b8 !important; }
.st-key-main_tabs button[kind="primary"] p,
.st-key-main_tabs button[kind="primary"] * { color: #fff !important; }
.st-key-main_tabs button[kind="tertiary"] { color: var(--md-on-surface-variant) !important; }
.st-key-main_tabs button[kind="tertiary"]:hover {
    background: rgba(103, 80, 164, .08) !important; color: var(--md-on-surface) !important;
}
/* Cards, metrics, inputs, progress, notices, dialogs */
[data-testid="stVerticalBlockBorderWrapper"] {
    border-radius: 20px; border: 1px solid var(--md-outline-variant);
    background: #fff; box-shadow: 0 1px 2px rgba(0, 0, 0, .05);
}
[data-testid="stMetric"] {
    /* White, so the cards still read as raised on the tinted tab panel. */
    background: #fff; border-radius: 16px; padding: .65rem .85rem;
    box-shadow: 0 1px 2px rgba(29, 27, 32, .06);
}
/* Streamlit keeps checkbox and radio labels on one line and ellipsises them; in a narrow
   column that hides the end of a label, so let them wrap instead. */
[data-testid="stCheckbox"] label p, [data-testid="stRadio"] label p,
[data-testid="stToggle"] label p {
    white-space: normal; overflow: visible; text-overflow: clip;
}
[data-testid="stMetricValue"] {
    font-size: 1.3rem; font-weight: 500; line-height: 1.25; color: var(--md-on-surface);
}
/* Streamlit ellipsises metric values; a wrapped value reads better in a narrow card. */
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {
    white-space: normal; overflow: visible; text-overflow: clip;
}
[data-testid="stMetricLabel"] p { color: var(--md-on-surface-variant); font-size: .8rem; }
[data-baseweb="input"], [data-baseweb="textarea"] { border-radius: 12px; }
[data-baseweb="select"] > div { border-radius: 12px; }
[data-testid="stProgress"] > div > div > div { background: var(--md-primary); }
[data-testid="stAlert"] { border-radius: 16px; }
div[role="dialog"] { border-radius: 28px; }
.app-footer {
    text-align: center; color: var(--md-on-surface-variant); font-size: .8rem; padding: .4rem 0 1rem;
}
</style>
"""

st.set_page_config(
    page_title=cfg.APP_NAME,
    page_icon="🎵",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(_MATERIAL_CSS, unsafe_allow_html=True)
cfg.ensure_dirs()

# --------------------------------------------------------------------------- resources


@st.cache_resource(show_spinner=False)
def get_db() -> HistoryDB:
    return HistoryDB()


@st.cache_resource(show_spinner=False)
def get_engine() -> DownloadEngine:
    engine = DownloadEngine(cfg.load_settings(), get_db())
    engine.start()
    return engine


@st.cache_data(ttl=1800, show_spinner=False)
def latest_ytdlp_version() -> str | None:
    """PyPI is only asked once in a while, never on every rerun."""
    return cfg.ytdlp_latest()


# ------------------------------------------------------------------------ scan thread


class ScanRun:
    """Runs discovery on a background thread so the dashboard can show progress."""

    def __init__(self, platform: str, url: str, settings: cfg.Settings) -> None:
        self.platform = platform
        self.url = url
        self.settings = settings
        self.events: queue.Queue[dict] = queue.Queue()
        self.done = threading.Event()
        self.outcome = None  # ScrapeOutcome
        self.error = ""
        self.started_at = time.time()
        threading.Thread(target=self._work, name="fb-scan", daemon=True).start()

    def _emit(self, stage: str, message: str, found: int) -> None:
        self.events.put({"stage": stage, "message": message, "found": found})

    def _work(self) -> None:
        from fb_reels.scraper import discover

        try:
            self.outcome = discover(
                self.platform,
                self.url,
                headless=self.settings.headless,
                max_scrolls=self.settings.max_scrolls,
                scroll_delay=self.settings.scroll_delay,
                on_event=self._emit,
            )
        except Exception as exc:  # noqa: BLE001 - shown in the UI
            self.error = str(exc)
            write_log(f"Discovery failed for {self.url}: {exc}", "error")
        finally:
            self.done.set()


# ------------------------------------------------------------------------- settings IO


def _seed_widget_defaults(settings: cfg.Settings) -> None:
    ss = st.session_state
    defaults = {
        "set_output_dir": settings.output_dir,
        "set_bitrate": settings.bitrate,
        "set_format": settings.format,
        "set_video_quality": settings.video_quality,
        "set_skip_known": settings.skip_known,
        "set_concurrency": settings.concurrency,
        "set_request_delay": settings.request_delay,
        "set_headless": settings.headless,
        "set_max_scrolls": settings.max_scrolls,
        "set_scroll_delay": settings.scroll_delay,
        "set_transcribe": settings.transcribe,
        "set_whisper_model": settings.whisper_model,
        "set_whisper_language": settings.whisper_language,
        "set_name_from_transcript": settings.name_from_transcript,
        "set_keep_transcript": settings.keep_transcript,
    }
    for key, value in defaults.items():
        if key not in ss:
            ss[key] = value


def _current_settings() -> cfg.Settings:
    ss = st.session_state
    return cfg.Settings(
        output_dir=ss["set_output_dir"],
        bitrate=ss["set_bitrate"],
        format=ss["set_format"],
        video_quality=int(ss["set_video_quality"]),
        skip_known=bool(ss["set_skip_known"]),
        concurrency=int(ss["set_concurrency"]),
        request_delay=float(ss["set_request_delay"]),
        headless=bool(ss["set_headless"]),
        max_scrolls=int(ss["set_max_scrolls"]),
        scroll_delay=float(ss["set_scroll_delay"]),
        transcribe=bool(ss["set_transcribe"]),
        whisper_model=ss["set_whisper_model"],
        whisper_language=ss["set_whisper_language"],
        name_from_transcript=bool(ss["set_name_from_transcript"]),
        keep_transcript=bool(ss["set_keep_transcript"]),
    ).normalized()


def _existing_drives() -> list[str]:
    return [f"{letter}:\\" for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{letter}:\\").exists()]


def _subfolders(folder: Path) -> list[Path]:
    try:
        return sorted(
            (
                entry
                for entry in folder.iterdir()
                if entry.is_dir() and not entry.name.startswith(".")
            ),
            key=lambda p: p.name.lower(),
        )
    except OSError:  # permission denied, removed drive, ...
        return []


@st.dialog("Choose the output folder", width="large")
def folder_picker() -> None:
    """In-app folder browser.

    The previous PowerShell FolderBrowserDialog was modal to this Streamlit script, so the page
    stopped answering while it was open and looked crashed. This browser lives in the page and
    never blocks the server.
    """
    ss = st.session_state
    current = Path(str(ss.get("picker_dir") or "")).expanduser()
    if not current.is_dir():
        current = Path.home()
    ss["picker_dir"] = str(current)
    # Dialog content is a fragment: these reruns redraw the picker only, so the dialog stays
    # open while browsing. Closing it (Escape, backdrop, X) leaves no state behind, so it can
    # never come back on its own - only the Browse button opens it again.

    st.caption(f"`{current}`")
    if st.button(":material/arrow_upward: Up", disabled=current.parent == current):
        ss["picker_dir"] = str(current.parent)
        st.rerun(scope="fragment")

    drives = _existing_drives()
    if drives:
        for column, drive in zip(st.columns(len(drives)), drives):
            if column.button(drive, key=f"picker_drive_{drive}", use_container_width=True):
                ss["picker_dir"] = drive
                st.rerun(scope="fragment")

    children = _subfolders(current)
    listing = st.container(height=240)
    if not children:
        listing.caption("No subfolders here.")
    for child in children:
        if listing.button(child.name, key=f"picker_open_{child}", use_container_width=True):
            ss["picker_dir"] = str(child)
            st.rerun(scope="fragment")

    actions = st.columns(2)
    if actions[0].button("Use this folder", type="primary", use_container_width=True):
        ss["pending_output_dir"] = str(current)
        ss["notice"] = ("success", f"Output folder set to {current}")
        st.rerun(scope="app")
    if actions[1].button("Cancel", use_container_width=True):
        st.rerun(scope="app")


def _flash(message: str, kind: str = "success") -> None:
    st.session_state["notice"] = (kind, message)


def _show_notice() -> None:
    notice = st.session_state.pop("notice", None)
    if not notice:
        return
    if isinstance(notice, tuple):
        kind, message = notice
    else:
        kind, message = "info", str(notice)
    getattr(st, kind if kind in {"success", "info", "warning", "error"} else "info")(message)


def _run_command(args: list[str], timeout: int = 1200) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    output = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
    return proc.returncode == 0, output[-4000:]


# ---------------------------------------------------------------------------- sidebar


def render_sidebar(settings: cfg.Settings) -> None:
    with st.sidebar:
        st.markdown(f"## :material/music_note: {cfg.APP_NAME}")
        st.caption("Public videos → MP3, FLAC or WAV audio, or MP4 video, entirely on this PC.")
        st.divider()
        st.text_input("Output folder", key="set_output_dir")
        cols = st.columns(2)
        if cols[0].button(":material/folder_open: Browse…"):
            st.session_state["picker_dir"] = str(st.session_state.get("set_output_dir") or "")
            folder_picker()
        if cols[1].button(":material/folder_open: Open folder"):
            open_in_explorer(st.session_state["set_output_dir"])
        st.selectbox(
            "Format",
            options=cfg.FORMATS,
            format_func=lambda value: cfg.FORMAT_LABELS[value],
            key="set_format",
        )
        st.selectbox(
            "Audio quality",
            options=cfg.AUDIO_QUALITIES,
            format_func=cfg.bitrate_label,
            key="set_bitrate",
            disabled=st.session_state["set_format"] != "mp3",
            help="MP3 stops at 320 kbps, so FLAC (lossless) and WAV (uncompressed) go higher. "
            "Original saves the stream the site serves without re-encoding it.",
        )
        st.selectbox(
            "MP4 quality (bitrate follows resolution)",
            options=cfg.VIDEO_QUALITIES,
            format_func=cfg.quality_label,
            key="set_video_quality",
            disabled=st.session_state["set_format"] != "mp4",
            help="Higher resolution means a higher video bitrate. Best available keeps the "
            "highest-bitrate stream the site offers.",
        )
        st.checkbox(
            "Skip items already in history",
            key="set_skip_known",
            help="Matches the selected format and bitrate (or MP4 quality), so an item saved "
            "only at a lower bitrate is still downloaded.",
        )
        st.divider()
        ffmpeg = cfg.find_ffmpeg()
        st.caption((":material/check_circle: FFmpeg ready" if ffmpeg else ":material/error: FFmpeg missing — run install.bat"))
        if st.button(":material/folder_open: Open data folder"):
            open_in_explorer(cfg.DATA_DIR)
        st.caption(f"v{cfg.APP_VERSION} · local only · no cloud APIs")


# --------------------------------------------------------------------------- discover


def _consume_scan(scan: ScanRun) -> None:
    with st.status("Opening page…", expanded=True) as status:
        while not scan.done.is_set() or not scan.events.empty():
            try:
                event = scan.events.get(timeout=0.3)
            except queue.Empty:
                continue
            st.write(event["message"])
            status.update(label=event["message"])
        status.update(label="Scan finished", state="complete", expanded=False)


def _finish_scan(scan: ScanRun) -> None:
    ss = st.session_state
    ss["scan"] = None
    if scan.error:
        ss["scan_error"] = scan.error
        ss["reels"] = []
        ss["scan_notes"] = []
        _flash(scan.error, "error")
    else:
        outcome = scan.outcome
        reels = list(outcome.reels) if outcome else []
        ss["reels"] = reels
        ss["scan_profile"] = (outcome.profile_name if outcome else "") or ""
        ss["scan_notes"] = list(outcome.notes) if outcome else []
        ss["scan_error"] = ""
        ss["scan_source"] = scan.url
        ss["scan_platform"] = scan.platform
        _flash(f"Found {len(reels)} unique items.", "success")
    st.rerun()


def _sync_from_url() -> None:
    """Fill Platform and What to fetch from the pasted link.

    Runs only when the URL itself changes, so both selectors stay manual overrides: a choice
    made after pasting is kept until a different link is typed.
    """
    guess = url_mode(st.session_state.get("scan_url", ""))
    if guess is None:
        return
    key, mode = guess
    st.session_state["discover_platform"] = platform_for(key).label
    st.session_state["discover_mode"] = (
        "Single URL" if mode == MODE_SINGLE else "Whole page / channel"
    )


def render_discover(engine: DownloadEngine, db: HistoryDB, settings: cfg.Settings) -> None:
    ss = st.session_state
    st.markdown("#### Discover content")
    scan = ss.get("scan")
    scanning = scan is not None and not scan.done.is_set()

    platform_col, mode_col = st.columns([1, 1.8], vertical_alignment="bottom")
    platform_label = platform_col.selectbox(
        "Platform", options=PLATFORM_LABELS, key="discover_platform", disabled=scanning
    )
    platform = platform_from_label(platform_label)
    mode = mode_col.radio(
        "What to fetch",
        ["Single URL", "Whole page / channel"],
        index=1,
        horizontal=True,
        key="discover_mode",
        disabled=scanning,
    )
    single = mode == "Single URL"

    url_col, button_col = st.columns([4, 1], vertical_alignment="bottom")
    url = url_col.text_input(
        f"{platform.label} {'Reel or video' if single else platform.collection_noun} URL",
        key="scan_url",
        placeholder=platform.single_placeholder if single else platform.collection_placeholder,
        disabled=scanning,
        help=platform.single_help if single else platform.collection_help,
        on_change=_sync_from_url,
    )
    if button_col.button(":material/add_link: Add URL" if single else ":material/search: Scan", type="primary", disabled=scanning):
        if single:
            try:
                item = single_item(platform.key, url)
            except ValueError as exc:
                _flash(str(exc), "warning")
            else:
                ss["reels"] = [item]
                ss["scan_profile"] = ""
                ss["scan_notes"] = []
                ss["scan_error"] = ""
                ss["scan_platform"] = platform.key
                ss["editor_version"] = ss.get("editor_version", 0) + 1
                _flash("Single URL ready - select it below and add it to the queue.", "success")
        else:
            try:
                collection_targets(platform.key, url)
            except ValueError as exc:
                _flash(str(exc), "warning")
            else:
                ss["scan"] = ScanRun(platform.key, url, settings)
                ss["reels"] = []
                ss["scan_error"] = ""
                ss["scan_notes"] = []
                ss["editor_version"] = ss.get("editor_version", 0) + 1
        st.rerun()

    guess = url_mode(url) if url else None
    if guess is not None:
        detected = platform_for(guess[0])
        kind = "single URL" if guess[1] == MODE_SINGLE else f"{detected.collection_noun} URL to scan"
        st.caption(
            f":material/auto_awesome: Detected from the link: {detected.label} · {kind}. "
            "Change Platform or What to fetch to override."
        )
    elif url:
        st.caption(
            ":material/warning: That is not a Facebook, YouTube or Instagram link, so Platform and "
            "What to fetch were left unchanged. Check the URL, or change them above."
        )

    if single:
        st.caption(platform.single_help + " No browser is opened for a single URL.")
    else:
        st.caption(
            "The scanner opens the public page in Chromium, scrolls like a normal visitor and lists "
            "unique links. It never signs in and never tries to defeat access controls."
        )

    scan = ss.get("scan")
    if scan is not None:
        if not scan.done.is_set():
            _consume_scan(scan)
        _finish_scan(scan)

    if ss.get("scan_error"):
        st.error(ss["scan_error"])

    _render_reel_table(engine, db, settings)


# The queue button is the one action that matters on Discover, so it is styled as a large green
# call to action instead of the theme's default primary colour. Streamlit gives every widget an
# ``st-key-<key>`` wrapper class, which is what this targets.
_QUEUE_BUTTON_CSS = """
<style>
.st-key-add_to_queue button:not(:disabled) {
    background-color: #1e8e3e;
    border: none;
    color: #ffffff;
    font-size: 1.05rem;
    font-weight: 600;
    min-height: 3.1rem;
    padding: 0.65rem 1.1rem;
    border-radius: 10px;
    box-shadow: 0 2px 6px rgba(30, 142, 62, 0.35);
}
.st-key-add_to_queue button:not(:disabled):hover {
    background-color: #17702f;
    border-color: #17702f;
}
.st-key-add_to_queue button:not(:disabled):focus:not(:active) {
    border-color: #17702f;
    color: #ffffff;
}
.st-key-add_to_queue button p {
    font-size: 1.05rem;
    font-weight: 600;
}
</style>
"""


def _render_reel_table(engine: DownloadEngine, db: HistoryDB, settings: cfg.Settings) -> None:
    ss = st.session_state
    reels = ss.get("reels") or []
    if not reels:
        st.info(
            "Nothing loaded yet. Scan a page or channel above, or add a single URL — only public "
            "content that a normal visitor can see is listed."
        )
        return

    known = db.completed_keys()
    select_all = bool(ss.get("select_all_mode"))
    rows = []
    for reel in reels:
        platform_key = str(reel.get("platform") or "facebook")
        key = item_key(platform_key, reel["reel_id"])
        rows.append(
            {
                "Select": select_all,
                "#": int(reel.get("order") or 0),
                "Key": key,
                "Platform": platform_for(platform_key).label,
                "Caption": clean_text(reel.get("caption", ""))[:160] or "—",
                "Views": human_count(reel.get("views")),
                "Author": reel.get("author") or "—",
                "ID": reel["reel_id"],
                "History": "Downloaded" if key in known else "New",
                "Link": reel["url"],
            }
        )
    frame = pd.DataFrame(rows)
    edited = st.data_editor(
        frame,
        key=f"reels_editor_{ss.get('editor_version', 0)}",
        hide_index=True,
        num_rows="fixed",
        height=min(520, 80 + 35 * len(rows)),
        column_config={
            "Select": st.column_config.CheckboxColumn("Select", width="small"),
            "#": st.column_config.NumberColumn("#", width="small"),
            "Key": None,
            "Platform": st.column_config.TextColumn("Platform", width="small"),
            "Caption": st.column_config.TextColumn("Caption", width="large"),
            "Views": st.column_config.TextColumn("Views", width="small"),
            "ID": st.column_config.TextColumn("ID", width="small"),
            "Link": st.column_config.LinkColumn("Link", display_text="Open"),
        },
        disabled=["#", "Key", "Platform", "Caption", "Views", "Author", "ID", "History", "Link"],
    )
    selected = [str(value) for value in edited.loc[edited["Select"].astype(bool), "Key"].tolist()]

    action_col, select_col, clear_col, info_col = st.columns(
        [2.2, 1, 1, 2.4], vertical_alignment="bottom"
    )
    st.markdown(_QUEUE_BUTTON_CSS, unsafe_allow_html=True)
    profile = ss.get("scan_profile") or ""
    info_col.caption(
        f"**{len(reels)}** unique items"
        + (f" · {profile}" if profile else "")
        + " · duplicates removed · captions appear after download"
    )
    if select_col.button("Select all"):
        ss["select_all_mode"] = True
        ss["editor_version"] = ss.get("editor_version", 0) + 1
        st.rerun()
    if clear_col.button("Clear"):
        ss["select_all_mode"] = False
        ss["editor_version"] = ss.get("editor_version", 0) + 1
        st.rerun()
    if action_col.button(
        f":material/download: Add {len(selected)} selected to queue",
        key="add_to_queue",
        type="primary",
        width="stretch",
        disabled=not selected,
    ):
        lookup = {
            item_key(str(reel.get("platform") or "facebook"), reel["reel_id"]): reel for reel in reels
        }
        chosen = [lookup[key] for key in selected if key in lookup]
        counts = engine.add_reels(
            chosen,
            bitrate=settings.bitrate,
            format=settings.format,
            video_quality=settings.video_quality,
            skip_known=settings.skip_known,
        )
        quality = cfg.quality_summary(settings.format, settings.bitrate, settings.video_quality)
        parts = [f"{counts['added']} {settings.format.upper()} item(s) queued at {quality}"]
        if counts["duplicate"]:
            parts.append(f"{counts['duplicate']} already queued")
        if counts["known"]:
            parts.append(f"{counts['known']} already downloaded at this quality")
        _flash(" · ".join(parts), "success")
        ss["select_all_mode"] = False
        ss["editor_version"] = ss.get("editor_version", 0) + 1
        ss["pending_tab"] = "downloads"  # the rerun below opens the Downloads tab
        st.rerun()

    for note in ss.get("scan_notes") or []:
        st.caption(f":material/info: {note}")
    st.caption(
        "Only download content you have the right to use. Respect Facebook's, YouTube's and "
        "Instagram's terms and applicable copyright law."
    )


# -------------------------------------------------------------------------- downloads

FINISHED_STATUSES = {"done", "canceled", "failed"}

JOB_SORTS = {
    "latest": "Latest first",
    "size": "Largest size",
    "time": "Longest media",
    "media_type": "Media type",
    "source": "Source platform",
}


def _format_summary(job: dict) -> str:
    if job.get("format") == "mp4":
        return "MP4 · " + cfg.quality_label(job.get("video_quality") or 0)
    quality = int(job.get("bitrate") or 0)
    if cfg.audio_codec(quality) == "copy":
        suffix = Path(job.get("filename") or job.get("file_path") or "").suffix.lstrip(".")
        return f"Original · {suffix.upper()}" if suffix else "Original · no re-encode"
    return cfg.bitrate_label(quality)


def _render_timing(job: dict) -> None:
    """When a finished job ran, as four labelled stamps."""
    finished = float(job.get("finished_at") or 0)
    if not finished:
        return
    started = float(job.get("started_at") or job.get("added_at") or finished)
    elapsed = max(0.0, finished - started)
    stamps = [
        ("Starting Time", time.strftime("%H:%M:%S", time.localtime(started))),
        ("Ending Time", time.strftime("%H:%M:%S", time.localtime(finished))),
        ("Date", time.strftime("%Y-%m-%d", time.localtime(finished))),
        ("Time took", human_duration(elapsed) if elapsed >= 1 else "<1s"),
    ]
    columns = st.columns(len(stamps))
    for column, (label, value) in zip(columns, stamps):
        column.caption(f"{label}: **{value}**")


def _job_size(job: dict) -> int:
    return int(job.get("downloaded_bytes") or job.get("total_bytes") or 0)


def _ordered_jobs(jobs: list[dict], sort: str = "latest") -> list[dict]:
    """Running and queued jobs first, then finished ones in the chosen order.

    ``latest`` puts the most recent download on top; the other orders group or rank the
    finished jobs and fall back to the newest first when two of them are equal.
    """
    pending = [job for job in jobs if job["status"] not in FINISHED_STATUSES]
    finished = [job for job in jobs if job["status"] in FINISHED_STATUSES]

    def newest(job: dict) -> float:
        return float(job.get("finished_at") or job.get("added_at") or 0.0)

    if sort == "size":
        finished.sort(key=lambda job: (_job_size(job), newest(job)), reverse=True)
    elif sort == "time":
        finished.sort(key=lambda job: (float(job.get("duration") or 0.0), newest(job)), reverse=True)
    elif sort == "media_type":
        finished.sort(key=lambda job: (_format_summary(job), -newest(job)))
    elif sort == "source":
        finished.sort(
            key=lambda job: (
                platform_for(str(job.get("platform") or "facebook")).label,
                -newest(job),
            )
        )
    else:
        finished.sort(key=newest, reverse=True)
    return pending + finished


def _render_job(engine: DownloadEngine, job: dict) -> None:
    with st.container(border=True):
        info_col, action_col = st.columns([4.4, 1.6])
        with info_col:
            platform_label = platform_for(str(job.get("platform") or "facebook")).label
            title = clean_text(job["caption"])[:120] or f"{platform_label} {job['reel_id']}"
            st.markdown(f"**{title}**")
            details = [job["status_label"], platform_label, _format_summary(job)]
            if job.get("chapter_files"):
                details.append(f"{job['chapter_files']} chapter files")
            if job["duration"]:
                details.append(human_duration(job["duration"]))
            if job["status"] in ACTIVE_STATUSES:
                if job["total_bytes"]:
                    details.append(
                        f"{human_bytes(job['downloaded_bytes'])} / {human_bytes(job['total_bytes'])}"
                    )
                elif job["downloaded_bytes"]:
                    details.append(human_bytes(job["downloaded_bytes"]))
                if job["speed"]:
                    details.append(human_speed(job["speed"]))
                if job["eta"]:
                    details.append(f"ETA {human_duration(job['eta'])}")
            st.caption(" · ".join(details))
            st.progress(
                min(max(float(job["progress"]), 0.0), 1.0),
                text=f"{job['stage']} — {job['progress'] * 100:.0f}%",
            )
            if job["status"] == "awaiting_choice":
                spans = job.get("chapters") or []
                st.markdown(
                    f"**This audio has {len(spans)} chapters.** Keep it as one file, or save one "
                    "file per chapter?"
                )
                titles = [clean_text(str(span.get("title") or "")) for span in spans[:4]]
                titles = [title for title in titles if title]
                if titles:
                    st.caption(
                        " · ".join(
                            f"{index}. {title[:48]}" for index, title in enumerate(titles, start=1)
                        )
                    )
                choice_columns = st.columns([1.1, 1.3, 1.6])
                choice_columns[0].button(
                    ":material/audio_file: One file",
                    key=f"chapter_one_{job['job_id']}",
                    on_click=engine.choose_chapters,
                    args=(job["job_id"], chapters.CHOICE_SINGLE),
                    help="Keep the whole item as a single audio file.",
                )
                choice_columns[1].button(
                    f":material/content_cut: {len(spans)} chapter files",
                    key=f"chapter_split_{job['job_id']}",
                    on_click=engine.choose_chapters,
                    args=(job["job_id"], chapters.CHOICE_SPLIT),
                    help="Cut one file per chapter from the audio already downloaded, without "
                    "re-encoding it.",
                )
            if job["error"]:
                st.error(job["error"], icon=":material/warning:")
            elif job["status"] == "done" and job["file_path"]:
                st.caption(f"Saved: {job['file_path']}")
            if job["status"] == "done":
                _render_timing(job)
        with action_col:
            row = st.columns(2)
            slot = 0

            def place(label: str, key: str, callback, **kwargs) -> None:
                nonlocal slot
                target = row[slot % 2]
                slot += 1
                target.button(label, key=key, on_click=callback, args=(job["job_id"],), **kwargs)

            if job["status"] in {"queued", "preparing"}:
                place(":material/pause: Pause", f"pause_{job['job_id']}", engine.pause_job)
            elif job["status"] in ACTIVE_STATUSES:
                place(":material/pause: Pause", f"pause_{job['job_id']}", engine.pause_job)
            elif job["status"] == "paused":
                place(":material/play_arrow: Resume", f"resume_{job['job_id']}", engine.resume_job)
            if job["status"] in {"failed", "canceled"}:
                place(":material/refresh: Retry", f"retry_{job['job_id']}", engine.retry_job)
            if job["status"] not in {"done", "canceled", "failed"}:
                place(":material/close: Cancel", f"cancel_{job['job_id']}", engine.cancel_job)
            if job["status"] == "done" and job["file_path"]:
                if row[slot % 2].button(":material/folder_open: Folder", key=f"open_{job['job_id']}"):
                    open_in_explorer(Path(job["file_path"]).parent)


# The chapter question pops up once per waiting job; the job's card keeps the same two buttons
# for anyone who dismisses the popup without answering.
CHAPTER_PROMPT_KEY = "chapter_prompt_job"


@st.dialog("Chapters found", width="large")
def chapter_choice_dialog(engine: DownloadEngine, job: dict) -> None:
    """Modal chapter question, so it is noticed from any tab."""
    spans = job.get("chapters") or []
    platform_label = platform_for(str(job.get("platform") or "facebook")).label
    name = clean_text(job.get("caption") or "")[:110] or f"{platform_label} {job['reel_id']}"
    st.markdown(f"**{name}**")
    st.caption(
        f"{len(spans)} chapters · {platform_label} · {_format_summary(job)} · the audio is already "
        "downloaded, so this only decides how it is saved."
    )
    with st.container(height=220, border=False):
        for index, span in enumerate(spans, start=1):
            title = clean_text(str(span.get("title") or "")) or f"Chapter {index}"
            start = float(span.get("start") or 0.0)
            st.caption(f"{index:02d} · {human_duration(start) if start else '0:00'} · {title}")
    choice_columns = st.columns(2)
    if choice_columns[0].button(":material/audio_file: Keep one file", width="stretch"):
        engine.choose_chapters(job["job_id"], chapters.CHOICE_SINGLE)
        st.rerun()
    if choice_columns[1].button(
        f":material/content_cut: Split into {len(spans)} files", width="stretch", type="primary"
    ):
        engine.choose_chapters(job["job_id"], chapters.CHOICE_SPLIT)
        st.rerun()
    if st.button("Decide later", width="stretch"):
        st.rerun()


def _maybe_ask_chapters(engine: DownloadEngine) -> None:
    """Pop the chapter question once per waiting job.

    Remembering the job last asked about is enough for the two-second refresh: the popup is
    never reopened (answered or dismissed), and anything that starts waiting afterwards gets
    its own popup.
    """
    job = next(
        (job for job in engine.snapshot()["jobs"] if job["status"] == "awaiting_choice"), None
    )
    if job is None:
        st.session_state.pop(CHAPTER_PROMPT_KEY, None)
    elif st.session_state.get(CHAPTER_PROMPT_KEY) != job["job_id"]:
        st.session_state[CHAPTER_PROMPT_KEY] = job["job_id"]
        chapter_choice_dialog(engine, job)


@st.fragment(run_every=2.0)
def chapter_watch(engine: DownloadEngine) -> None:
    """Ask the chapter question whichever tab is open.

    The Downloads panel only renders while its tab is selected, so this tiny watcher lives
    outside the tab bar and keeps the popup working from Discover, History and Settings too.
    """
    _maybe_ask_chapters(engine)


@st.fragment(run_every=2.0)
def render_downloads(engine: DownloadEngine, db: HistoryDB) -> None:
    snapshot = engine.snapshot()
    st.markdown("#### Live progress")

    metrics = st.columns(5)
    metrics[0].metric("Active", snapshot["active"], f"limit {snapshot['concurrency']}")
    metrics[1].metric("Queued / paused", snapshot["queued"])
    metrics[2].metric("Completed", snapshot["done"])
    metrics[3].metric("Failed", snapshot["failed"])
    metrics[4].metric("Speed", human_speed(snapshot["speed"]))

    controls = st.columns(5)
    if controls[0].button(":material/pause: Pause all", disabled=snapshot["pause_all"] or not snapshot["total"]):
        engine.pause_all()
        st.rerun(scope="fragment")
    if controls[1].button(":material/play_arrow: Resume all", disabled=not snapshot["pause_all"] and snapshot["paused"] == 0):
        engine.resume_all()
        st.rerun(scope="fragment")
    if controls[2].button(":material/refresh: Retry failed", disabled=snapshot["failed"] == 0):
        count = engine.retry_failed()
        st.toast(f"{count} failed job(s) queued for retry.", icon=":material/refresh:")
        st.rerun(scope="fragment")
    if controls[3].button(":material/clear_all: Clear finished", disabled=snapshot["done"] + snapshot["counts"].get("canceled", 0) == 0):
        engine.clear_finished()
        st.rerun(scope="fragment")
    if controls[4].button(":material/folder_open: Open folder"):
        open_in_explorer(cfg.load_settings().output_path())

    if snapshot["pause_all"]:
        st.warning("All downloads are paused. Press Resume all to continue where each Reel stopped.")

    awaiting = int(snapshot["counts"].get("awaiting_choice", 0))
    if awaiting:
        st.info(
            f"{awaiting} download(s) have chapters. Choose one file or one file per chapter below.",
            icon=":material/format_list_numbered:",
        )

    jobs = snapshot["jobs"]
    if not jobs:
        st.info("The queue is empty. Discover items in the Discover tab and add them to the queue.")
    else:
        sort_col, _spacer = st.columns([1.4, 2.6])
        sort_key = sort_col.selectbox(
            "Sort by",
            list(JOB_SORTS),
            format_func=JOB_SORTS.get,
            key="downloads_sort",
            help="Running and queued jobs stay on top; finished jobs follow in the chosen order.",
        )
        for job in _ordered_jobs(jobs, sort_key):
            _render_job(engine, job)

    with st.expander("Activity log", expanded=False):
        st.code(engine.log_text(150) or "No activity yet.", language="text")


# ---------------------------------------------------------------------------- history


def render_history(db: HistoryDB, settings: cfg.Settings) -> None:
    st.markdown("#### Download history (SQLite)")
    stats = db.stats()
    cols = st.columns(4)
    cols[0].metric("Completed", stats["done"])
    cols[1].metric("Failed attempts", stats["failed"])
    cols[2].metric("Audio stored", human_bytes(stats["total_size"]))
    cols[3].metric("Database", "data/history.db")

    filters = st.columns([2, 2, 1])
    status = filters[0].selectbox(
        "Filter by status", ["all", "done", "failed"], format_func=lambda v: v.title(), key="history_status"
    )
    search = filters[1].text_input("Search captions, authors, transcripts", key="history_search")
    if filters[2].button(":material/folder_open: Folder"):
        open_in_explorer(settings.output_path())

    rows = db.rows(limit=2000, status=status, search=search or None)
    if not rows:
        st.info("No history yet. Completed downloads are recorded here automatically.")
        return

    display = pd.DataFrame(
        [
            {
                "Platform": platform_for(str(row.get("platform") or "facebook")).label,
                "Format": (
                    "MP4"
                    if str(row.get("format") or "mp3") == "mp4"
                    else cfg.audio_format_name(int(row["bitrate"] or 0))
                ),
                "File": row["filename"] or "—",
                "Author": row["author"] or "—",
                "Caption": (row["caption"] or "—")[:100],
                "Quality": cfg.quality_summary(
                    str(row.get("format") or "mp3"), int(row["bitrate"] or 0), int(row["bitrate"] or 0)
                ),
                "Length": human_duration(row["duration"]),
                "Size": human_bytes(row["filesize"]),
                "Status": row["status"],
                "Saved": row["created_at"],
                "Link": row["url"],
            }
            for row in rows
        ]
    )
    st.dataframe(
        display,
        hide_index=True,
        height=min(460, 80 + 35 * len(display)),
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open")},
    )

    export_cols = st.columns([1, 3])
    export_cols[0].download_button(
        ":material/download: Export CSV",
        data=export_csv(rows).encode("utf-8-sig"),
        file_name=f"web-media-{datetime.now():%Y%m%d-%H%M}.csv",
        mime="text/csv",
        help="Metadata for every row currently listed, including transcripts.",
    )
    export_cols[1].caption(
        f"{len(rows)} row(s). CSV includes platform, format, item id, URL, caption, path, quality and transcript."
    )

    with st.expander("Maintenance"):
        st.caption(f"Database file: {cfg.DB_PATH}")
        confirm = st.checkbox("I understand this deletes the history table contents", key="history_confirm")
        if st.button("Delete all history", disabled=not confirm):
            removed = db.delete_all()
            _flash(f"Deleted {removed} history row(s).", "success")
            st.rerun()


# --------------------------------------------------------------------------- settings


def render_settings(engine: DownloadEngine, settings: cfg.Settings) -> None:
    st.markdown("#### Processing")
    left, right = st.columns(2)
    with left:
        st.slider("Parallel downloads", min_value=1, max_value=4, step=1, key="set_concurrency")
        st.slider("Maximum scroll steps while scanning", min_value=5, max_value=200, step=5, key="set_max_scrolls")
    with right:
        st.number_input(
            "Seconds between downloads (rate limiting)",
            min_value=0.0,
            max_value=120.0,
            step=0.5,
            key="set_request_delay",
            help="Minimum gap between downloads. Fragments download in parallel; this pause "
            "keeps consecutive items polite.",
        )
        st.number_input(
            "Seconds between scrolls while scanning",
            min_value=0.5,
            max_value=20.0,
            step=0.5,
            key="set_scroll_delay",
        )
        st.caption(f"Output directory: `{settings.output_dir}`")

    # Full width: in half a column the label plus its help icon does not fit on one line.
    st.checkbox(
        "Run the browser hidden (headless)",
        key="set_headless",
        help="Facebook serves a much smaller grid to a headless browser (about 10 Reels with no "
        "scrolling), so keep this off unless you only need a quick sample.",
    )

    st.divider()
    st.markdown("#### Optional local Whisper transcription")
    st.caption(
        "Transcription runs on this computer with faster-whisper. Models download once from HuggingFace "
        "and are reused. No paid AI service is involved."
    )
    whisper_cols = st.columns([1.2, 1, 1.4])
    whisper_cols[0].checkbox("Transcribe audio", key="set_transcribe")
    whisper_cols[1].selectbox("Model", options=cfg.WHISPER_MODELS, key="set_whisper_model")
    whisper_cols[2].text_input(
        "Language (optional, e.g. en, de)", key="set_whisper_language", placeholder="auto detect"
    )
    naming_cols = st.columns(2)
    naming_cols[0].checkbox(
        "Use transcript for naming when the caption is empty",
        key="set_name_from_transcript",
        disabled=not st.session_state["set_transcribe"],
    )
    naming_cols[1].checkbox(
        "Save a .txt transcript next to each MP3",
        key="set_keep_transcript",
        disabled=not st.session_state["set_transcribe"],
    )

    st.divider()
    st.markdown("#### Diagnostics")
    ffmpeg = cfg.find_ffmpeg()
    diag = st.columns([1.3, 1.1, 1.1, 1.2])
    # The full banner ("ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright …") wraps
    # into a column of code chips; the version token is what people check.
    banner = cfg.ffmpeg_version() or ""
    version = banner.split(" ")[2] if banner.startswith("ffmpeg version ") else banner
    version = version.split("-")[0]
    diag[0].markdown("**FFmpeg**  \n" + (f":material/check_circle: `{version}`" if ffmpeg else ":material/error: not found"))
    bundled_browser = cfg.playwright_browser_installed()
    system_browser = cfg.system_browser()
    if bundled_browser:
        browser_cell = ":material/check_circle: installed"
    elif system_browser:
        browser_cell = f":material/check_circle: {system_browser[1]}"
    else:
        browser_cell = ":material/error: run the installer below"
    diag[1].markdown("**Playwright Chromium**  \n" + browser_cell)
    diag[2].markdown(
        "**Local Whisper**  \n"
        + (":material/check_circle: faster-whisper installed" if transcriber.is_available() else ":material/warning: optional, not installed")
    )
    installed_ytdlp = cfg.ytdlp_version()
    latest_ytdlp = latest_ytdlp_version()
    if not installed_ytdlp:
        ytdlp_cell = ":material/error: not installed"
    else:
        behind = cfg.ytdlp_behind(installed_ytdlp, latest_ytdlp)
        ytdlp_cell = f"{':material/warning:' if behind else ':material/check_circle:'} installed `{installed_ytdlp}`"
        ytdlp_cell += f"  \nlatest `{latest_ytdlp}`" if latest_ytdlp else "  \nlatest unknown (offline)"
        if behind:
            ytdlp_cell += "  \nupdate available"
    diag[3].markdown("**yt-dlp**  \n" + ytdlp_cell)
    st.caption(f"Settings file: `{cfg.CONFIG_PATH}` · database: `{cfg.DB_PATH}`")

    # Two rows of two: four across were too narrow for "Install Playwright Chromium".
    buttons = (st.columns(2), st.columns(2))
    if buttons[0][0].button(":material/build: Install / repair FFmpeg", disabled=cfg.PORTABLE):
        with st.spinner("Downloading FFmpeg (about 120 MB)…"):
            ok, output = _run_command(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(cfg.ROOT / "scripts" / "install_ffmpeg.ps1")]
            )
        st.success("FFmpeg is ready.") if ok else st.error("FFmpeg installation failed.")
        st.code(output or "no output", language="text")
    if buttons[0][1].button(":material/language: Install Playwright Chromium", disabled=cfg.PORTABLE):
        with st.spinner("Downloading Chromium…"):
            ok, output = _run_command([sys.executable, "-m", "playwright", "install", "chromium"])
        st.success("Chromium is ready.") if ok else st.error("Chromium installation failed.")
        st.code(output or "no output", language="text")
    if buttons[1][0].button(":material/record_voice_over: Install optional Whisper", disabled=cfg.PORTABLE):
        with st.spinner("Installing faster-whisper…"):
            ok, output = _run_command(
                [sys.executable, "-m", "pip", "install", "-r", str(cfg.ROOT / "requirements-whisper.txt")]
            )
        st.success("Whisper is ready.") if ok else st.error("Whisper installation failed.")
        st.code(output or "no output", language="text")

    if buttons[1][1].button(
        ":material/upgrade: Update yt-dlp",
        help="yt-dlp ships new extractors constantly; a sudden 'could not read this link' or "
        "download failure is usually a stale yt-dlp rather than a broken app.",
        disabled=cfg.PORTABLE,
    ):
        with st.spinner("Updating yt-dlp from PyPI…"):
            ok, output = _run_command(
                [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"]
            )
        if ok:
            latest_ytdlp_version.clear()
            new_version = cfg.ytdlp_version() or "the latest release"
            _flash(
                f"yt-dlp {new_version} installed. Restart the app so new downloads use it.",
                "success",
            )
            st.rerun()
        else:
            st.error(
                "yt-dlp update failed. The pip output below says why — usually no network, a proxy "
                "or firewall blocking PyPI, or yt-dlp not being installed in this environment. "
                "Check your connection and run the update again, or install it by hand with "
                "`.venv\\Scripts\\pip install -U yt-dlp`."
            )
            st.code(output or "no output", language="text")

    if st.button(":material/delete_sweep: Clear temporary download data"):
        shutil.rmtree(cfg.WORK_DIR, ignore_errors=True)
        cfg.ensure_dirs()
        _flash("Temporary download data cleared. Partial files removed.", "success")
        st.rerun()
    if cfg.PORTABLE:
        if cfg.BUNDLED_BROWSERS.is_dir():
            browser_note = "its bundled Chromium"
        elif bundled_browser:
            browser_note = "the Playwright Chromium on this PC"
        elif system_browser:
            browser_note = system_browser[1]
        else:
            browser_note = "no browser found"
        st.caption(
            "Portable build: FFmpeg and yt-dlp are bundled and discovery uses "
            f"{browser_note}, so the install and update buttons are disabled. Download a newer "
            "portable build to update them."
        )
    else:
        st.caption(
            "Restart the app after installing FFmpeg from a fresh machine if the sidebar still "
            "shows it missing."
        )


# ------------------------------------------------------------------------------- main

# Each entry is (session-state key, label). Only the selected panel is rendered, so the four
# tabs cannot share widgets, run each other's code or leak state: unlike st.tabs, whose every
# panel is built on every rerun, a tab here exists only while it is open.
TAB_ITEMS = (
    ("discover", "Discover"),
    ("downloads", "Downloads"),
    ("history", "History"),
    ("settings", "Settings"),
)


def render_tab_bar() -> str:
    """Material tab bar; returns the key of the tab to render."""
    active = st.session_state.get("active_tab", TAB_ITEMS[0][0])
    with st.container(key="main_tabs"):
        columns = st.columns(len(TAB_ITEMS), gap="small")
        for (key, label), column in zip(TAB_ITEMS, columns):
            if column.button(
                label,
                key=f"tab_{key}",
                type="primary" if key == active else "tertiary",
                width="stretch",
            ):
                st.session_state["active_tab"] = active = key
                st.rerun()
    return active


def main() -> None:
    # A folder picked in the dialog lands here first: the sidebar text field already exists in
    # this run, so its key can only be set before that widget is created again.
    pending_dir = st.session_state.pop("pending_output_dir", None)
    if pending_dir:
        st.session_state["set_output_dir"] = pending_dir
    # "Add to queue" jumps to Downloads. The tab bar reads the selection when it renders, so
    # this only has to be set before that.
    if st.session_state.pop("pending_tab", None):
        st.session_state["active_tab"] = "downloads"

    disk_settings = cfg.load_settings()
    _seed_widget_defaults(disk_settings)
    settings = _current_settings()

    engine = get_engine()
    engine.apply_settings(settings)
    db = get_db()

    if st.session_state.get("_saved_settings") != asdict(settings):
        cfg.save_settings(settings)
        st.session_state["_saved_settings"] = asdict(settings)

    render_sidebar(settings)

    st.markdown(f"# :material/music_note: {cfg.APP_NAME}")
    st.caption(
        "Discover public Facebook Reels, YouTube videos or Instagram Reels - one URL or a whole "
        "page/channel/profile - and save them as MP3 audio or MP4 video. Everything runs locally "
        "with Playwright, yt-dlp and FFmpeg."
    )
    _show_notice()
    if not cfg.find_ffmpeg():
        st.warning("FFmpeg was not found. Run install.bat, or use Settings → Install / repair FFmpeg.")

    active_tab = render_tab_bar()
    chapter_watch(engine)
    with st.container(key="tab_panel"):
        if active_tab == "downloads":
            render_downloads(engine, db)
        elif active_tab == "history":
            render_history(db, settings)
        elif active_tab == "settings":
            render_settings(engine, settings)
        else:
            render_discover(engine, db, settings)

    st.divider()
    st.markdown(
        "<div class='app-footer'>"
        f"© {datetime.now().year} {cfg.APP_NAME}. All rights reserved. · Powered by Meghdigital"
        "</div>",
        unsafe_allow_html=True,
    )


main()
