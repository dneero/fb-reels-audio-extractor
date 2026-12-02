# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the portable one-folder Windows build.

The frozen app keeps its code inside ``_internal`` and reads ``data``, ``ffmpeg`` and
``browsers`` from the folder next to the exe, so the folder can be copied anywhere.
``collect_all`` pulls in Streamlit's static assets, yt-dlp's extractor data and Playwright's
Node driver; the exclusions drop the heavy packages the dashboard never imports.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

project = Path(SPECPATH).parent  # noqa: F821 - SPECPATH is injected by PyInstaller

datas = [(str(project / "app.py"), ".")]
binaries = []
hiddenimports = []

for package in ("streamlit", "altair", "playwright", "yt_dlp"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

hiddenimports += collect_submodules("fb_reels")

excludes = [
    # GUI toolkits and notebook/plotting stacks the dashboard never loads
    "tkinter",
    "matplotlib",
    "scipy",
    "IPython",
    "ipykernel",
    "jupyter_client",
    "notebook",
    "nbconvert",
    "pytest",
    "PyQt5",
    "PySide6",
    "wx",
    # optional Whisper stack: keep the portable build small, transcription stays opt-in
    "torch",
    "transformers",
    "onnxruntime",
    "faster_whisper",
    "ctranslate2",
    "huggingface_hub",
    "tokenizers",
    "av",
]

a = Analysis(
    [str(project / "portable_launcher.py")],
    pathex=[str(project)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Universal Web Media Extractor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Universal Web Media Extractor Portable",
)
