"""A person's face crops: the collapsible Faces section at the top of their photos and the
Review suggestions dialog (face recognition plan, "Person view"). No database access: the
window passes faces in and listens for what the user decided."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QTransform,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from imagory.db import FaceCrop, FaceSuggestion, PersonFace
from imagory.ui import theme
from imagory.ui.icons import icon
from imagory.ui.people_page import draw_cover
from imagory.ui.photo_grid import ThumbnailProvider

STRIP_CROP = 64
SUGGESTED_CONFIRMED = 15  # confirmed faces that make matching reliable
REVIEW_CROP, REVIEW_COLUMNS, PAGE_SIZE = 96, 7, 50
RADIUS = 8
HEADER_HEIGHT = 44


class _CropTile(QWidget):
    """A face crop that can take focus and be clicked. Subclasses draw their marks on top."""

    clicked = Signal(object)  # the keyboard modifiers held during the click

    def __init__(self, crop: FaceCrop, index: int, crops: ThumbnailProvider, side: int) -> None:
        super().__init__()
        self.crop, self.index, self.crops = crop, index, crops
        self.setFixedSize(side, side)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit(event.modifiers())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit(event.modifiers())
        else:
            super().keyPressEvent(event)

    def paint_crop(self, painter: QPainter) -> QRectF:
        """Draw the crop and return the outline rectangle for marks."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pixmap = self.crops.thumbnail(self.index, self.crop)
        draw_cover(painter, self.rect(), pixmap, "?", self.palette(), RADIUS)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        return QRectF(self.rect()).adjusted(1, 1, -1, -1)

    def paint_focus(self, painter: QPainter, outline: QRectF) -> None:
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.tokens().focus), 1, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(outline.adjusted(4, 4, -4, -4), RADIUS, RADIUS)


