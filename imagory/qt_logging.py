"""Quiet routine FFmpeg stream metadata while leaving media warnings visible."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

_ffmpeg_util: ctypes.CDLL | None = None
_manage_ffmpeg_logging = False


def _avutil_candidates() -> list[Path]:
    import PySide6

    qt_root = Path(PySide6.__file__).parent / "Qt"
    return [
        *sorted((qt_root / "lib").glob("libavutil.so*")),
        *sorted((qt_root / "lib").glob("libavutil.*.dylib")),
        *sorted((qt_root / "bin").glob("avutil-*.dll")),
        *sorted((qt_root / "bin").glob("libavutil-*.dll")),
    ]


def configure_ffmpeg_logging() -> None:
    """Route FFmpeg logs through Qt before its multimedia plugin is initialized."""
    global _manage_ffmpeg_logging
    if "QT_FFMPEG_DEBUG" in os.environ:
        return  # Keep an explicit user debug setting intact.
    if _avutil_candidates():
        # Qt's private switch installs a Qt logging callback. Once the media player loads
        # FFmpeg, lower its default DEBUG verbosity back to warnings and errors.
        os.environ["QT_FFMPEG_DEBUG"] = "1"
        _manage_ffmpeg_logging = True


def lower_ffmpeg_log_level() -> None:
    """After Qt installs its callback, emit warnings and errors only."""
    global _ffmpeg_util
    if not _manage_ffmpeg_logging:
        return
    if _ffmpeg_util is None:
        for candidate in _avutil_candidates():
            try:
                library = ctypes.CDLL(str(candidate))
                set_log_level = library.av_log_set_level
                set_log_level.argtypes = [ctypes.c_int]
                set_log_level.restype = None
                _ffmpeg_util = library
                break
            except (OSError, AttributeError):
                continue
    if _ffmpeg_util is not None:
        _ffmpeg_util.av_log_set_level(24)  # AV_LOG_WARNING
