"""Logging defaults for Qt Multimedia."""

import os

from PySide6.QtCore import QLoggingCategory


def configure_multimedia_logging() -> None:
    """Keep routine media output quiet unless FFmpeg debugging was requested."""
    if "QT_FFMPEG_DEBUG" not in os.environ:
        QLoggingCategory.setFilterRules("qt.multimedia.*.debug=false\nqt.multimedia.*.info=false")
