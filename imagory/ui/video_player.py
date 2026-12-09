"""Local video playback controls and a frame surface for the viewer."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QKeyEvent, QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from imagory.ui import theme
from imagory.video import create_media_player

log = logging.getLogger(__name__)


class VideoSurface(QVideoWidget):
    """Render directly through Qt Multimedia and reveal the surface on the first frame."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.videoSink().videoFrameChanged.connect(self._show_first_frame)
        self.hide()

    @Slot(QVideoFrame)
    def _show_first_frame(self, frame: QVideoFrame) -> None:
        if self.isHidden() and frame.isValid():
            self.show()

    def clear(self) -> None:
        self.hide()
        self.videoSink().setVideoFrame(QVideoFrame())


class _PlaybackButton(QPushButton):
    def keyPressEvent(self, event: QKeyEvent) -> None:
        # Left and Right still navigate the gallery from buttons.
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            event.ignore()
        else:
            super().keyPressEvent(event)


class VideoPlayer(QWidget):
    """Play one local file at a time and discard signals from the previous file."""

    failed = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._player: QMediaPlayer | None = None
        self._audio: QAudioOutput | None = None
        self._muted = False
        self.play_button = _PlaybackButton("Play", self)
        self.play_button.setObjectName("videoPlay")
        self.play_button.setProperty("overlay", "button")
        self.play_button.clicked.connect(self.toggle_playing)
        self.position = QSlider(Qt.Orientation.Horizontal, self)
        self.position.setAccessibleName("Playback position")
        self.position.setSingleStep(1000)
        self.position.setPageStep(5000)
        self.position.setRange(0, 0)
        self.position.setTracking(False)
        self.position.actionTriggered.connect(self._seek)
        self.seek_notice = QLabel("Seeking unavailable", self)
        self.elapsed = QLabel(self)
        self.mute_button = _PlaybackButton("Mute", self)
        self.mute_button.setObjectName("videoMute")
        self.mute_button.setProperty("overlay", "button")
        self.mute_button.clicked.connect(self._toggle_mute)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)
        layout.addWidget(self.play_button)
        layout.addWidget(self.position, 1)
        layout.addWidget(self.seek_notice, 1)
        layout.addWidget(self.elapsed)
        layout.addWidget(self.mute_button)
        self.hide()

    @property
    def active(self) -> bool:
        return self._player is not None

    def open(self, path: Path, surface: VideoSurface) -> None:
        self.clear()
        player = self._player = create_media_player(self)
        player.setVideoOutput(surface)
        player.positionChanged.connect(lambda pos: self._update_position(player, pos))
        player.durationChanged.connect(lambda _: self._update_controls(player))
        player.seekableChanged.connect(lambda _: self._update_controls(player))
        player.hasAudioChanged.connect(lambda _: self._update_controls(player))
        player.mediaStatusChanged.connect(lambda _: self._update_controls(player))
        player.playbackStateChanged.connect(lambda _: self._update_controls(player))
        player.errorOccurred.connect(lambda _, message: self._on_error(player, message))
        self._update_controls(player)
        self.show()
        player.setSource(QUrl.fromLocalFile(str(path.absolute())))

    def clear(self) -> None:
        player, self._player = self._player, None
        self._audio = None
        if player is not None:
            player.stop()
            player.setVideoOutput(None)
            player.setAudioOutput(None)
            player.setSource(QUrl())
            player.deleteLater()
        self.hide()

    def paintEvent(self, event) -> None:
        QPainter(self).fillRect(self.rect(), QColor(theme.tokens().photo_overlay))

    def toggle_playing(self) -> None:
        player = self._player
        if player is None or not self.play_button.isEnabled():
            return
        if player.isPlaying():
            player.pause()
        else:
            if player.hasAudio() and self._audio is None:
                self._audio = QAudioOutput(player)
                self._audio.setMuted(self._muted)
                player.setAudioOutput(self._audio)
            player.play()

    def _update_controls(self, player: QMediaPlayer) -> None:
        if player is not self._player:
            return
        playable = player.mediaStatus() not in (
            QMediaPlayer.MediaStatus.NoMedia,
            QMediaPlayer.MediaStatus.LoadingMedia,
            QMediaPlayer.MediaStatus.InvalidMedia,
        )
        self.play_button.setEnabled(playable)
        self.play_button.setText("Pause" if player.isPlaying() else "Play")
        self.mute_button.setEnabled(player.hasAudio())
        self.mute_button.setText("Unmute" if self._muted else "Mute")
        duration = player.duration()
        can_seek = player.isSeekable() and duration > 0
        self.position.setMaximum(min(duration, 2**31 - 1))
        self.position.setEnabled(can_seek)
        self.position.setVisible(not playable or can_seek)
        self.seek_notice.setVisible(playable and not can_seek)
        self.seek_notice.setToolTip(
            "This video has no known duration." if duration <= 0 else "This stream cannot seek."
        )
        self._update_position(player, player.position())

    def _update_position(self, player: QMediaPlayer, position: int) -> None:
        if player is self._player and not self.position.isSliderDown():
            self.position.setValue(min(position, self.position.maximum()))
            elapsed = _timestamp(position)
            self.elapsed.setText(
                f"{elapsed} / {_timestamp(player.duration())}" if player.duration() else elapsed
            )

    def _seek(self) -> None:
        if self._player is not None and self.position.isEnabled():
            self._player.setPosition(self.position.sliderPosition())

    def _toggle_mute(self) -> None:
        self._muted = not self._muted
        if self._audio is not None:
            self._audio.setMuted(self._muted)
        self.mute_button.setText("Unmute" if self._muted else "Mute")

    def _on_error(self, player: QMediaPlayer, message: str) -> None:
        if player is self._player:
            log.warning("Video playback failed for %s: %s", player.source().toLocalFile(), message)
            self.clear()
            self.failed.emit(message)


def _timestamp(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
