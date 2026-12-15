"""A separate window for playback of one local video at a time."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QKeyEvent, QKeySequence, QPainter, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from imagory.ui import theme
from imagory.ui.icons import button_icon
from imagory.video import create_media_player

log = logging.getLogger(__name__)


class VideoSurface(QVideoWidget):
    """Render directly through Qt Multimedia, fitted to the available space."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def clear(self) -> None:
        self.videoSink().setVideoFrame(QVideoFrame())


class VideoPlayer(QWidget):
    """Play one local file at a time and discard signals from the previous file."""

    failed = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._player: QMediaPlayer | None = None
        self._audio: QAudioOutput | None = None
        self._muted = False
        self._autoplay = False
        self.play_button = QPushButton(self)
        self.play_button.setObjectName("videoPlay")
        self.play_button.setProperty("overlay", "button")
        self.play_button.clicked.connect(self.toggle_playing)
        self.position = QSlider(Qt.Orientation.Horizontal, self)
        self.position.setAccessibleName("Playback position")
        self.position.setMinimumWidth(60)
        self.position.setSingleStep(1000)
        self.position.setPageStep(5000)
        self.position.setRange(0, 0)
        self.position.setTracking(False)
        self.position.actionTriggered.connect(self._seek)
        self.seek_notice = QLabel("Seeking unavailable", self)
        self.seek_notice.setWordWrap(True)
        self.elapsed = QLabel(self)
        self.elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mute_button = QPushButton(self)
        self.mute_button.setObjectName("videoMute")
        self.mute_button.setProperty("overlay", "button")
        self.mute_button.clicked.connect(self._toggle_mute)
        for button in (self.play_button, self.mute_button):
            button.setFixedWidth(42)
            button.setIconSize(QSize(20, 20))
        self._tint_controls()
        self._tint_labels()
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
        surface.clear()
        self._autoplay = True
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
        self._autoplay = False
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
        self.mute_button.setEnabled(player.hasAudio())
        self._tint_controls()
        duration = player.duration()
        can_seek = player.isSeekable() and duration > 0
        self.position.setMaximum(min(duration, 2**31 - 1))
        self.position.setEnabled(can_seek)
        self.position.setVisible(not playable or can_seek)
        self.seek_notice.setVisible(playable and not can_seek)
        self.seek_notice.setText("Duration unavailable" if duration <= 0 else "Seeking unavailable")
        self.seek_notice.setToolTip(
            "This video has no known duration." if duration <= 0 else "This stream cannot seek."
        )
        self._update_position(player, player.position())
        if playable and self._autoplay:
            self._autoplay = False
            if not player.isPlaying():
                self.toggle_playing()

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
        self._tint_controls()

    def _tint_controls(self) -> None:
        playing = self._player is not None and self._player.isPlaying()
        t = theme.tokens()
        for button, glyph, label in (
            (
                self.play_button,
                "media-pause" if playing else "media-play",
                "Pause" if playing else "Play",
            ),
            (
                self.mute_button,
                "media-muted" if self._muted else "media-volume",
                "Unmute" if self._muted else "Mute",
            ),
        ):
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setIcon(button_icon(glyph, t.text, t.text_disabled, 20))

    def _tint_labels(self) -> None:
        for label in (self.seek_notice, self.elapsed):
            label.setStyleSheet(
                f"color: {theme.tokens().photo_overlay_text}; background: transparent;"
            )

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(
            self, "mute_button"
        ):
            self._tint_controls()
            self._tint_labels()

    def _on_error(self, player: QMediaPlayer, message: str) -> None:
        if player is self._player:
            log.warning("Video playback failed for %s: %s", player.source().toLocalFile(), message)
            self.clear()
            self.failed.emit(message)


class VideoPlaybackWindow(QWidget):
    closed = Signal(object)

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.resize(960, 640)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.stage = QStackedWidget(self)
        self.surface = VideoSurface(self.stage)
        self.error = QLabel(self.stage)
        self.error.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.stage.addWidget(self.surface)
        self.stage.addWidget(self.error)
        self.controls = VideoPlayer(self)
        self.controls.failed.connect(self._show_error)
        self.path: Path | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.stage, 1)
        layout.addWidget(self.controls)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.close)

    def play(self, path: Path) -> None:
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        if self.path != path or not self.controls.active:
            self.path = path
            self.setWindowTitle(f"{path.name} – Imagory Video Player")
            self.stage.setCurrentWidget(self.surface)
            self.controls.open(path, self.surface)
            self.setFocus()

    def _show_error(self, error: str) -> None:
        self.error.setText(f"Cannot play this video.\n{error}")
        self.stage.setCurrentWidget(self.error)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space:
            self.controls.toggle_playing()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        path, self.path = self.path, None
        return_focus = event.spontaneous() or self.isActiveWindow()
        self.controls.clear()
        self.surface.clear()
        super().closeEvent(event)
        if return_focus and path is not None:
            self.closed.emit(path)


def _timestamp(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
