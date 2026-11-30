"""Optional local transcription with faster-whisper (no paid APIs)."""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from typing import Any, Callable

_MODEL_LOCK = threading.Lock()
_MODELS: dict[str, Any] = {}


class TranscriptionUnavailable(RuntimeError):
    """Raised when faster-whisper is not installed on this machine."""


def is_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def _load_model(model_size: str, log: Callable[[str, str], None] | None = None):
    from faster_whisper import WhisperModel

    with _MODEL_LOCK:
        model = _MODELS.get(model_size)
        if model is not None:
            return model
        if log:
            log(
                f"Loading Whisper model '{model_size}' (downloaded once to data/models, then reused).",
                "info",
            )
        from . import config

        config.ensure_dirs()
        model = WhisperModel(
            model_size,
            device="cpu",
            compute_type="int8",
            download_root=str(config.MODEL_DIR),
        )
        _MODELS[model_size] = model
        return model


def transcribe(
    audio_path: str | Path,
    *,
    model_size: str = "base",
    language: str | None = None,
    on_log: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Transcribe an audio file locally and return text plus detected language."""
    if not is_available():
        raise TranscriptionUnavailable(
            "faster-whisper is not installed. Run install.bat and allow the optional transcription "
            "packages (or run: pip install faster-whisper)."
        )
    model = _load_model(model_size, on_log)
    segments, info = model.transcribe(
        str(audio_path),
        language=(language or None),
        vad_filter=True,
        beam_size=5,
        condition_on_previous_text=False,
    )
    pieces: list[str] = []
    for segment in segments:
        text = (segment.text or "").strip()
        if text:
            pieces.append(text)
    return {
        "text": " ".join(pieces).strip(),
        "language": getattr(info, "language", "") or "",
        "duration": float(getattr(info, "duration", 0.0) or 0.0),
    }
