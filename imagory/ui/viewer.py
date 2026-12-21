"""Gallery preview with photo zoom, video posters, and Left/Right navigation.

An overlay bar (Back, name, Faces, zoom, info, more) and hover arrows sit over the photo and
fade after two seconds without input.

Zoom with the wheel, double-click or +/-; drag to pan; 0 returns to fit; I toggles the
info panel; F or the Faces button toggles face boxes (click a box for its menu). EXIF
orientation is applied.
The viewer reads source photos and loads its copy editor on demand.

Back (button, Esc, Backspace, or the mouse back button) closes the preview window.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Property,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QMovie,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from imagory import db
from imagory.db import GridPhoto, PhotoFace, Source
from imagory.media import VIDEO_FORMAT
from imagory.ui import theme
from imagory.ui.grid import display_name, format_date
from imagory.ui.icons import button_icon
from imagory.ui.images import load_qimage, load_viewer_image
from imagory.ui.info_panel import InfoPanel, full_path, show_in_explorer
from imagory.ui.video_posters import VideoPoster, VideoPosters

if TYPE_CHECKING:
    from imagory.ui.image_editor import CropSelection, ImageEditor
    from imagory.ui.video_player import VideoPlaybackWindow

log = logging.getLogger(__name__)


class _Signals(QObject):
    loaded = Signal(int, QImage, str, bool, bool)  # token, image, error, full size, animated
    poster_missing = Signal(int, object)


class _LoadTask(QRunnable):
    def __init__(
        self,
        signals: _Signals,
        token: int,
        path: Path,
        max_size: tuple[int, int] | None,
        *,
        poster: tuple[Path, str | None] | None = None,
    ) -> None:
        super().__init__()
        self.signals, self.token, self.path, self.max_size = signals, token, path, max_size
        self.poster = poster

    def run(self) -> None:
        try:
            path = self.path
            if self.poster is not None:
                poster = VideoPoster.for_file(path, *self.poster)
                path = poster.destination
                if not path.is_file():
                    self.signals.poster_missing.emit(self.token, poster)
                    return
            if self.max_size is None:
                image, animated = load_qimage(path), False
            else:
                image, animated = load_viewer_image(path, self.max_size)
        except Exception as exc:
            log.warning("Viewer could not open %s: %s", self.path, exc)
            self.signals.loaded.emit(self.token, QImage(), str(exc), self.max_size is None, False)
        else:
            self.signals.loaded.emit(self.token, image, "", self.max_size is None, animated)


MAX_ZOOM = 16.0
IDLE_MS = 2000  # the overlay fades after this long without mouse or keyboard input
FADE_MS = 200
BAR_HEIGHT = 48
ARROW_SIZE = 44
CLICK_SLOP = 4  # points a press may move and still count as a click, not a drag
_SHADE = QColor(0, 0, 0, 140)  # under face boxes and lighter names, whatever the photo
_LIGHT_INK = QColor(255, 255, 255, 190)

Box = tuple[float, float, float, float]  # left, top, width, height


def image_rect(
    image_size: tuple[int, int],
    widget_size: tuple[int, int],
    scale: float,
    offset: tuple[float, float],
) -> Box:
    """Where an image drawn at ``scale`` points per pixel, its centre ``offset`` from the
    widget's centre, lies in the widget, in widget points."""
    width, height = image_size[0] * scale, image_size[1] * scale
    left = widget_size[0] / 2 + offset[0] - width / 2
    top = widget_size[1] / 2 + offset[1] - height / 2
    return (left, top, width, height)


def face_rect(box: Box, image: Box) -> Box:
    """A face box in fractions of the image, in widget points, given the image's rect."""
    x, y, w, h = box
    left, top, width, height = image
    return (left + x * width, top + y * height, w * width, h * height)


