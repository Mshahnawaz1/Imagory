"""On-demand editing controls and crop selection for the photo viewer."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from PIL import Image
from PySide6.QtCore import (
    QObject,
    QPointF,
    QRectF,
    QRunnable,
    QSize,
    QSizeF,
    QStandardPaths,
    Qt,
    QThreadPool,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
    QUndoCommand,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from imagory.image_editing import (
    FORMATS,
    Edit,
    EditPreview,
    Edits,
    Size,
    load_edit_preview,
    on_white,
    render_edits,
    save_edited_copy,
)
from imagory.ui.dialogs import confirm_destructive, set_tone
from imagory.ui.images import pil_to_qimage

if TYPE_CHECKING:
    from imagory.ui.viewer import ImageCanvas

log = logging.getLogger(__name__)

_RATIOS = ("Free", "Original", "1:1", "4:3", "3:2", "4:5", "16:9")
_CORNERS = ((-1, -1), (1, -1), (-1, 1), (1, 1))
_HANDLE = 9


class CropSelection:
    """A rectangle in full-resolution pixels of the current, oriented edit."""

    def __init__(self, size: Size) -> None:
        self.width, self.height = size
        self.ratio: float | None = None
        self.rect = QRectF()
        self._ratio_area = QRectF(
            self.width * 0.05, self.height * 0.05, self.width * 0.9, self.height * 0.9
        )
        self._press: QPointF | None = None
        self._start = QRectF()
        self._corner = (0, 0)
        self.set_ratio(None)

    def set_ratio(self, ratio: float | None) -> None:
        area = self._ratio_area
        self.ratio = ratio
        self.rect = QRectF(area)
        if ratio is not None:
            width = min(area.width(), area.height() * ratio)
            self.rect.setSize(QSizeF(width, width / ratio))
            self.rect.moveCenter(area.center())

    @staticmethod
    def _point(rect: QRectF, corner: tuple[int, int]) -> QPointF:
        x, y = corner
        return QPointF(
            rect.left() if x < 0 else rect.right(), rect.top() if y < 0 else rect.bottom()
        )

    def _canvas_rect(self, image: QRectF) -> QRectF:
        sx, sy = image.width() / self.width, image.height() / self.height
        rect = self.rect
        return QRectF(
            image.left() + rect.left() * sx,
            image.top() + rect.top() * sy,
            rect.width() * sx,
            rect.height() * sy,
        )

    def _image_point(self, point: QPointF, image: QRectF) -> QPointF:
        return QPointF(
            (point.x() - image.left()) * self.width / image.width(),
            (point.y() - image.top()) * self.height / image.height(),
        )

    def press(self, point: QPointF, image: QRectF) -> bool:
        if image.isEmpty():
            return False
        rect = self._canvas_rect(image)
        corner = min(_CORNERS, key=lambda c: (point - self._point(rect, c)).manhattanLength())
        if (point - self._point(rect, corner)).manhattanLength() <= _HANDLE * 1.5:
            self._corner = corner
        elif rect.contains(point):
            self._corner = (0, 0)
        else:
            return False
        self._press = self._image_point(point, image)
        self._start = QRectF(self.rect)
        return True

    def move(self, point: QPointF, image: QRectF) -> bool:
        if self._press is None or image.isEmpty():
            return False
        delta = self._image_point(point, image) - self._press
        x, y = self._corner
        if not x:
            self.rect.moveTo(
                min(self.width - self.rect.width(), max(0.0, self._start.left() + delta.x())),
                min(self.height - self.rect.height(), max(0.0, self._start.top() + delta.y())),
            )
        else:
            anchor = self._point(self._start, (-x, -y))
            limit_x = anchor.x() if x < 0 else self.width - anchor.x()
            limit_y = anchor.y() if y < 0 else self.height - anchor.y()
            width = self._start.width() + x * delta.x()
            height = self._start.height() + y * delta.y()
            if self.ratio is None:
                width = max(0.0, min(limit_x, width))
                height = max(0.0, min(limit_y, height))
            else:
                ratio = self.ratio
                height = max(
                    0.0, min(limit_y, limit_x / ratio, (width * ratio + height) / (ratio**2 + 1))
                )
                width = height * ratio
            self.rect = QRectF(anchor, anchor + QPointF(x * width, y * height)).normalized()
        return True

    def release(self, point: QPointF, image: QRectF) -> bool:
        handled = self.move(point, image)
        if handled and not self.rect.isEmpty():
            self._ratio_area = QRectF(self.rect)
        self._press = None
        return handled

    def bounds(self) -> tuple[int, int, int, int] | None:
        left, top = round(self.rect.left()), round(self.rect.top())
        right, bottom = round(self.rect.right()), round(self.rect.bottom())
        return (left, top, right, bottom) if right > left and bottom > top else None

    def paint(self, painter: QPainter, image: QRectF) -> None:
        rect = self._canvas_rect(image)
        shade = QPainterPath()
        shade.addRect(image)
        shade.addRect(rect)
        painter.fillPath(shade, QColor(0, 0, 0, 145))
        painter.setPen(QPen(Qt.GlobalColor.white, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        for corner in _CORNERS:
            point = self._point(rect, corner)
            box = QRectF(point.x() - _HANDLE / 2, point.y() - _HANDLE / 2, _HANDLE, _HANDLE)
            painter.fillRect(box, Qt.GlobalColor.white)
            painter.setPen(QPen(QColor("#404040"), 1))
            painter.drawRect(box)


class _Result(QObject):
    finished = Signal(object, str)


class _EditCommand(QUndoCommand):
    def __init__(self, editor: ImageEditor, edits: Edits, label: str) -> None:
        super().__init__(label)
        self.editor, self.before, self.after = editor, editor.edits, edits

    def redo(self) -> None:
        self.editor.show_edits(self.after)

    def undo(self) -> None:
        self.editor.show_edits(self.before)


class ImageEditor(QWidget):
    close_requested = Signal()

    def __init__(
        self, parent: QWidget, canvas: ImageCanvas, path: Path, pool: QThreadPool, limit: QSize
    ) -> None:
        super().__init__(parent)
        self.canvas, self.path, self.pool = canvas, path, pool
        self._active = True
        self.preview: EditPreview | None = None
        self._rendered: Image.Image | None = None
        self.edits: Edits = ()
        self.size: Size = (0, 0)
        self.crop: CropSelection | None = None
        self.cancellation: Event | None = None
        self.history = QUndoStack(self)
        self.history.setUndoLimit(64)
        self.history.indexChanged.connect(self._update_controls)
        self.history.cleanChanged.connect(self._update_controls)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        first, second = QHBoxLayout(), QHBoxLayout()
        root.addLayout(first)
        root.addLayout(second)
        self.crop_button = self._button(first, "Crop", self.start_crop)
        self.transforms = []
        for label, operation in (
            ("Rotate left", Image.Transpose.ROTATE_90),
            ("Rotate right", Image.Transpose.ROTATE_270),
            ("Flip horizontal", Image.Transpose.FLIP_LEFT_RIGHT),
            ("Flip vertical", Image.Transpose.FLIP_TOP_BOTTOM),
        ):
            self.transforms.append(
                self._button(first, label, lambda op=operation, name=label: self.add_edit(op, name))
            )
        self.ratios = QComboBox(self)
        self.ratios.setAccessibleName("Crop aspect ratio")
        self.ratios.addItems(_RATIOS)
        self.ratios.currentTextChanged.connect(self.change_ratio)
        first.addWidget(self.ratios)
        self.apply_button = self._button(first, "Apply crop", self.apply_crop)
        self.cancel_crop_button = self._button(first, "Cancel crop", self.end_crop)
        first.addStretch()

        self.undo_button = self._button(second, "Undo", self.history.undo)
        self.redo_button = self._button(second, "Redo", self.history.redo)
        self.reset_button = self._button(second, "Reset all", lambda: self._push((), "Reset all"))
        self.before_button = self._button(second, "Show original", self._render)
        self.before_button.setCheckable(True)
        second.addStretch()
        self.format = QComboBox(self)
        self.format.setAccessibleName("Copy format")
        self.format.addItems(FORMATS)
        self.format.setCurrentText(
            next(
                (name for name, suffixes in FORMATS.items() if path.suffix.lower() in suffixes),
                "JPEG",
            )
        )
        self.format.currentTextChanged.connect(lambda: self._render(keep_view=True))
        second.addWidget(self.format)
        self.save_button = self._button(second, "Save a copy", self.choose_destination)
        self.cancel_save_button = self._button(second, "Cancel save", self.cancel_save)
        self.close_button = self._button(second, "Close editor", self.close_requested.emit)
        self.status = QLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        for sequence, button in (
            (QKeySequence.StandardKey.Undo, self.undo_button),
            (QKeySequence.StandardKey.Redo, self.redo_button),
        ):
            shortcut = QShortcut(sequence, self)
            shortcut.activated.connect(button.click)
        self.canvas.crop_changed.connect(self._update_controls)
        self._status("Preparing photo for editing…")
        self._update_controls()
        size = min(2048, limit.width()), min(2048, limit.height())
        self._run(lambda: load_edit_preview(path, size), self._preview_ready)

    def _button(self, row: QHBoxLayout, text: str, action: Callable) -> QPushButton:
        button = QPushButton(text, self)
        button.clicked.connect(lambda: action())
        row.addWidget(button)
        return button

    def _run(self, run: Callable, finished: Callable) -> None:
        result = _Result()
        result.finished.connect(finished, Qt.ConnectionType.QueuedConnection)

        def work() -> None:
            try:
                output = run()
            except Exception as exc:
                log.exception("Photo editing failed")
                result.finished.emit(None, str(exc))
            else:
                result.finished.emit(output, "")

        self.pool.start(QRunnable.create(work))

    @Slot(object, str)
    def _preview_ready(self, preview: EditPreview | None, error: str) -> None:
        if not self._active:
            return
        self.preview = preview
        if preview is None:
            self._status(f"Could not open the editor. {error}", error=True)
        else:
            self._rendered, self.size = preview.image, preview.size
            self._render()
        self._update_controls()

    def _status(self, message: str, *, error: bool = False) -> None:
        self.status.setText(message)
        self.status.setVisible(bool(message))
        set_tone(self.status, "error" if error else "")

    def _update_controls(self) -> None:
        cropping = self.crop is not None
        saving = self.cancellation is not None
        editing = self.preview is not None and not cropping and not saving
        for widget in (self.crop_button, *self.transforms):
            widget.setVisible(not cropping)
            widget.setEnabled(editing)
        for widget in (self.ratios, self.apply_button, self.cancel_crop_button):
            widget.setVisible(cropping)
        self.apply_button.setEnabled(cropping and self.crop.bounds() is not None)
        self.undo_button.setEnabled(editing and self.history.canUndo())
        self.redo_button.setEnabled(editing and self.history.canRedo())
        self.reset_button.setEnabled(editing and bool(self.edits))
        self.before_button.setEnabled(editing and bool(self.edits))
        self.format.setEnabled(editing)
        self.save_button.setEnabled(editing)
        self.cancel_save_button.setVisible(saving)
        self.close_button.setEnabled(not saving)

    def _render(self, *, keep_view: bool = False) -> None:
        if self.preview is None or self._rendered is None:
            return
        before = self.before_button.isChecked()
        result = self.preview.image if before else self._rendered
        self.before_button.setText("Show edits" if before else "Show original")
        if self.format.currentText() == "JPEG" and result.has_transparency_data:
            result = on_white(result)
        self.canvas.set_image(pil_to_qimage(result), keep_view=keep_view)
        self._status("")

    def displayed_width(self) -> int:
        if self.preview is not None and self.before_button.isChecked():
            return self.preview.size[0]
        return self.size[0]

    def show_edits(self, edits: Edits) -> None:
        assert self.preview is not None and self._rendered is not None
        if len(edits) == len(self.edits) + 1 and edits[:-1] == self.edits:
            self._rendered, self.size = render_edits(self._rendered, self.size, edits[-1:])
        else:
            self._rendered, self.size = render_edits(self.preview.image, self.preview.size, edits)
        self.edits = edits
        self.before_button.setChecked(False)
        self._render()
        self._update_controls()

    def _push(self, edits: Edits, label: str) -> None:
        if edits != self.edits:
            self.history.push(_EditCommand(self, edits, label))

    def add_edit(self, edit: Edit, label: str) -> None:
        self._push((*self.edits, edit), label)

    def start_crop(self) -> None:
        if self.before_button.isChecked():
            self.before_button.setChecked(False)
            self._render()
        self.crop = CropSelection(self.size)
        self.ratios.setCurrentIndex(0)
        self.canvas.set_crop(self.crop)
        self._update_controls()

    def change_ratio(self, label: str) -> None:
        if self.crop is None:
            return
        if label == "Free":
            ratio = None
        elif label == "Original":
            assert self.preview is not None
            ratio = self.preview.size[0] / self.preview.size[1]
        else:
            width, height = label.split(":")
            ratio = int(width) / int(height)
        self.crop.set_ratio(ratio)
        self.canvas.update()
        self._update_controls()

    def apply_crop(self) -> None:
        if self.crop is not None and (bounds := self.crop.bounds()) is not None:
            self.end_crop()
            if bounds != (0, 0, *self.size):
                self.add_edit(bounds, "Crop")

    def end_crop(self) -> None:
        self.crop = None
        self.canvas.set_crop(None)
        self._update_controls()

    def choose_destination(self) -> None:
        if self.before_button.isChecked():
            self.before_button.setChecked(False)
            self._render()
        format_ = self.format.currentText()
        suffixes = FORMATS[format_]
        pattern = " ".join(f"*{suffix}" for suffix in suffixes)
        # Start in Pictures rather than pointing the dialog at the source folder.
        pictures = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        )
        name = pictures / f"{self.path.stem}-edited{suffixes[0]}"
        output, _ = QFileDialog.getSaveFileName(
            self,
            "Save a copy",
            str(name),
            f"{format_} ({pattern})",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if output:
            destination = Path(output)
            self.export(
                destination if destination.suffix else destination.with_suffix(suffixes[0]), format_
            )

    def export(self, destination: Path, format_: str) -> None:
        if self.preview is None or self.cancellation is not None:
            return
        cancel = self.cancellation = Event()
        path, stamp, edits = self.path, self.preview.stamp, self.edits
        self.cancel_save_button.setEnabled(True)
        self._status("Saving a copy…")
        self._update_controls()
        self._run(
            lambda: save_edited_copy(path, destination, format_, stamp, edits, cancel),
            self._save_ready,
        )

    def cancel_save(self) -> None:
        if self.cancellation is not None:
            self.cancellation.set()
            self.cancel_save_button.setEnabled(False)
            self._status("Cancelling save…")

    @Slot(object, str)
    def _save_ready(self, saved: bool, error: str) -> None:
        self.cancellation = None
        if error:
            self._status(f"Could not save a copy. {error}", error=True)
        elif saved:
            self.history.setClean()
            self._status("Copy saved.")
        else:
            self._status("Save cancelled.")
        self._update_controls()

    def can_leave(self) -> bool:
        if self.cancellation is not None:
            return False
        if not self.edits or self.history.isClean():
            return True
        return confirm_destructive(
            self,
            "Discard unsaved edits?",
            "You can return to the editor to save a copy.",
            "Discard edits",
        )

    def finish(self) -> None:
        self._active = False
        self.canvas.set_crop(None)
        self.canvas.crop_changed.disconnect(self._update_controls)
        self.history.clear()  # releases commands referring to this editor
        self.hide()
        self.deleteLater()