class _StripCrop(_CropTile):
    def __init__(self, face: PersonFace, index: int, crops: ThumbnailProvider) -> None:
        super().__init__(face.crop, index, crops, STRIP_CROP)
        self.auto = face.assignment == "auto"
        self.selected = False
        self.setAccessibleName(f"Face {index + 1}")
        if self.auto:
            self.setToolTip("Found by face recognition")

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        outline = self.paint_crop(painter)
        if self.selected:
            painter.setPen(QPen(QColor(theme.tokens().accent), 3))
            painter.drawRoundedRect(outline.adjusted(1, 1, -1, -1), RADIUS, RADIUS)
        elif self.auto:
            pen = QPen(self.palette().placeholderText().color(), 1.5, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(outline, RADIUS, RADIUS)
        self.paint_focus(painter, outline)


class FacesStrip(QFrame):
    """The "Faces" section above a person's photos: a header with the counts, which opens one
    row of their face crops and its actions. Collapsed at first; hidden without faces."""

    rejectRequested = Signal(list)  # face ids: "Not <name>"
    coverRequested = Signal(int)  # face id: "Use as cover"
    reviewRequested = Signal()

    def __init__(self, crops: ThumbnailProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("faces-strip")
        self.setProperty("card", "true")
        self.crops = crops
        self._tiles: list[_StripCrop] = []
        self._anchor: int | None = None
        self._enabled = True
        self._suggestions: int | None = None
        self.expanded = False
        self.header_button = QPushButton(self)
        self.header_button.setProperty("nav", "true")
        self.header_button.setFixedHeight(HEADER_HEIGHT)
        self.header_button.clicked.connect(lambda: self.set_expanded(not self.expanded))
        self.body = QWidget(self)
        self.hint = QLabel(self.body)
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.review_button = QPushButton("Review suggestions", self.body)
        self.review_button.setToolTip("Faces that look like this person, to confirm or reject")
        self.review_button.clicked.connect(self.reviewRequested)
        self.reject_button = QPushButton(self.body)
        self.reject_button.setToolTip("Take the selected faces off this person")
        self.reject_button.clicked.connect(lambda: self.rejectRequested.emit(self.selected_ids()))
        self.cover_button = QPushButton("Use as cover", self.body)
        self.cover_button.setToolTip("Show the selected face as this person's picture")
        self.cover_button.clicked.connect(lambda: self.coverRequested.emit(self.selected_ids()[0]))
        self._row = QHBoxLayout()
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(8)
        self._row.addStretch(1)
        row_holder = QWidget()
        row_holder.setLayout(self._row)
        self.scroll = QScrollArea(self.body)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setWidget(row_holder)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(STRIP_CROP + 14)  # room for the horizontal scroll bar
        for widget in (self.scroll.viewport(), row_holder):
            widget.setAutoFillBackground(False)  # the card shows through
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        for button in (self.review_button, self.reject_button, self.cover_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(16, 4, 16, 16)
        body.setSpacing(8)
        body.addWidget(self.hint)
        body.addWidget(self.scroll)
        body.addLayout(buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        layout.addWidget(self.header_button)
        layout.addWidget(self.body)
        self.set_expanded(False)
        self.setVisible(False)
        self._refresh_buttons()
        crops.ready.connect(self._on_crop_ready)

    def set_person(self, name: str, faces: Sequence[PersonFace]) -> None:
        """Show the faces; those still present stay selected (the section is rebuilt after
        every edit and grid reload)."""
        kept = {t.crop.face_id for t in self._tiles if t.selected}
        anchor = self._tiles[self._anchor].crop.face_id if self._anchor is not None else None
        for tile in self._tiles:
            tile.deleteLater()
        self._tiles = []
        self._anchor = None
        for i, face in enumerate(faces):
            tile = _StripCrop(face, i, self.crops)
            tile.selected = face.crop.face_id in kept
            if face.crop.face_id == anchor:
                self._anchor = i
            tile.clicked.connect(lambda mods, t=tile: self._on_click(t, mods))
            self._row.insertWidget(i, tile)
            self._tiles.append(tile)
        self.reject_button.setText(f"Not {name}".replace("&", "&&"))
        confirmed = sum(f.assignment == "confirmed" for f in faces)
        self.hint.setText(
            f"Confirm {SUGGESTED_CONFIRMED} faces for better matching ({confirmed} so far). "
            "Review suggestions is a quick way to add more."
        )
        self.hint.setVisible(0 < confirmed < SUGGESTED_CONFIRMED)
        self.setVisible(bool(faces))
        self._label_header()
        self._refresh_buttons()

    def set_suggestions(self, count: int | None) -> None:
        """How many suggestions there are, or None while that is unknown."""
        self._suggestions = count
        self._label_header()

    def set_expanded(self, expanded: bool) -> None:
        self.expanded = expanded
        self.body.setVisible(expanded)
        self.header_button.setToolTip("Hide the faces" if expanded else "Show the faces")
        self._tint()

    def set_actions_enabled(self, enabled: bool) -> None:
        """Edits are locked while results are applied."""
        self._enabled = enabled
        self._refresh_buttons()

    def _label_header(self) -> None:
        faces = len(self._tiles)
        parts = ["Faces", "1 face" if faces == 1 else f"{faces:,} faces"]
        if self._suggestions == 0:
            parts.append("no suggestions")
        elif self._suggestions == 1:
            parts.append("1 suggestion to review")
        elif self._suggestions is not None:
            parts.append(f"{self._suggestions:,} suggestions to review")
        self.header_button.setText("  ·  ".join(parts))

    def _tint(self) -> None:
        chevron = icon("chevron-right", theme.tokens().text_secondary, 16)
        if self.expanded:  # points down
            chevron = QIcon(chevron.pixmap(16, 16).transformed(QTransform().rotate(90)))
        self.header_button.setIcon(chevron)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "header_button"):
            self._tint()

    def _on_crop_ready(self, _index: int) -> None:
        for tile in self._tiles:
            tile.update()

    def tiles(self) -> list[_StripCrop]:
        return list(self._tiles)

    def selected_ids(self) -> list[int]:
        return [t.crop.face_id for t in self._tiles if t.selected]

    def context_menu(self, tile: _StripCrop) -> QMenu:
        menu = QMenu(self)
        cover = QAction("Use as cover", menu)
        cover.setEnabled(self._enabled)
        cover.triggered.connect(lambda: self.coverRequested.emit(tile.crop.face_id))
        menu.addAction(cover)
        return menu

    def _on_click(self, tile: _StripCrop, modifiers: Qt.KeyboardModifier) -> None:
        index = self._tiles.index(tile)
        if modifiers & Qt.KeyboardModifier.ShiftModifier and self._anchor is not None:
            low, high = sorted((self._anchor, index))
            for i, other in enumerate(self._tiles):
                other.selected = low <= i <= high
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            tile.selected = not tile.selected
            self._anchor = index
        else:
            for other in self._tiles:
                other.selected = other is tile
            self._anchor = index
        for other in self._tiles:
            other.update()
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        selected = len(self.selected_ids())
        self.reject_button.setEnabled(self._enabled and selected > 0)
        self.cover_button.setEnabled(self._enabled and selected == 1)
        self.review_button.setEnabled(self._enabled and any(not t.auto for t in self._tiles))

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        for tile in self._tiles:
            if tile.rect().contains(tile.mapFromGlobal(event.globalPos())):
                self.context_menu(tile).exec(event.globalPos())
                return


class _ReviewCrop(_CropTile):
    """A suggested face or group with an answer."""

    def __init__(self, suggestion: FaceSuggestion, index: int, crops: ThumbnailProvider) -> None:
        super().__init__(suggestion.crop, index, crops, REVIEW_CROP)
        self.suggestion = suggestion
        count = len(suggestion.face_ids)
        self.count_text = "1 face" if count == 1 else f"{count:,} faces"
        self.answer: bool | None = None
        self._set_tip()

    def cycle(self) -> None:
        self.answer = {None: True, True: False, False: None}[self.answer]
        self._set_tip()
        self.update()

    def _set_tip(self) -> None:
        label = {None: "Not answered", True: "Yes, this is them", False: "No, not them"}
        self.setToolTip(f"{self.count_text}. {label[self.answer]}. Click to change.")
        self.setAccessibleName(f"{self.count_text}. {label[self.answer]}.")

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        outline = self.paint_crop(painter)
        if self.answer is not None:
            t = theme.tokens()
            # The tick and cross carry the answer for colour-blind users.
            colour = QColor(t.success if self.answer else t.error)
            veil = QColor(colour)
            veil.setAlpha(60 if self.answer else 110)
            painter.setBrush(veil)
            painter.setPen(QPen(colour, 3))
            painter.drawRoundedRect(outline.adjusted(1, 1, -1, -1), RADIUS, RADIUS)
            badge = QRectF(self.width() - 26, 4, 22, 22)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            painter.drawEllipse(badge)
            mark = icon("check" if self.answer else "x", t.surface, 14)
            mark.paint(painter, badge.toRect().adjusted(4, 4, -4, -4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        self.paint_focus(painter, outline)


class ReviewSuggestionsDialog(QDialog):
    """Suggested faces and groups for a named person, best first, 50 to a page."""

    answered = Signal(list, list)  # accepted and rejected FaceSuggestions on one page

    def __init__(self, name: str, crops: ThumbnailProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Review suggestions for {name}")
        self.resize(REVIEW_COLUMNS * (REVIEW_CROP + 8) + 60, 620)
        self.crops = crops
        self._suggestions: list[FaceSuggestion] = []
        self._page = 0
        self._tiles: list[_ReviewCrop] = []
        self._busy = False
        self.intro = QLabel(
            f"Is this <b>{escape(name)}</b>? Click a preview once for Yes, twice for No, "
            "or three times to skip. Your answer applies to every face in the group.",
            self,
        )
        self.intro.setWordWrap(True)
        self.busy = QLabel(self)
        self.busy.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty = QLabel(f"No more suggestions for {name}.", self)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("muted")
        self.grid_holder = QWidget()
        self.grid = QGridLayout(self.grid_holder)
        self.grid.setSpacing(8)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll = QScrollArea(self)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setWidget(self.grid_holder)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.page_label = QLabel(self)
        self.done_button = QPushButton("Done", self)
        self.done_button.setDefault(True)
        self.done_button.clicked.connect(self._done)
        close = QPushButton("Close", self)
        close.setAutoDefault(False)  # only Done is the default, even when Close has focus
        close.clicked.connect(self.reject)
        footer = QHBoxLayout()
        footer.addWidget(self.page_label, 1)
        footer.addWidget(close)
        footer.addWidget(self.done_button)
        layout = QVBoxLayout(self)
        for widget in (self.intro, self.busy, self.empty, self.scroll):
            layout.addWidget(widget)
        layout.addLayout(footer)
        crops.ready.connect(self._on_crop_ready)  # a method, so it goes with the dialog
        self._refresh()

    def set_busy(self, text: str | None) -> None:
        """Show ``text`` while the helper ranks; None hides it."""
        self.busy.setText(text or "")
        self._busy = text is not None
        self._refresh()

    def set_candidates(self, suggestions: Sequence[FaceSuggestion]) -> None:
        self._suggestions = list(suggestions)
        self._page = 0
        self._show_page()

    def tiles(self) -> list[_ReviewCrop]:
        return list(self._tiles)

    def _pages(self) -> int:
        return -(-len(self._suggestions) // PAGE_SIZE)

    def _show_page(self) -> None:
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        start = self._page * PAGE_SIZE
        self._tiles = []
        for i, suggestion in enumerate(self._suggestions[start : start + PAGE_SIZE]):
            tile = _ReviewCrop(suggestion, i, self.crops)
            tile.clicked.connect(lambda _mods, t=tile: t.cycle())
            card = QWidget()
            column = QVBoxLayout(card)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(4)
            count = QLabel(tile.count_text)
            count.setObjectName("muted")
            count.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(tile)
            column.addWidget(count)
            self.grid.addWidget(card, i // REVIEW_COLUMNS, i % REVIEW_COLUMNS)
            self._tiles.append(tile)
        self.scroll.verticalScrollBar().setValue(0)
        self._refresh()

    def _refresh(self) -> None:
        has = bool(self._tiles)
        self.busy.setVisible(self._busy)
        self.empty.setVisible(not has and not self._busy)
        for widget in (self.intro, self.scroll, self.done_button):
            widget.setVisible(has)
        self.page_label.setText(f"Page {self._page + 1} of {self._pages()}" if has else "")

    def _on_crop_ready(self, _index: int) -> None:
        for tile in self._tiles:
            tile.update()

    def _done(self) -> None:
        yes = [t.suggestion for t in self._tiles if t.answer is True]
        no = [t.suggestion for t in self._tiles if t.answer is False]
        self.answered.emit(yes, no)
        if self._page + 1 < self._pages():
            self._page += 1
            self._show_page()
        else:
            self.accept()