class ImageCanvas(QWidget):
    """Paints one image centered and fitted, with optional enlargement for video posters.

    Zoom is relative to the fitted size: 1.0 is "fit to window", larger values zoom in
    (wheel, double-click, +/-), and a left-button drag pans a zoomed image.
    """

    zoomed_in = Signal()  # the view went past fit: a full-resolution image is useful now
    faceClicked = Signal(int, QPoint)  # face id, global position of the click
    viewChanged = Signal()  # the zoom or the image changed, so the zoom label is stale
    crop_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)  # the viewer's overlay wakes on mouse movement
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._image = QImage()
        self._scaled: QPixmap | None = None
        self._zoom = 1.0
        self._offset = QPointF(0, 0)  # of the image centre from the widget centre
        self._drag_from: QPointF | None = None
        self._press_at: QPointF | None = None
        self._faces: list[PhotoFace] = []
        self._faces_visible = False
        self._crop: CropSelection | None = None
        self.alignment_grid = False
        self.fit_poster = False
        self.fit_preview = False
        self.message = ""

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def offset(self) -> QPointF:
        return QPointF(self._offset)

    @property
    def faces_visible(self) -> bool:
        return self._faces_visible

    def set_faces(self, faces: list[PhotoFace]) -> None:
        self._faces = list(faces)
        self.update()

    def set_faces_visible(self, visible: bool) -> None:
        self._faces_visible = visible
        self.update()

    def set_crop(self, crop: CropSelection | None) -> None:
        self._crop = crop
        self.update()

    def display_rect(self) -> QRectF:
        """The displayed image bounds in widget coordinates."""
        return QRectF(
            *image_rect(
                (self._image.width(), self._image.height()),
                (self.width(), self.height()),
                self._fit_scale() * self._zoom,
                (self._offset.x(), self._offset.y()),
            )
        )

    def scale_percent(self, source_width: int = 0) -> int:
        """The size shown, as a percentage of the image's own pixels (100 = one to one)."""
        preview_scale = self._image.width() / source_width if source_width else 1.0
        return round(
            self._fit_scale() * self._zoom * self.devicePixelRatioF() * preview_scale * 100
        )

    def face_rects(self) -> list[tuple[PhotoFace, QRectF]]:
        """The faces drawn, each with its box in widget points (none while boxes are off)."""
        if not self._faces_visible or self._image.isNull():
            return []
        image = image_rect(
            (self._image.width(), self._image.height()),
            (self.width(), self.height()),
            self._fit_scale() * self._zoom,
            (self._offset.x(), self._offset.y()),
        )
        return [(face, QRectF(*face_rect(face.box, image))) for face in self._faces]

    def face_at(self, pos: QPointF) -> int | None:
        """The id of the drawn face box under ``pos``, if any."""
        for face, rect in reversed(self.face_rects()):
            if rect.contains(pos):
                return face.face_id
        return None

    def set_image(self, image: QImage, message: str = "", keep_view: bool = False) -> None:
        self._image = image
        self._scaled = None
        self.message = message
        if not keep_view:
            self._zoom = 1.0
            self._offset = QPointF(0, 0)
        self.update()
        self.viewChanged.emit()

    def _fit_scale(self) -> float:
        """Logical pixels per image pixel at fit."""
        if self._image.isNull() or self.width() <= 0 or self.height() <= 0:
            return 1.0
        dpr = self.devicePixelRatioF()
        fit = min(self.width() / self._image.width(), self.height() / self._image.height())
        return fit if self.fit_poster or self.fit_preview else min(fit, 1 / dpr)

    def _clamp(self) -> None:
        scale = self._fit_scale() * self._zoom
        limit_x = max(0.0, (self._image.width() * scale - self.width()) / 2)
        limit_y = max(0.0, (self._image.height() * scale - self.height()) / 2)
        self._offset = QPointF(
            max(-limit_x, min(limit_x, self._offset.x())),
            max(-limit_y, min(limit_y, self._offset.y())),
        )

    def set_zoom(self, zoom: float, anchor: QPointF | None = None) -> None:
        """Zoom to ``zoom`` (1.0 = fit), keeping the image point under ``anchor`` fixed."""
        if self._image.isNull() or self.fit_poster:
            return
        zoom = max(1.0, min(MAX_ZOOM, zoom))
        old_scale = self._fit_scale() * self._zoom
        new_scale = self._fit_scale() * zoom
        centre = QPointF(self.width() / 2, self.height() / 2)
        anchor = anchor if anchor is not None else centre
        # The image point under the anchor, then where the centre must go to keep it there.
        point = (anchor - centre - self._offset) / old_scale
        self._offset = anchor - centre - point * new_scale
        was_fit = self._zoom <= 1.0
        self._zoom = zoom
        self._clamp()
        self.update()
        self.viewChanged.emit()
        if was_fit and zoom > 1.0:
            self.zoomed_in.emit()

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        self.set_zoom(self._zoom * factor, anchor)

    def reset_view(self) -> None:
        self.set_zoom(1.0)
        self._offset = QPointF(0, 0)
        self.update()

    def pan_by(self, delta: QPointF) -> None:
        self._offset += delta
        self._clamp()
        self.update()

    def resizeEvent(self, event) -> None:
        self._scaled = None
        self._clamp()
        super().resizeEvent(event)
        self.viewChanged.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        if steps:
            self.zoom_by(1.25**steps, event.position())
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._crop is not None and self._crop.press(event.position(), self.display_rect()):
                event.accept()
                return
            self._press_at = event.position()
        pan_button = event.button() == Qt.MouseButton.LeftButton or (
            self._crop is not None and event.button() == Qt.MouseButton.MiddleButton
        )
        if pan_button and self._zoom > 1.0:
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._crop is not None and self._crop.move(event.position(), self.display_rect()):
            self.update()
            self.crop_changed.emit()
            event.accept()
        elif self._drag_from is not None:
            self.pan_by(event.position() - self._drag_from)
            self._drag_from = event.position()
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._crop is not None and self._crop.release(event.position(), self.display_rect()):
                self.update()
                self.crop_changed.emit()
                event.accept()
                return
            press, self._press_at = self._press_at, None
            if press is not None and (event.position() - press).manhattanLength() <= CLICK_SLOP:
                face_id = self.face_at(event.position())
                if face_id is not None:
                    self.faceClicked.emit(face_id, event.globalPosition().toPoint())
        if self._drag_from is not None and event.button() in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.MiddleButton,
        ):
            self._drag_from = None
            self.unsetCursor()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._zoom > 1.0:
                self.reset_view()
            else:
                self.set_zoom(3.0, event.position())
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.tokens().photo_canvas))
        if self._image.isNull():
            if self.message:
                painter.setPen(QColor(theme.tokens().photo_overlay_text))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        if self._zoom > 1.0:
            scale = self._fit_scale() * self._zoom
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.translate(
                self.width() / 2 + self._offset.x(), self.height() / 2 + self._offset.y()
            )
            painter.scale(scale, scale)
            painter.drawImage(
                QPointF(-self._image.width() / 2, -self._image.height() / 2), self._image
            )
            painter.resetTransform()
        else:
            self._paint_fitted(painter)
        self._paint_faces(painter)
        if self.alignment_grid:
            rect = self.display_rect()
            painter.setPen(QPen(QColor(255, 255, 255, 175), 1))
            for fraction in (1 / 3, 2 / 3):
                x = rect.left() + rect.width() * fraction
                y = rect.top() + rect.height() * fraction
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        if self._crop is not None:
            self._crop.paint(painter, self.display_rect())

    def _paint_fitted(self, painter: QPainter) -> None:
        dpr = self.devicePixelRatioF()
        if self._scaled is None:
            target = QSize(round(self.width() * dpr), round(self.height() * dpr))
            size = self._image.size()
            if (
                self.fit_poster
                or self.fit_preview
                or size.width() > target.width()
                or size.height() > target.height()
            ):
                size = size.scaled(target, Qt.AspectRatioMode.KeepAspectRatio)
            scaled = self._image.scaled(
                size,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._scaled = QPixmap.fromImage(scaled)
            self._scaled.setDevicePixelRatio(dpr)
        w = self._scaled.width() / dpr
        h = self._scaled.height() / dpr
        rect = QRect(
            round((self.width() - w) / 2), round((self.height() - h) / 2), round(w), round(h)
        )
        painter.drawPixmap(rect, self._scaled)

    def _paint_faces(self, painter: QPainter) -> None:
        """Each face's box, with its name (or "Unnamed") under it: confirmed names solid in
        the viewer's accent, auto names and Unnamed lighter on a translucent shade."""
        accent = QColor(theme.tokens().photo_accent)
        metrics = painter.fontMetrics()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for face, rect in self.face_rects():
            confirmed = face.assignment == "confirmed"
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_SHADE, 4))  # keeps the box visible on light and dark photos
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QPen(accent, 2))
            painter.drawRoundedRect(rect, 3, 3)
            text = metrics.elidedText(
                face.name or "Unnamed", Qt.TextElideMode.ElideRight, max(120, round(rect.width()))
            )
            label = QRectF(0, 0, metrics.horizontalAdvance(text) + 12, metrics.height() + 4)
            label.moveCenter(QPointF(rect.center().x(), 0))
            label.moveTop(min(rect.bottom() + 4, self.height() - label.height()))
            if confirmed:
                fill, ink = accent, QColor(theme.tokens().photo_canvas)
            else:
                fill, ink = _SHADE, _LIGHT_INK
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(label, label.height() / 2, label.height() / 2)
            painter.setPen(ink)
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, text)


