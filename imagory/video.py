"""Local Qt Multimedia playback and representative video frames."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from threading import current_thread, main_thread
from typing import TYPE_CHECKING

from PIL import Image

from imagory.qt_logging import configure_ffmpeg_logging, lower_ffmpeg_log_level

configure_ffmpeg_logging()

from PySide6.QtCore import QCoreApplication, QEventLoop, QSize, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QImage, QTransform  # noqa: E402
from PySide6.QtMultimedia import (  # noqa: E402
    QMediaMetaData,
    QMediaPlayer,
    QtVideo,
    QVideoFrame,
    QVideoSink,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QObject

_worker_app: QCoreApplication | None = None
_PREVIEW_TIMEOUT_MS = 5_000


@dataclass(frozen=True)
class VideoPreview:
    width: int | None
    height: int | None
    image: Image.Image | None


def create_media_player(parent: QObject | None = None) -> QMediaPlayer:
    # The FFmpeg backend can open nested URLs from a local container. Keep them local too.
    os.environ["QT_FFMPEG_PROTOCOL_WHITELIST"] = "file"
    player = QMediaPlayer(parent)
    lower_ffmpeg_log_level()
    return player


def read_video(path: Path, max_size: tuple[int, int] | None = None) -> VideoPreview:
    """Read track metadata, optionally decoding a frame without audio or widgets."""
    global _worker_app
    if QCoreApplication.instance() is None:
        if current_thread() is not main_thread():
            raise OSError("Video preview requires a Qt application")
        # A spawned scan process has no GUI or event loop of its own.
        _worker_app = QCoreApplication([])

    loop = QEventLoop()
    player = create_media_player()
    sink = QVideoSink() if max_size is not None else None
    timer = QTimer()
    timer.setSingleShot(True)
    image = None
    width = height = None
    finished = False

    def finish() -> None:
        nonlocal finished
        finished = True
        loop.quit()

    def capture(frame: QVideoFrame) -> None:
        nonlocal image, width, height
        if finished or max_size is None or not frame.isValid():
            return
        decoded = frame.toImage()
        if decoded.isNull():
            return
        rotation = frame.rotation().value
        width, height = decoded.width(), decoded.height()
        target_width, target_height = max_size
        if rotation in (90, 270):
            width, height = height, width
            target_width, target_height = target_height, target_width
        if decoded.width() > target_width or decoded.height() > target_height:
            decoded = decoded.scaled(
                QSize(target_width, target_height),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        if rotation:
            decoded = decoded.transformed(QTransform().rotate(rotation))
        if frame.mirrored():
            decoded = decoded.flipped(Qt.Orientation.Horizontal)
        decoded = decoded.convertToFormat(QImage.Format.Format_RGB888)
        image = Image.frombytes(
            "RGB",
            (decoded.width(), decoded.height()),
            bytes(decoded.constBits()),
            "raw",
            "RGB",
            decoded.bytesPerLine(),
            1,
        )
        finish()

    def media_changed(status: QMediaPlayer.MediaStatus) -> None:
        if status in (
            QMediaPlayer.MediaStatus.EndOfMedia,
            QMediaPlayer.MediaStatus.InvalidMedia,
        ) or (
            status == QMediaPlayer.MediaStatus.LoadedMedia
            and (sink is None or not player.hasVideo())
        ):
            finish()

    timer.timeout.connect(finish)
    player.mediaStatusChanged.connect(media_changed)
    player.errorOccurred.connect(finish)
    if sink is not None:
        sink.videoFrameChanged.connect(capture)
        player.setVideoSink(sink)

    try:
        player.setSource(QUrl.fromLocalFile(str(path.absolute())))
        if not finished:
            timer.start(_PREVIEW_TIMEOUT_MS)
            if sink is not None:
                player.play()
            if not finished:
                loop.exec()
        if image is not None:
            return VideoPreview(width, height, image)
        if player.hasVideo() or player.videoTracks():
            metadata = player.metaData()
            resolution = metadata.value(QMediaMetaData.Key.Resolution)
            if isinstance(resolution, QSize) and not resolution.isEmpty():
                if metadata.value(QMediaMetaData.Key.Orientation) in (
                    QtVideo.Rotation.Clockwise90,
                    QtVideo.Rotation.Clockwise270,
                ):
                    resolution.transpose()
                return VideoPreview(resolution.width(), resolution.height(), None)
            return VideoPreview(None, None, None)
        raise OSError(player.errorString() or "No readable video track was found")
    finally:
        timer.stop()
        # The status callback closes over the player. Disconnect it so the Qt wrapper
        # and backend can be released after every file, including in long-running scans.
        player.mediaStatusChanged.disconnect(media_changed)
        player.setVideoSink(None)
        player.setSource(QUrl())
