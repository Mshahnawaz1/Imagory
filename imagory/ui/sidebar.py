"""The left sidebar: page navigation (docs/ui-revamp.md §3). No database access.

Groups "Library" (Photos, People, Albums) and "Manage" (Sources, Clean up Takeout, Trash), then the
footer: the activity item, Settings and the Collapse sidebar row. It collapses to a 56 px icon
strip without moving anything vertically; every icon stays at x = 19.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from imagory.ui import theme
from imagory.ui.activity import Activity
from imagory.ui.fonts import role_font
from imagory.ui.icons import app_icon, icon

WIDTH = 232
STRIP_WIDTH = 56
ANIMATION_MS = 160
ICON_SIZE = 18
ROW_HEIGHT = 36
HEADING_HEIGHT = 28

# (key, label, Lucide icon) per group; the keys are what pageRequested sends.
GROUPS = (
    ("Library", (("photos", "Photos", "image"), ("people", "People", "users"),
                 ("albums", "Albums", "book-image"))),
    ("Manage", (("sources", "Sources", "folder"), ("cleanup", "Clean up Takeout", "sparkles"),
                ("trash", "Trash", "trash-2"))),
)  # fmt: skip
SETTINGS = ("settings", "Settings", "settings")
SHORTCUTS = {"settings": "Ctrl+,"}


class NavRow(QPushButton):
    """One page link: an icon, its label and, for Photos, a count on the right."""

    def __init__(self, key: str, label: str, icon_name: str, parent: QWidget) -> None:
        super().__init__(label, parent)
        self.key = key
        self.label = label
        self.icon_name = icon_name
        self.setProperty("nav", "true")
        self.setCheckable(True)
        self.setFixedHeight(ROW_HEIGHT)
        self.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.setFont(role_font(13, QFont.Weight.Medium))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(label)
        shortcut = SHORTCUTS.get(key)
        self.setToolTip(f"{label} ({shortcut})" if shortcut else label)
        self.count = QLabel(self)
        self.count.setObjectName("muted")
        self.count.setFont(role_font(12))
        self.count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.count.setVisible(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 12, 0)
        row.addStretch(1)
        row.addWidget(self.count)

    def nextCheckState(self) -> None:
        """A click doesn't check the row: the window does once the page shows."""

    def set_label_shown(self, shown: bool) -> None:
        self.setText(self.label if shown else "")
        self.count.setVisible(shown and bool(self.count.text()))

    def tint(self) -> None:
        t = theme.tokens()
        both = QIcon()
        for colour, state in (
            (t.text_secondary, QIcon.State.Off),
            (t.selected_text, QIcon.State.On),
        ):
            pixmap = icon(self.icon_name, colour, ICON_SIZE).pixmap(ICON_SIZE, ICON_SIZE)
            both.addPixmap(pixmap, QIcon.Mode.Normal, state)
        self.setIcon(both)


class _Heading(QWidget):
    """A group heading. In the strip it becomes a hairline of the same height."""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedHeight(HEADING_HEIGHT)
        self.label = QLabel(text, self)
        self.label.setObjectName("sidebar-heading")
        self.label.setFont(role_font(12))
        self.line = QFrame(self)
        self.line.setObjectName("hairline")
        self.line.setFixedHeight(1)
        self.line.setVisible(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(11, 0, 8, 0)
        row.addWidget(self.label)
        row.addWidget(self.line, 1)

    def set_label_shown(self, shown: bool) -> None:
        self.label.setVisible(shown)
        self.line.setVisible(not shown)


class Sidebar(QFrame):
    """Page links; the window opens the pages and tells it which one is current."""

    pageRequested = Signal(str)  # the key of the row clicked
    collapseRequested = Signal()

    def __init__(self, activity: Activity, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(WIDTH)
        self.activity = activity
        self.collapsed = False
        self.rows: dict[str, NavRow] = {}
        self._headings: list[_Heading] = []
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(ANIMATION_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(lambda width: self.setFixedWidth(int(width)))

        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(2)
        column.addWidget(self._header())
        for title, rows in GROUPS:
            heading = _Heading(title, self)
            self._headings.append(heading)
            column.addSpacing(6)
            column.addWidget(heading)
            for key, label, icon_name in rows:
                column.addWidget(self._row(key, label, icon_name))
        column.addStretch(1)
        column.addWidget(activity)
        column.addWidget(self._row(*SETTINGS))
        self.collapse_row = NavRow("collapse", "Collapse sidebar", "panel-left-close", self)
        self.collapse_row.setCheckable(False)
        self.collapse_row.clicked.connect(self.collapseRequested)
        column.addWidget(self.collapse_row)
        self._tint()
        self._show_labels(True)

    def _header(self) -> QWidget:
        """The app mark and name; the mark keeps its place and size in the strip."""
        header = QWidget(self)
        header.setFixedHeight(ROW_HEIGHT + 8)
        logo = QLabel(header)
        logo.setPixmap(app_icon().pixmap(24, 24))
        logo.setObjectName("sidebar-logo")
        logo.setFixedSize(24, 24)
        self._name = QLabel("Imagory", header)
        self._name.setFont(role_font(16, QFont.Weight.DemiBold))
        row = QHBoxLayout(header)
        row.setContentsMargins(8, 0, 0, 0)  # centres the 24 px mark on the 18 px icons
        row.setSpacing(10)
        row.addWidget(logo)
        row.addWidget(self._name)
        row.addStretch(1)  # stays when the name hides, so the mark never re-centres
        return header

    def _row(self, key: str, label: str, icon_name: str) -> NavRow:
        row = NavRow(key, label, icon_name, self)
        row.clicked.connect(lambda _checked=False, k=key: self.pageRequested.emit(k))
        self.rows[key] = row
        return row

    # --- public API ----------------------------------------------------------------------

    def set_current(self, key: str | None) -> None:
        """Highlight the page shown (``None``: none of these pages)."""
        for row_key, row in self.rows.items():
            row.setChecked(row_key == key)

    def set_photo_count(self, count: int | None) -> None:
        """The Photos row's count; ``None`` hides it."""
        row = self.rows["photos"]
        row.count.setText("" if count is None else f"{count:,}")
        row.set_label_shown(not self.collapsed)

    def set_collapsed(self, collapsed: bool, animate: bool = True) -> None:
        """Become the icon strip, or the labelled sidebar again, over ``ANIMATION_MS``."""
        if collapsed == self.collapsed:
            return
        self.collapsed = collapsed
        self._show_labels(not collapsed)
        target = STRIP_WIDTH if collapsed else WIDTH
        self._animation.stop()
        if animate:
            self._animation.setStartValue(self.width())
            self._animation.setEndValue(target)
            self._animation.start()
        else:
            self.setFixedWidth(target)

    # --- internals -----------------------------------------------------------------------

    def _show_labels(self, shown: bool) -> None:
        self._name.setVisible(shown)
        for heading in self._headings:
            heading.set_label_shown(shown)
        for row in (*self.rows.values(), self.collapse_row):
            row.set_label_shown(shown)
        self.activity.set_collapsed(not shown)
        self.collapse_row.label = "Collapse sidebar" if shown else "Expand sidebar"
        self.collapse_row.icon_name = "panel-left-close" if shown else "panel-left-open"
        self.collapse_row.setText(self.collapse_row.label if shown else "")
        self.collapse_row.setToolTip(f"{self.collapse_row.label} (Ctrl+B)")
        self.collapse_row.setAccessibleName(self.collapse_row.label)
        self.collapse_row.tint()

    def _tint(self) -> None:
        for row in (*self.rows.values(), self.collapse_row):
            row.tint()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()