class _Stage(QWidget):
    """The photo area. It tells the viewer when it resizes so the overlay can be laid out."""

    resized = Signal()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class _OverlayBar(QWidget):
    """The viewer's top bar: translucent ``photo_overlay`` over the photo."""

    def paintEvent(self, event) -> None:
        colour = QColor(theme.tokens().photo_overlay)
        colour.setAlpha(235)
        QPainter(self).fillRect(self.rect(), colour)


class _OverlayButton(QPushButton):
    """A button over the photo. Left and Right stay the viewer's, even while it has the focus."""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            event.ignore()
        else:
            super().keyPressEvent(event)


def _rgba(hex_colour: str, alpha: float) -> str:
    c = QColor(hex_colour)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


class PhotoViewer(QWidget):
    closed = Signal(int)  # row that was showing
    photoShown = Signal(int)  # photo id: a new photo is showing, its faces are wanted
    faceClicked = Signal(int, QPoint)  # face id, global position of the click

    def __init__(
        self,
        parent=None,
        *,
        thumbs_root: Path | None = None,
        posters: VideoPosters | None = None,
        library_copy_action: Callable[[Path], tuple[str, bool] | None] | None = None,
        navigate_to_copy: Callable[[Path], None] | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self._editor: ImageEditor | None = None
        self._library_copy_action = library_copy_action
        self._navigate_to_copy = navigate_to_copy
        self.setWindowTitle("Imagory Viewer")
        self.resize(1000, 700)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.stage = _Stage(self)
        self.stage.setObjectName("viewer-stage")
        self.canvas = ImageCanvas(self.stage)
        self.bar = _OverlayBar(self.stage)
        self.back_button = self._button("arrow-left", "Back", "Back to the grid (Esc)")
        self.back_button.clicked.connect(self.close)
        self.status = QLabel(self.bar)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # A long file name is cut off rather than making the window wider.
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.faces_button = self._button("scan-face", "Faces", "Show or hide face boxes (F)")
        self.faces_button.setCheckable(True)
        self.faces_button.toggled.connect(self.set_faces_visible)
        self.faces_button.hide()  # only while the photo has faces
        self.zoom_out_button = self._button("minus", "Zoom out", "Zoom out (-)")
        self.zoom_out_button.clicked.connect(lambda: self.canvas.zoom_by(0.8))
        self.zoom_label = QLabel(self.bar)
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_in_button = self._button("plus", "Zoom in", "Zoom in (+)")
        self.zoom_in_button.clicked.connect(lambda: self.canvas.zoom_by(1.25))
        self.play_button = self._button(
            "media-play", "Play video", "Play in a separate window (Space)"
        )
        self.play_button.setText("Play")
        self.play_button.clicked.connect(self._play_video)
        self.play_button.hide()
        self.edit_button = self._button("pencil", "Edit photo", "Edit photo (E)")
        self.edit_button.setParent(self.stage)
        self.edit_button.setProperty("overlay", "primary")
        self.edit_button.setText("Edit")
        self.edit_button.clicked.connect(self._start_editor)
        self.edit_button.hide()
        self.info_button = self._button("info", "Details", "Show or hide the details (I)")
        self.info_button.setCheckable(True)
        self.info_button.toggled.connect(self.set_info_visible)
        self.more_button = self._button("ellipsis", "More", "More actions")
        self.more_menu = QMenu(self.more_button)
        self.reveal_action = self.more_menu.addAction("Show in folder")
        self.reveal_action.triggered.connect(self._reveal_current)
        self.more_button.clicked.connect(self._show_more_menu)
        self.previous_button = self._button("chevron-left", "Previous item", "Previous (Left)")
        self.next_button = self._button("chevron-right", "Next item", "Next (Right)")
        for arrow, step in ((self.previous_button, -1), (self.next_button, 1)):
            arrow.setParent(self.stage)
            arrow.setProperty("overlay", "arrow")
            arrow.setFixedSize(ARROW_SIZE, ARROW_SIZE)
            arrow.clicked.connect(lambda _=False, step=step: self._step(step))
        self.info_panel = InfoPanel(self, on_photo=True)
        self.info_panel.hide()
        self.info_panel.reveal_requested.connect(lambda loc: show_in_explorer(full_path(loc)))
        bar = QHBoxLayout(self.bar)
        bar.setContentsMargins(8, 0, 8, 0)
        bar.setSpacing(4)
        bar.addWidget(self.back_button)
        bar.addWidget(self.status, 1)
        bar.addWidget(self.faces_button)
        bar.addWidget(self.zoom_out_button)
        bar.addWidget(self.zoom_label)
        bar.addWidget(self.zoom_in_button)
        bar.addWidget(self.play_button)
        bar.addWidget(self.info_button)
        bar.addWidget(self.more_button)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        body = self._body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.stage, 1)
        body.addWidget(self.info_panel)
        self._layout.addLayout(body, 1)
        self._conn: sqlite3.Connection | None = None
        self._full_loaded = False
        self._path: Path | None = None
        self._thumbs_root = thumbs_root
        self._is_video = False
        self._playback: VideoPlaybackWindow | None = None
        self._posters = posters if posters is not None else VideoPosters(self)
        self._poster_path: Path | None = None
        self._posters.ready.connect(self._poster_ready)
        self._movie: QMovie | None = None
        self.canvas.zoomed_in.connect(self._load_full_resolution)
        self.canvas.faceClicked.connect(self.faceClicked)
        self.canvas.viewChanged.connect(self._update_zoom_label)
        self.stage.resized.connect(self._layout_overlay)
        self._photos: list[GridPhoto] = []
        self._sources: dict[int, Source] = {}
        self._row = -1
        self._token = 0
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._signals = _Signals()
        self._signals.loaded.connect(self._on_loaded)
        self._signals.poster_missing.connect(self._request_poster)
        self._setup_overlay()
        self._restyle()
        self._update_zoom_label()
        for toggle in (self.info_button, self.faces_button):
            toggle.toggled.connect(lambda _checked: self._restyle())

    # --- overlay: the bar and the arrows fade out when nothing happens ---------------------

    def _button(self, icon_name: str | None, name: str, tip: str) -> QPushButton:
        button = _OverlayButton(self.bar)
        button.setProperty("overlay", "button")
        button.setProperty("icon_name", icon_name)
        button.setToolTip(tip)
        button.setAccessibleName(name)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click keeps the keys in the viewer
        return button

    def _overlay_widgets(self) -> tuple[QWidget, ...]:
        return (self.bar, self.previous_button, self.next_button)

    def _setup_overlay(self) -> None:
        self._effects = []
        for widget in self._overlay_widgets():
            effect = QGraphicsOpacityEffect(widget)
            widget.setGraphicsEffect(effect)
            self._effects.append(effect)
        for widget in (self.stage, self.canvas, self.bar, *self.stage.findChildren(QPushButton)):
            widget.setMouseTracking(True)
            widget.installEventFilter(self)
        self._shown = True  # the overlay is on screen (it stays until its fade-out ends)
        self._fade = QPropertyAnimation(self, b"overlay_opacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.finished.connect(self._on_fade_finished)
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(IDLE_MS)
        self._idle.timeout.connect(self._fade_out)

    def _get_overlay_opacity(self) -> float:
        return self._effects[0].opacity()

    def _set_overlay_opacity(self, value: float) -> None:
        for effect in self._effects:
            effect.setOpacity(value)

    overlay_opacity = Property(float, _get_overlay_opacity, _set_overlay_opacity)

    @property
    def overlay_shown(self) -> bool:
        """The overlay is on screen and not fading out."""
        return self._shown and self._fade.endValue() != 0.0

    def wake_overlay(self) -> None:
        """Bring the overlay back and restart the two-second wait. Any input calls this."""
        if self._is_video or self._editor is not None:
            self._idle.stop()
            self._fade.stop()
            self.overlay_opacity = 1.0
            self._shown = True
            self._update_overlay_visibility()
            return
        self._idle.start()
        if self.overlay_shown:
            return
        self._shown = True
        self._update_overlay_visibility()
        self._animate_to(1.0)

    def _animate_to(self, target: float) -> None:
        self._fade.stop()
        self._fade.setStartValue(self.overlay_opacity)
        self._fade.setEndValue(target)
        self._fade.start()

    def _fade_out(self) -> None:
        focus = self.window().focusWidget()
        used = any(
            w.underMouse() or w is focus or w.isAncestorOf(focus) for w in self._overlay_widgets()
        )
        if used or self.more_menu.isVisible():
            self._idle.start()  # the user is using it
            return
        self._animate_to(0.0)

    def focusNextPrevChild(self, forward: bool) -> bool:
        self.wake_overlay()  # Tab reaches the overlay's buttons, so they have to be there
        return super().focusNextPrevChild(forward)

    def _on_fade_finished(self) -> None:
        if self._fade.endValue() == 0.0:
            self._shown = False
            self._update_overlay_visibility()

    def _update_overlay_visibility(self) -> None:
        self.bar.setVisible(self._shown)
        arrows = self._shown and self._editor is None
        self.previous_button.setVisible(arrows and self._row > 0)
        self.next_button.setVisible(arrows and self._row < len(self._photos) - 1)

    def _layout_overlay(self) -> None:
        width, height = self.stage.width(), self.stage.height()
        bar_height = max(BAR_HEIGHT, self.bar.sizeHint().height() + 8)
        top = bar_height if self._is_video else 0
        bottom = bar_height if self._editor is not None else 0
        self.canvas.setGeometry(0, top, width, max(0, height - top - bottom))
        edit_width = 0
        if not self.edit_button.isHidden():
            size = self.edit_button.sizeHint()
            edit_width = size.width() + 12
            self.edit_button.setGeometry(
                width - size.width() - 6,
                (bar_height - size.height()) // 2,
                size.width(),
                size.height(),
            )
        self.bar.setGeometry(
            0, max(0, height - bottom) if bottom else 0, max(0, width - edit_width), bar_height
        )
        middle = (height + top - ARROW_SIZE) // 2
        self.previous_button.move(16, middle)
        self.next_button.move(width - ARROW_SIZE - 16, middle)
        for widget in self._overlay_widgets():
            widget.raise_()
        self.edit_button.raise_()

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.FocusIn and isinstance(obj, QPushButton):
            self.wake_overlay()
        if event.type() in (
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
        ):
            self.wake_overlay()
        return False

    def _restyle(self) -> None:
        """Icons and colours from the photo tokens; run again when the theme changes."""
        t = theme.tokens()
        ink = t.photo_overlay_text
        self.stage.setStyleSheet(
            f"QWidget#viewer-stage {{ background-color: {t.photo_canvas}; }}"
            f"QPushButton[overlay] {{ background: transparent; color: {ink}; border: none;"
            f" border-radius: 6px; padding: 0 8px; min-height: 32px; min-width: 16px; }}"
            f"QPushButton[overlay]:hover {{ background: {_rgba(ink, 0.14)}; }}"
            f"QPushButton[overlay]:pressed {{ background: {_rgba(ink, 0.24)}; }}"
            f"QPushButton[overlay]:checked {{ background: {_rgba(t.photo_accent, 0.28)};"
            f" color: {t.photo_accent}; }}"
            f"QPushButton[overlay]:focus {{ border: 2px solid {t.photo_accent};"
            f" padding: 0 6px; }}"
            f"QPushButton[overlay]:disabled {{ color: {_rgba(ink, 0.4)}; }}"
            f'QPushButton[overlay="primary"] {{ background: {t.photo_overlay};'
            f" border: 1px solid {_rgba(ink, 0.4)}; padding: 0 10px; }}"
            f'QPushButton[overlay="primary"]:hover {{'
            f" background: {_rgba(t.photo_overlay, 0.85)}; }}"
            f'QPushButton[overlay="primary"]:focus {{ border: 2px solid {t.photo_accent};'
            f" padding: 0 9px; }}"
            f'QPushButton[overlay="arrow"] {{ background: {_rgba(t.photo_overlay, 0.82)};'
            f" border-radius: {ARROW_SIZE // 2}px; padding: 0; }}"
            f'QPushButton[overlay="arrow"]:hover {{ background: {t.photo_overlay}; }}'
            f'QPushButton[overlay="arrow"]:focus {{ padding: 0; }}'
            f"QLabel {{ background: transparent; color: {ink}; }}"
        )
        for button in self.stage.findChildren(QPushButton):
            name = button.property("icon_name")
            if name is None:
                continue
            size = 22 if button.property("overlay") == "arrow" else 18
            colour = t.photo_accent if button.isChecked() else ink
            button.setIcon(button_icon(name, colour, t.text_disabled, size))
        if self._editor is not None:
            self._editor.restyle_icons()
        self._layout_overlay()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(
            self, "stage"
        ):
            self._restyle()

    def _update_zoom_label(self) -> None:
        width = self._editor.displayed_width() if self._editor is not None else 0
        self.zoom_label.setText(f"{self.canvas.scale_percent(width)}%")

    def _step(self, step: int) -> None:
        if 0 <= self._row + step < len(self._photos):
            self._go(self._row + step)

    def _show_more_menu(self) -> None:
        self.reveal_action.setEnabled(self._path is not None)
        self.more_menu.popup(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def _reveal_current(self) -> None:
        if self._path is not None:
            show_in_explorer(self._path)

    def set_connection(self, conn: sqlite3.Connection | None) -> None:
        """The database the info panel reads from (read-only use)."""
        self._conn = conn

    def set_info_visible(self, visible: bool) -> None:
        if self._editor is not None:
            return
        self.info_panel.setVisible(visible)
        if self.info_button.isChecked() != visible:
            self.info_button.setChecked(visible)
        if visible:
            self._refresh_info()

    def _refresh_info(self) -> None:
        if not self.info_panel.isHidden() and 0 <= self._row < len(self._photos):
            info = None
            if self._conn is not None:
                photo = self._photos[self._row]
                info = db.photo_info(self._conn, photo.photo_id, photo.file_id)
            self.info_panel.set_info(info)

    @property
    def row(self) -> int:
        return self._row

    @property
    def photos(self) -> list[GridPhoto]:
        return self._photos

    def current_photo_id(self) -> int | None:
        return self._photos[self._row].photo_id if 0 <= self._row < len(self._photos) else None

    def current_grid_key(self) -> int | None:
        return self._photos[self._row].grid_key if 0 <= self._row < len(self._photos) else None

    def rebind(self, photos: list[GridPhoto], row: int) -> None:
        """Point at a reloaded grid list, where the photo showing is now at ``row``."""
        self._photos = photos
        self._row = row
        photo = photos[row]
        if self._is_video:
            source = self._sources.get(photo.source_id)
            if source is None or self._path != Path(source.root_path) / photo.relative_path:
                self._go(row)
                return
        self._update_overlay_visibility()
        self._update_status(photo)
        self._refresh_info()

    def set_faces(self, faces: list[PhotoFace]) -> None:
        """The showing photo's face boxes, drawn while F or the Faces button has them on."""
        if self._is_video:
            faces = []
        self.canvas.set_faces(faces)
        self.faces_button.setVisible(bool(faces) and self._editor is None)

    def set_faces_visible(self, visible: bool) -> None:
        self.canvas.set_faces_visible(visible and self._editor is None)
        if self.faces_button.isChecked() != visible:
            self.faces_button.setChecked(visible)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._leave_editor():
            event.ignore()
            return
        super().closeEvent(event)
        self._token += 1
        self._pool.clear()
        self._stop_motion()
        self._idle.stop()
        self.closed.emit(self._row)

    def show_photo(self, photos: list[GridPhoto], sources: dict[int, Source], row: int) -> bool:
        if not self._leave_editor():
            return False
        self._photos = photos
        self._sources = sources
        self.set_faces_visible(False)  # boxes start off each time the viewer opens
        self._go(row)
        self.wake_overlay()
        self.setFocus()
        return True

    def _go(self, row: int) -> None:
        if not self._photos or not self._leave_editor():
            return
        self._stop_motion()
        self.edit_button.hide()
        self._row = max(0, min(row, len(self._photos) - 1))
        self._update_overlay_visibility()
        photo = self._photos[self._row]
        self._is_video = photo.format == VIDEO_FORMAT
        self.canvas.fit_poster = self._is_video
        self._layout_overlay()
        self.wake_overlay()
        for widget in (self.zoom_out_button, self.zoom_label, self.zoom_in_button):
            widget.setVisible(not self._is_video)
        self._update_status(photo)
        self._refresh_info()
        self.set_faces([])
        if not self._is_video:
            self.photoShown.emit(photo.photo_id)
        self._token += 1
        self._pool.clear()
        self._full_loaded = False
        source = self._sources.get(photo.source_id)
        self.play_button.setVisible(self._is_video and source is not None)
        if source is None:
            self._path = None
            self.canvas.set_image(QImage(), "This item's source was removed.")
            return
        path = self._path = Path(source.root_path).joinpath(*photo.relative_path.split("/"))
        if self._is_video:
            self._show_video_poster(path, photo.content_hash)
            return
        screen = self._preview_size()
        self.canvas.set_image(QImage(), "Loading…")
        self._pool.start(
            _LoadTask(
                self._signals,
                self._token,
                path,
                (screen.width(), screen.height()),
            )
        )

    def _preview_size(self) -> QSize:
        screen = self.screen()
        return screen.size() * self.devicePixelRatioF() if screen else QSize(2048, 2048)

    def _start_editor(self) -> None:
        if self._path is None or self.edit_button.isHidden() or self._editor is not None:
            return
        from imagory.ui.image_editor import ImageEditor

        self._token += 1
        self._pool.clear()
        self.canvas.set_faces_visible(False)
        self.canvas.fit_preview = True
        self.canvas.set_image(QImage())
        self.edit_button.hide()
        self.faces_button.hide()
        source_roots = tuple(Path(source.root_path) for source in self._sources.values())
        self._editor = ImageEditor(
            self,
            self.canvas,
            self._path,
            self._pool,
            self._preview_size(),
            source_roots=source_roots,
            library_copy_action=self._library_copy_action,
            navigate_to_copy=self._navigate_to_copy,
        )
        self._editor.close_requested.connect(self._close_editor)
        self._layout.insertWidget(0, self._editor)
        self._body.addWidget(self._editor.tools)
        self._layout_editor_tools()
        self.info_panel.hide()
        for button in (self.back_button, self.info_button, self.more_button):
            button.hide()
        self._layout_overlay()
        self.wake_overlay()
        self._editor.close_button.setFocus()

    def _leave_editor(self) -> bool:
        editor = self._editor
        if editor is None:
            return True
        if not editor.can_leave():
            return False
        self._editor = None
        self.canvas.fit_preview = False
        self._pool.clear()
        self._layout.removeWidget(editor)
        self._body.removeWidget(editor.tools)
        self._body.setDirection(QHBoxLayout.Direction.LeftToRight)
        editor.finish()
        for button in (self.back_button, self.info_button, self.more_button):
            button.show()
        self.info_panel.setVisible(self.info_button.isChecked())
        self.canvas.set_faces_visible(self.faces_button.isChecked())
        return True

    def update_library_copy_action(self) -> None:
        if self._editor is not None:
            self._editor.update_library_copy_action()

    def _close_editor(self) -> None:
        if self._leave_editor():
            self.setFocus()
            self._go(self._row)

    def _layout_editor_tools(self) -> None:
        if self._editor is not None:
            dock_below = self.width() < self._editor.sidebar_width + 440
            self._body.setDirection(
                QHBoxLayout.Direction.TopToBottom
                if dock_below
                else QHBoxLayout.Direction.LeftToRight
            )
            self._editor.dock_tools(dock_below, self.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_editor_tools()

    def _show_video_poster(self, path: Path, content_hash: str | None) -> None:
        self.canvas.set_image(QImage(), "Press Play to view this video.")
        if self._thumbs_root is not None:
            self._pool.start(
                _LoadTask(
                    self._signals, self._token, path, None, poster=(self._thumbs_root, content_hash)
                )
            )

    def _request_poster(self, token: int, poster: VideoPoster) -> None:
        if token == self._token:
            self._poster_path = poster.destination
            self._posters.request(poster, self)

    def _poster_ready(self, path: Path, success: bool) -> None:
        if success and path == self._poster_path:
            self._pool.start(_LoadTask(self._signals, self._token, path, None))

    def _play_video(self) -> None:
        path = self._path
        if not self._is_video or path is None:
            return
        if self._playback is None:
            try:
                from imagory.ui.video_player import VideoPlaybackWindow
            except ImportError as exc:
                log.warning("Could not load the video player: %s", exc)
                self.canvas.set_image(
                    QImage(),
                    "Cannot play this video.\nThe playback components could not be loaded.",
                )
                return
            self._playback = VideoPlaybackWindow(self.parentWidget())
            self._playback.closed.connect(self._return_from_playback)
        self._playback.play(path)

    def _return_from_playback(self, path: Path) -> None:
        if self.isVisible() and not self.isMinimized():
            self.activateWindow()
            target = self.play_button if path == self._path and self._is_video else self
            target.setFocus()

    @property
    def playback_path(self) -> Path | None:
        return self._playback.path if self._playback is not None else None

    def close_playback(self) -> None:
        if self._playback is not None:
            self._playback.close()

    def _start_movie(self, path: Path) -> None:
        movie = QMovie(str(path), b"webp", self)
        self._movie = movie

        def show_frame(_number: int) -> None:
            if movie is self._movie:
                self.canvas.set_image(movie.currentImage(), keep_view=True)

        movie.frameChanged.connect(show_frame)
        movie.start()

    def _stop_motion(self) -> None:
        if self._movie is not None:
            movie, self._movie = self._movie, None
            movie.stop()
            movie.deleteLater()
        self._poster_path = None
        self._posters.discard(self)

    def _load_full_resolution(self) -> None:
        """Zoomed past fit: decode the whole image so zooming shows real detail."""
        path = self._path
        if self._is_video or self._full_loaded or path is None or self._editor is not None:
            return
        self._full_loaded = True
        self._pool.start(_LoadTask(self._signals, self._token, path, None))

    def _update_status(self, photo: GridPhoto) -> None:
        dims = f"{photo.width} × {photo.height}" if photo.width else "unknown size"
        source = self._sources.get(photo.source_id)
        label = source.label if source else "removed source"
        self.status.setText(
            f"{display_name(photo)}  ·  {dims}  ·  {format_date(photo.taken_at_local)} "
            f"({photo.date_source or 'unknown'})  ·  {label}  ·  "
            f"{self._row + 1} of {len(self._photos)}"
        )
        self.status.setToolTip(photo.relative_path)

    def _on_loaded(self, token: int, image: QImage, error: str, full: bool, animated: bool) -> None:
        if token != self._token:
            return  # the user already moved on
        if self._is_video:
            if not image.isNull():
                self.canvas.set_image(image)
        elif full:
            if not image.isNull():
                self.canvas.set_image(image, keep_view=True)
        elif image.isNull():
            self.canvas.set_image(QImage(), f"Cannot open this photo.\n{error}")
        else:
            self.canvas.set_image(image)
            self.edit_button.setVisible(not animated)
            self._layout_overlay()
            if animated and self._path is not None and self._photos[self._row].format == "WEBP":
                self._full_loaded = True  # the movie supplies full-resolution frames
                self._start_movie(self._path)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        self.wake_overlay()
        key = event.key()
        if key == Qt.Key.Key_Escape and self._editor is not None:
            self._close_editor()
        elif key in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace, Qt.Key.Key_Back):
            self.close()
        elif key == Qt.Key.Key_Right:
            if self._row < len(self._photos) - 1:
                self._go(self._row + 1)
        elif key == Qt.Key.Key_Left:
            if self._row > 0:
                self._go(self._row - 1)
        elif key == Qt.Key.Key_Space and self._is_video:
            self._play_video()
        elif key == Qt.Key.Key_E and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self._start_editor()
        elif self._is_video and key in (
            Qt.Key.Key_Plus,
            Qt.Key.Key_Equal,
            Qt.Key.Key_Minus,
            Qt.Key.Key_0,
            Qt.Key.Key_F,
        ):
            return
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.canvas.zoom_by(1.25)
        elif key == Qt.Key.Key_Minus:
            self.canvas.zoom_by(0.8)
        elif key == Qt.Key.Key_0:
            self.canvas.reset_view()
        elif key == Qt.Key.Key_I:
            self.set_info_visible(self.info_panel.isHidden())
        elif key == Qt.Key.Key_F:
            self.set_faces_visible(not self.canvas.faces_visible)
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.BackButton:
            self.close()
        else:
            super().mouseReleaseEvent(event)
