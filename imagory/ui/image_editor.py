"""On-demand editing controls and crop selection for the photo viewer."""

from __future__ import annotations

import errno
import logging
import os
from collections.abc import Callable
from itertools import count
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from PIL import Image
from PySide6.QtCore import (
    QObject,
    QPointF,
    QRectF,
    QSignalBlocker,
    QSize,
    QSizeF,
    QStandardPaths,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
    QUndoCommand,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from imagory.image_editing import (
    ARROW_DIRECTIONS,
    FORMATS,
    Adjustments,
    Edit,
    EditPreview,
    Edits,
    Markup,
    Size,
    load_edit_preview,
    on_white,
    render_clipboard_image,
    render_edits,
    save_edited_copy,
)
from imagory.ui.dialogs import confirm_destructive, set_tone
from imagory.ui.fonts import role_font
from imagory.ui.icons import button_icon, icon
from imagory.ui.images import pil_to_qimage
from imagory.ui.info_panel import show_in_explorer
from imagory.ui.popups import ChoiceBox
from imagory.ui.theme import tokens

if TYPE_CHECKING:
    from imagory.ui.viewer import ImageCanvas

log = logging.getLogger(__name__)

_RATIOS = ("Free", "Original", "1:1", "4:3", "3:4", "3:2", "2:3", "4:5", "16:9", "9:16")
_CORNERS = ((-1, -1), (1, -1), (-1, 1), (1, 1))
_HANDLE = 9


def _available_copy_path(base: Path) -> Path:
    if not os.path.lexists(base):
        return base
    for number in count(2):
        candidate = base.with_name(f"{base.stem} ({number}){base.suffix}")
        if not os.path.lexists(candidate):
            return candidate


class CropSelection:
    """A rectangle in full-resolution pixels of the current, oriented edit."""

    def __init__(self, size: Size, *, coverage: float = 0.9) -> None:
        self.width, self.height = size
        self.ratio: float | None = None
        self.rect = QRectF()
        self._ratio_area = QRectF(
            self.width * (1 - coverage) / 2,
            self.height * (1 - coverage) / 2,
            self.width * coverage,
            self.height * coverage,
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
    finished = Signal(object, object)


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
    sidebar_width = 306

    def __init__(
        self,
        parent: QWidget,
        canvas: ImageCanvas,
        path: Path,
        pool: QThreadPool,
        limit: QSize,
        *,
        source_roots: tuple[Path, ...] = (),
        library_copy_action: Callable[[Path], tuple[str, bool] | None] | None = None,
        navigate_to_copy: Callable[[Path], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.canvas, self.path, self.pool = canvas, path, pool
        self._source_roots = source_roots
        self._library_copy_action = library_copy_action
        self._navigate_to_copy = navigate_to_copy
        self._active = True
        self.preview: EditPreview | None = None
        self._rendered: Image.Image | None = None
        self.edits: Edits = ()
        self.size: Size = (0, 0)
        self.crop: CropSelection | None = None
        self._selecting_markup = False
        self._saved_options: tuple[Size | None, int] = (None, 92)
        self._last_copy: tuple[Path, Path, str] | None = None
        self._pending_copy: tuple[Path, Path, str] | None = None
        self._revealed_copy: Path | None = None
        self._ratio = "Free"
        self.cancellation: Event | None = None
        self.history = QUndoStack(self)
        self.history.setUndoLimit(64)
        self.history.indexChanged.connect(self._update_controls)
        self.history.cleanChanged.connect(self._update_controls)
        self._button_icons: list[tuple[QPushButton, str]] = []
        self._tab_icons: list[str] = []

        self.setObjectName("editor-toolbar")
        header = QVBoxLayout(self)
        header.setContentsMargins(12, 8, 12, 8)
        toolbar = QHBoxLayout()
        header.addLayout(toolbar)
        self.close_button = self._button(
            "Close editor", self.close_requested.emit, glyph="arrow-left", icon_only=True
        )
        toolbar.addWidget(self.close_button)
        self.undo_button = self._button(
            "Undo", self.history.undo, glyph="editor-undo", icon_only=True
        )
        self.redo_button = self._button(
            "Redo", self.history.redo, glyph="editor-redo", icon_only=True
        )
        self.reset_button = self._button(
            "Reset all", lambda: self._push((), "Reset all"), glyph="refresh-cw", icon_only=True
        )
        self.before_button = self._button(
            "Show original", self._render, glyph="editor-compare", icon_only=True
        )
        self.before_button.setCheckable(True)
        for control in (self.undo_button, self.redo_button, self.reset_button, self.before_button):
            control.setProperty("variant", "ghost")
            toolbar.addWidget(control)
        toolbar.addStretch()
        self.tools_button = self._button(
            "Hide editing tools", self._toggle_tools, glyph="settings", icon_only=True
        )
        self.tools_button.setCheckable(True)
        self.tools_button.setChecked(True)
        toolbar.addWidget(self.tools_button)
        self.save_button = QPushButton("Save")
        self.save_button.setAccessibleName("Save options")
        self.save_button.setProperty("variant", "primary")
        self.save_menu = QMenu(self.save_button)
        self.save_menu.setToolTipsVisible(True)
        self.save_action = self.save_menu.addAction("Save", self.save)
        self.save_action.setToolTip("Save a new version in the last folder used")
        self.save_copy_action = self.save_menu.addAction("Save as copy", self.choose_destination)
        self.save_copy_action.setToolTip("Choose a folder and filename for an edited copy")
        self.copy_image_action = self.save_menu.addAction("Copy image", self.copy_image)
        self.copy_image_action.setToolTip("Copy the edited image to the clipboard")
        self.save_button.setMenu(self.save_menu)
        toolbar.addWidget(self.save_button)
        self.cancel_save_button = self._button("Cancel save", self.cancel_save)
        toolbar.addWidget(self.cancel_save_button)

        work = QHBoxLayout()
        header.addLayout(work)
        self.current_dimensions = QLabel(self)
        self.current_dimensions.setWordWrap(True)
        work.addWidget(self.current_dimensions, 1)
        self.apply_button = self._button("Apply crop", self.apply_crop)
        self.cancel_crop_button = self._button("Cancel crop", self.end_crop)
        self.apply_adjustment = self._button("Apply adjustments", self._apply_adjustment)
        self.cancel_adjustment = self._button("Cancel adjustments", self._cancel_adjustment)
        self.markup_apply = self._button("Apply markup", self._apply_markup)
        self.markup_cancel = self._button("Cancel markup", self.end_crop)
        for apply, cancel in (
            (self.apply_button, self.cancel_crop_button),
            (self.apply_adjustment, self.cancel_adjustment),
            (self.markup_apply, self.markup_cancel),
        ):
            apply.setProperty("variant", "primary")
            work.addWidget(apply)
            work.addWidget(cancel)

        self.result = QWidget(self)
        result_row = QHBoxLayout(self.result)
        result_row.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel(self.result)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        result_row.addWidget(self.status, 1)
        self.reveal_button = self._button(
            "Show in folder", self._reveal_export, glyph="folder-open"
        )
        result_row.addWidget(self.reveal_button)
        self.library_copy_button = self._button("Show in Photos", self._open_library_copy)
        result_row.addWidget(self.library_copy_button)
        header.addWidget(self.result)

        self.tools = QScrollArea(parent)
        self.tools.setObjectName("editor-tools")
        self.tools.setAccessibleName("Photo editing tools")
        self.tools.setFrameShape(QFrame.Shape.NoFrame)
        self.tools.setWidgetResizable(True)
        self.tools.setFixedWidth(self.sidebar_width)
        panel = QWidget()
        panel.setObjectName("editor-tool-panel")
        self.tools.setWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 12)
        self.tabs = QTabWidget(panel)
        self.tabs.setObjectName("editor-tabs")
        self.tabs.setIconSize(QSize(14, 14))
        layout.addWidget(self.tabs, 1)
        sections = self._tool_tab("Crop", "editor-crop")
        sections.setContentsMargins(16, 16, 16, 16)
        sections.setSpacing(10)
        sections.addWidget(self._section_title("Crop ratio"))
        ratios = QGridLayout()
        self.ratio_buttons = {}
        for index, label in enumerate(_RATIOS):
            button = self._button(label, lambda label=label: self.change_ratio(label))
            button.setProperty("editor-ratio", True)
            button.setAccessibleName(f"{label} aspect ratio")
            button.setCheckable(True)
            self.ratio_buttons[label] = button
            ratios.addWidget(button, index // 3, index % 3)
        sections.addLayout(ratios)
        sections.addSpacing(10)
        sections.addWidget(self._section_title("Orientation"))
        transform_grid = QGridLayout()
        self.transforms = []
        for index, (label, operation, glyph) in enumerate(
            (
                ("Rotate left", Image.Transpose.ROTATE_90, "editor-rotate-left"),
                ("Rotate right", Image.Transpose.ROTATE_270, "editor-rotate-right"),
                ("Flip horizontal", Image.Transpose.FLIP_LEFT_RIGHT, "editor-flip-horizontal"),
                ("Flip vertical", Image.Transpose.FLIP_TOP_BOTTOM, "editor-flip-vertical"),
            )
        ):
            button = self._button(
                label,
                lambda op=operation, name=label: self.add_edit(op, name),
                glyph=glyph,
                icon_only=True,
            )
            self.transforms.append(button)
            transform_grid.addWidget(button, 0, index)
        sections.addLayout(transform_grid)
        sections.addStretch()
        self._add_adjust_controls()
        self._add_markup_controls()
        self._add_output_controls()

        self._adjust_timer = QTimer(self)
        self._adjust_timer.setSingleShot(True)
        self._adjust_timer.setInterval(35)
        self._adjust_timer.timeout.connect(self._preview_adjustment)

        for sequence, button in (
            (QKeySequence.StandardKey.Undo, self.undo_button),
            (QKeySequence.StandardKey.Redo, self.redo_button),
        ):
            shortcut = QShortcut(sequence, self)
            shortcut.activated.connect(button.click)
        for sequence, action in (
            (QKeySequence.StandardKey.Save, self.save_action),
            (QKeySequence.StandardKey.SaveAs, self.save_copy_action),
        ):
            shortcut = QShortcut(sequence, self)
            shortcut.activated.connect(action.trigger)
        self.canvas.crop_changed.connect(self._update_controls)
        self.restyle_icons()
        self._status("Preparing photo for editing…")
        self._update_controls()
        size = min(2048, limit.width()), min(2048, limit.height())
        self._run(lambda: load_edit_preview(path, size), self._preview_ready)

    def dock_tools(self, below: bool, height: int) -> None:
        if below:
            self.tools.setMinimumWidth(0)
            self.tools.setMaximumWidth(16777215)
            self.tools.setFixedHeight(max(120, height // 3))
        else:
            self.tools.setMinimumHeight(0)
            self.tools.setMaximumHeight(16777215)
            self.tools.setFixedWidth(self.sidebar_width)

    def _toggle_tools(self) -> None:
        visible = self.tools_button.isChecked()
        label = "Hide editing tools" if visible else "Show editing tools"
        self.tools.setVisible(visible)
        self.tools_button.setAccessibleName(label)
        self.tools_button.setToolTip(label)

    def _button(
        self, text: str, action: Callable, *, glyph: str | None = None, icon_only: bool = False
    ) -> QPushButton:
        button = QPushButton("" if icon_only else text)
        button.clicked.connect(lambda: action())
        if glyph is not None:
            button.setAccessibleName(text)
            button.setToolTip(text)
            button.setIconSize(QSize(18, 18))
            self._button_icons.append((button, glyph))
        if icon_only:
            button.setProperty("editor-icon", True)
            button.setMinimumWidth(38)
        return button

    def restyle_icons(self) -> None:
        colours = tokens()
        for button, glyph in self._button_icons:
            button.setIcon(button_icon(glyph, colours.text, colours.text_disabled, 18))
        for index, glyph in enumerate(self._tab_icons):
            self.tabs.setTabIcon(index, icon(glyph, colours.text_secondary, 14))

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setFont(role_font(14, QFont.Weight.DemiBold))
        return label

    def _tool_tab(self, name: str, glyph: str) -> QVBoxLayout:
        pane = QWidget()
        self.tabs.addTab(pane, name)
        self.tabs.setTabToolTip(self.tabs.count() - 1, name)
        self._tab_icons.append(glyph)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(10, 12, 10, 12)
        return layout

    def _add_adjust_controls(self) -> None:
        page = self._tool_tab("Adjust", "settings")
        self._sliders: dict[str, QSlider] = {}
        for name, limits, default, suffix in (
            ("Straighten", (-150, 150), 0, "°"),
            ("Brightness", (25, 175), 100, "%"),
            ("Contrast", (25, 175), 100, "%"),
            ("Saturation", (0, 200), 100, "%"),
        ):
            row = QHBoxLayout()
            label = QLabel(name)
            value = QLabel(f"{default}{suffix}")
            row.addWidget(label)
            row.addStretch()
            row.addWidget(value)
            page.addLayout(row)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(name)
            slider.setRange(*limits)
            slider.setValue(default)
            slider.valueChanged.connect(
                lambda amount, view=value, unit=suffix: view.setText(
                    f"{amount / 10:.1f}°" if unit == "°" else f"{amount}%"
                )
            )
            slider.valueChanged.connect(self._adjust_changed)
            page.addWidget(slider)
            page.addSpacing(8)
            self._sliders[name] = slider
        self.grayscale = QCheckBox("Grayscale")
        self.grayscale.toggled.connect(self._adjust_changed)
        page.addWidget(self.grayscale)
        page.addStretch()

    def _add_markup_controls(self) -> None:
        page = self._tool_tab("Markup", "pencil")
        self.markup_kind = ChoiceBox()
        self.markup_kind.setAccessibleName("Markup tool")
        self.markup_kind.addItems(("Arrow", "Text", "Solid block", "Pixelate"))
        self.markup_direction = ChoiceBox()
        self.markup_direction.setAccessibleName("Arrow direction")
        self.markup_direction.addItems(ARROW_DIRECTIONS)
        self.markup_color = ChoiceBox()
        self.markup_color.setAccessibleName("Markup color")
        for name, rgb in (
            ("Black", (0, 0, 0)),
            ("White", (255, 255, 255)),
            ("Red", (220, 48, 44)),
            ("Yellow", (255, 221, 65)),
        ):
            self.markup_color.addItem(name, rgb)
        self.markup_text = QLineEdit()
        self.markup_text.setAccessibleName("Annotation text")
        self.markup_text.setPlaceholderText("Enter text")
        self.markup_text.setMaxLength(120)
        self.markup_text.textChanged.connect(self._update_controls)
        self.markup_kind.currentTextChanged.connect(self._update_controls)
        for widget in (
            self.markup_kind,
            self.markup_direction,
            self.markup_color,
            self.markup_text,
        ):
            page.addWidget(widget)
        self.markup_select = self._button("Select area", self._start_markup)
        page.addWidget(self.markup_select)
        page.addStretch()

    def _add_output_controls(self) -> None:
        page = self._tool_tab("Output", "folder-open")
        self.output_dimensions = QLabel()
        self.output_dimensions.setWordWrap(True)
        page.addWidget(self.output_dimensions)
        self.format = ChoiceBox()
        self.format.setAccessibleName("Copy format")
        self.format.addItems(FORMATS)
        self.format.setCurrentText(
            next(
                (
                    name
                    for name, suffixes in FORMATS.items()
                    if self.path.suffix.lower() in suffixes
                ),
                "JPEG",
            )
        )
        self.format.currentTextChanged.connect(self._format_changed)
        label = QLabel("Copy format")
        label.setBuddy(self.format)
        page.addWidget(label)
        page.addWidget(self.format)
        self.resize_copy = QCheckBox("Resize copy")
        self.resize_copy.toggled.connect(self._update_controls)
        page.addWidget(self.resize_copy)
        self.resize_width = QSpinBox()
        self.resize_height = QSpinBox()
        for label, control in (("Width", self.resize_width), ("Height", self.resize_height)):
            caption = QLabel(label)
            caption.setBuddy(control)
            page.addWidget(caption)
            control.setRange(1, 32768)
            control.setSuffix(" px")
            control.setKeyboardTracking(False)
            control.setAccessibleName(f"Output {label.lower()}")
            page.addWidget(control)
        self.keep_aspect = QCheckBox("Lock aspect ratio")
        self.keep_aspect.setChecked(True)
        page.addWidget(self.keep_aspect)
        self.resize_width.valueChanged.connect(
            lambda: self._output_dimension_changed(self.resize_width)
        )
        self.resize_height.valueChanged.connect(
            lambda: self._output_dimension_changed(self.resize_height)
        )
        self.keep_aspect.toggled.connect(lambda: self._output_dimension_changed(self.resize_width))
        self.jpeg_quality = QSpinBox()
        self.jpeg_quality.setRange(1, 100)
        self.jpeg_quality.setValue(92)
        self.jpeg_quality.setSuffix("%")
        self.jpeg_quality.setAccessibleName("JPEG quality")
        label = QLabel("JPEG quality")
        label.setBuddy(self.jpeg_quality)
        page.addSpacing(12)
        page.addWidget(label)
        page.addWidget(self.jpeg_quality)
        page.addStretch()

    def _run(self, run: Callable, finished: Callable) -> None:
        result = _Result()
        result.finished.connect(finished, Qt.ConnectionType.QueuedConnection)

        def work() -> None:
            try:
                output = run()
            except Exception as exc:
                if not isinstance(exc, (OSError, ValueError)):
                    log.exception("Photo editing failed")
                result.finished.emit(None, exc)
            else:
                result.finished.emit(output, None)

        # Let Qt own the callable task without exposing an auto-deleted runnable to PySide.
        self.pool.start(work)

    @Slot(object, object)
    def _preview_ready(self, preview: EditPreview | None, error: Exception | None) -> None:
        if not self._active:
            return
        self.preview = preview
        if preview is None:
            self._status(f"Could not open the editor. {error or ''}".rstrip(), error=True)
        else:
            self._rendered, self.size = preview.image, preview.size
            self._reset_output_size()
            self._render()
            self._status("")
        self._update_controls()

    def _status(self, message: str, *, error: bool = False, saved_path: Path | None = None) -> None:
        self._revealed_copy = saved_path
        self.status.setText(message)
        self.reveal_button.setVisible(saved_path is not None)
        self.update_library_copy_action()
        self.result.setVisible(bool(message))
        set_tone(self.status, "error" if error else "")

    def _export_result(self, path: Path, *, already_saved: bool = False) -> None:
        title = "Copy already saved" if already_saved else "Copy saved"
        text = f"{title} · {path.name}"
        if not any(path.resolve().is_relative_to(root.resolve()) for root in self._source_roots):
            text += "\nTo see this copy in Photos, add its folder as a source."
        self._status(text, saved_path=path)

    def _reveal_export(self) -> None:
        path = self._revealed_copy
        if path is not None and not show_in_explorer(path):
            self._status(f"Could not open the folder for {path.name}.", error=True, saved_path=path)

    def update_library_copy_action(self) -> None:
        path = self._revealed_copy
        action = self._library_copy_action(path) if path and self._library_copy_action else None
        self.library_copy_button.setVisible(action is not None)
        if action is not None:
            label, enabled = action
            self.library_copy_button.setText(label)
            self.library_copy_button.setAccessibleName(label)
            self.library_copy_button.setEnabled(enabled)

    def _open_library_copy(self) -> None:
        if self._revealed_copy is not None and self._navigate_to_copy is not None:
            self._navigate_to_copy(self._revealed_copy)

    def _update_controls(self) -> None:
        selecting = self.crop is not None
        cropping = selecting and not self._selecting_markup
        saving = self.cancellation is not None
        adjusting = self._adjustment() != Adjustments()
        editing = self.preview is not None and not selecting and not saving and not adjusting
        self.tabs.setTabEnabled(0, not adjusting and (not selecting or cropping))
        self.tabs.setTabEnabled(1, not selecting)
        self.tabs.setTabEnabled(2, not cropping and not adjusting)
        self.tabs.setTabEnabled(3, not selecting and not adjusting)
        for widget in self.transforms:
            widget.setEnabled(editing)
        for label, button in self.ratio_buttons.items():
            button.setEnabled(self.preview is not None and not saving and not adjusting)
            button.setChecked(cropping and label == self._ratio)
        for widget in (self.apply_button, self.cancel_crop_button):
            widget.setVisible(cropping)
        self.apply_button.setEnabled(cropping and self.crop.bounds() is not None)
        self.undo_button.setEnabled(editing and self.history.canUndo())
        self.redo_button.setEnabled(editing and self.history.canRedo())
        self.reset_button.setEnabled(editing and bool(self.edits))
        self.before_button.setEnabled(editing and bool(self.edits))
        self.format.setEnabled(editing)
        self.save_button.setEnabled(editing)
        for action in (self.save_action, self.save_copy_action, self.copy_image_action):
            action.setEnabled(editing)
        self.cancel_save_button.setVisible(saving)
        self.save_button.setVisible(not saving)
        self.close_button.setEnabled(not saving)
        for widget in (*self._sliders.values(), self.grayscale):
            widget.setEnabled(self.preview is not None and not selecting and not saving)
        for widget in (self.apply_adjustment, self.cancel_adjustment):
            widget.setVisible(adjusting and not saving)
        kind = self.markup_kind.currentText()
        self.markup_direction.setVisible(kind == "Arrow")
        self.markup_text.setVisible(kind == "Text")
        self.markup_color.setVisible(kind != "Pixelate")
        self.markup_select.setVisible(not self._selecting_markup)
        self.markup_select.setEnabled(editing)
        for widget in (self.markup_apply, self.markup_cancel):
            widget.setVisible(self._selecting_markup)
        self.markup_apply.setEnabled(
            self._selecting_markup
            and self.crop is not None
            and self.crop.bounds() is not None
            and (kind != "Text" or bool(self.markup_text.text().strip()))
        )
        for widget in (
            self.markup_kind,
            self.markup_direction,
            self.markup_color,
            self.markup_text,
        ):
            widget.setEnabled(editing or self._selecting_markup)
        self.resize_copy.setEnabled(editing)
        for widget in (self.resize_width, self.resize_height, self.keep_aspect):
            widget.setEnabled(editing and self.resize_copy.isChecked())
        self.jpeg_quality.setEnabled(editing and self.format.currentText() == "JPEG")
        self._update_dimensions()

    def _format_changed(self) -> None:
        self._render(keep_view=True)
        self._update_controls()

    def _adjustment(self) -> Adjustments:
        return Adjustments(
            self._sliders["Straighten"].value() / 10,
            self._sliders["Brightness"].value(),
            self._sliders["Contrast"].value(),
            self._sliders["Saturation"].value(),
            self.grayscale.isChecked(),
        )

    def _adjust_changed(self) -> None:
        self._adjust_timer.start()
        self._update_controls()

    def _preview_adjustment(self) -> None:
        self.before_button.setChecked(False)
        self._render(keep_view=True)

    def _clear_adjustment(self) -> None:
        for name, slider in self._sliders.items():
            slider.setValue(0 if name == "Straighten" else 100)
        self.grayscale.setChecked(False)
        self._adjust_timer.stop()

    def _apply_adjustment(self) -> None:
        adjustment = self._adjustment()
        self._clear_adjustment()
        self.add_edit(adjustment, "Adjust")

    def _cancel_adjustment(self) -> None:
        self._clear_adjustment()
        self._render(keep_view=True)
        self._update_controls()

    def _start_markup(self) -> None:
        self._selecting_markup = True
        self.start_crop(coverage=0.3)
        self.tabs.setCurrentIndex(2)
        self._update_controls()

    def _apply_markup(self) -> None:
        if self.crop is not None and (bounds := self.crop.bounds()) is not None:
            kind = self.markup_kind.currentText()
            self.add_edit(
                Markup(
                    kind,
                    bounds,
                    self.markup_color.currentData(),
                    self.markup_text.text().strip(),
                    self.markup_direction.currentText(),
                ),
                kind,
            )
            self.end_crop()

    def _reset_output_size(self) -> None:
        if not self.resize_copy.isChecked():
            with QSignalBlocker(self.resize_width), QSignalBlocker(self.resize_height):
                self.resize_width.setValue(self.size[0])
                self.resize_height.setValue(self.size[1])
        else:
            self._match_dimension(self.resize_width)

    def _match_dimension(self, changed: QSpinBox) -> None:
        if not self.resize_copy.isChecked() or not self.keep_aspect.isChecked() or not self.size[0]:
            return
        width, height = self.size
        if changed is self.resize_width:
            other, ratio = self.resize_height, height / width
        else:
            other, ratio = self.resize_width, width / height
        with QSignalBlocker(changed), QSignalBlocker(other):
            if changed.value() * ratio > other.maximum():
                changed.setValue(max(1, int(other.maximum() / ratio)))
            other.setValue(max(1, round(changed.value() * ratio)))

    def _output_dimension_changed(self, changed: QSpinBox) -> None:
        self._match_dimension(changed)
        self._update_dimensions()

    def _update_dimensions(self) -> None:
        if self.preview is None:
            self.current_dimensions.hide()
            self.output_dimensions.clear()
            return
        original = self.before_button.isChecked()
        label = "Original" if original else "Current photo"
        width, height = self.preview.size if original else self.size
        self.current_dimensions.setText(f"{label} · {width:,} × {height:,} px")
        self.current_dimensions.show()
        width, height = self._output_settings()[0] or self.size
        self.output_dimensions.setText(f"Output · {width:,} × {height:,} px")

    def _output_settings(self) -> tuple[Size | None, int]:
        size = self.resize_width.value(), self.resize_height.value()
        quality = self.jpeg_quality.value() if self.format.currentText() == "JPEG" else 92
        return size if self.resize_copy.isChecked() and size != self.size else None, quality

    def _render(self, *, keep_view: bool = False) -> None:
        if self.preview is None or self._rendered is None:
            return
        before = self.before_button.isChecked()
        result = self.preview.image if before else self._rendered
        adjustment = self._adjustment()
        if not before and adjustment != Adjustments():
            result, _ = render_edits(result, self.size, (adjustment,))
        self.canvas.alignment_grid = bool(adjustment.angle) and not before
        label = "Show edits" if before else "Show original"
        self.before_button.setToolTip(label)
        self.before_button.setAccessibleName(label)
        if self.format.currentText() == "JPEG" and result.has_transparency_data:
            result = on_white(result)
        self.canvas.set_image(pil_to_qimage(result), keep_view=keep_view)
        self._update_dimensions()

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
        self._reset_output_size()
        self.before_button.setChecked(False)
        self._render()
        self._update_controls()

    def _push(self, edits: Edits, label: str) -> None:
        if edits != self.edits:
            self.history.push(_EditCommand(self, edits, label))

    def add_edit(self, edit: Edit, label: str) -> None:
        self._push((*self.edits, edit), label)

    def start_crop(self, *, coverage: float = 0.9) -> None:
        if self.before_button.isChecked():
            self.before_button.setChecked(False)
            self._render()
        self.crop = CropSelection(self.size, coverage=coverage)
        self._ratio = "Free"
        self.canvas.set_crop(self.crop)
        self._update_controls()

    def change_ratio(self, label: str) -> None:
        if self.crop is None:
            self.start_crop()
        assert self.crop is not None
        self._ratio = label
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
        self._selecting_markup = False
        self.canvas.set_crop(None)
        self._update_controls()

    def save(self) -> None:
        """Reuse the last export location while keeping every saved version."""
        if self._last_copy is None:
            self.choose_destination()
            return
        last_path, base, last_format = self._last_copy
        format_ = self.format.currentText()
        if (
            format_ == last_format
            and self.history.isClean()
            and self._output_settings() == self._saved_options
            and last_path.is_file()
        ):
            self._export_result(last_path, already_saved=True)
            return
        if base.suffix.lower() not in FORMATS[format_]:
            base = base.with_suffix(FORMATS[format_][0])
        self.export(_available_copy_path(base), format_, base=base)

    def choose_destination(self) -> None:
        if self.before_button.isChecked():
            self.before_button.setChecked(False)
            self._render()
        format_ = self.format.currentText()
        suffixes = FORMATS[format_]
        pattern = " ".join(f"*{suffix}" for suffix in suffixes)
        # Start in Pictures rather than pointing the dialog at the source folder.
        pictures = (
            self._last_copy[0].parent
            if self._last_copy is not None
            else Path(
                QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
            )
        )
        base = pictures / f"{self.path.stem}-edited{suffixes[0]}"
        name = _available_copy_path(base)
        output, _ = QFileDialog.getSaveFileName(
            self,
            "Save as copy",
            str(name),
            f"{format_} ({pattern})",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if output:
            destination = Path(output)
            if not destination.suffix:
                destination = destination.with_suffix(suffixes[0])
            self.export(destination, format_, base=base if destination == name else destination)
        else:
            self._status("Save cancelled.")

    def export(self, destination: Path, format_: str, *, base: Path | None = None) -> None:
        if self.preview is None or self.cancellation is not None:
            return
        cancel = self.cancellation = Event()
        self._pending_copy = destination, base or destination, format_
        path, stamp, edits = self.path, self.preview.stamp, self.edits
        output_size, quality = self._output_settings()
        self.cancel_save_button.setEnabled(True)
        self.cancel_save_button.setText("Cancel save")
        self._status("Saving a copy…")
        self._update_controls()
        self._run(
            lambda: save_edited_copy(
                path,
                destination,
                format_,
                stamp,
                edits,
                cancel,
                output_size=output_size,
                jpeg_quality=quality,
            ),
            self._save_ready,
        )

    def cancel_save(self) -> None:
        if self.cancellation is not None:
            self.cancellation.set()
            self.cancel_save_button.setEnabled(False)
            self._status("Cancelling…")

    def _operation_error(self, error: Exception, destination: Path | None = None) -> str:
        if isinstance(error, FileExistsError):
            return "A file already has that name. Choose a different filename."
        if isinstance(error, FileNotFoundError):
            if not self.path.is_file():
                return "The source photo is missing. Reconnect its folder and try again."
            if destination is not None and not destination.parent.is_dir():
                return "The destination folder is missing. Choose another folder."
        if isinstance(error, OSError) and error.errno == errno.ENOSPC:
            return "The destination is out of space. Free up space or choose another folder."
        return str(error)

    @Slot(object, object)
    def _save_ready(self, saved: bool, error: Exception | None) -> None:
        self.cancellation = None
        pending, self._pending_copy = self._pending_copy, None
        if error:
            detail = self._operation_error(error, pending[0] if pending else None)
            self._status(f"Could not save a copy. {detail}", error=True)
        elif saved and pending is not None:
            self._last_copy = pending
            self.history.setClean()
            self._saved_options = self._output_settings()
            self._export_result(pending[0])
        else:
            self._status("Save cancelled.")
        self._update_controls()

    def copy_image(self) -> None:
        if self.preview is None or self.cancellation is not None:
            return
        cancel = self.cancellation = Event()
        source, stamp, edits = self.path, self.preview.stamp, self.edits
        size, _ = self._output_settings()
        self.cancel_save_button.setText("Cancel copy")
        self.cancel_save_button.setEnabled(True)
        self._status("Copying image…")
        self._update_controls()

        def render() -> QImage:
            result = render_clipboard_image(source, stamp, edits, size)
            return QImage() if cancel.is_set() else pil_to_qimage(result)

        self._run(render, self._copy_ready)

    @Slot(object, object)
    def _copy_ready(self, image: QImage | None, error: Exception | None) -> None:
        cancel, self.cancellation = self.cancellation, None
        if cancel is not None and cancel.is_set():
            self._status("Copy cancelled.")
        elif error or image is None or image.isNull():
            detail = self._operation_error(error) if error else ""
            self._status(f"Could not copy the image. {detail}".rstrip(), error=True)
        else:
            QApplication.clipboard().setImage(image)
            self._status("Image copied to clipboard.")
        self._update_controls()

    def can_leave(self) -> bool:
        if self.cancellation is not None:
            return False
        if (
            self.crop is None
            and self._adjustment() == Adjustments()
            and self.history.isClean()
            and self._output_settings() == self._saved_options
        ):
            return True
        return confirm_destructive(
            self,
            "Close editor and discard changes?",
            "Your unfinished edits will be lost. Choose Cancel to keep editing.",
            "Close editor",
        )

    def finish(self) -> None:
        self._active = False
        self._adjust_timer.stop()
        self.canvas.alignment_grid = False
        self.canvas.set_crop(None)
        self.canvas.crop_changed.disconnect(self._update_controls)
        self.history.clear()  # releases commands referring to this editor
        self.tools.hide()
        self.tools.deleteLater()
        self.hide()
        self.deleteLater()
