"""The page header (docs/ui-revamp.md §3, §6.1): one 56 px row with the title and count, an
optional breadcrumb, a slot for search, Filter, ⓘ and ⋯ (the page's own QMenu).

While photos are selected it becomes the action bar: ✕, "3 selected" and the actions set with
``set_selection_actions``. No database access.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QWidget,
)

from imagory.ui import theme
from imagory.ui.fonts import role_font
from imagory.ui.icons import icon

HEIGHT = 56


def _icon_button(parent: QWidget, name: str, tip: str) -> QToolButton:
    button = QToolButton(parent)
    button.setObjectName("header-icon")
    button.setProperty("icon_name", name)
    button.setFixedSize(32, 32)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    return button


class PageHeader(QWidget):
    breadcrumbClicked = Signal()
    selectionCleared = Signal()  # ✕ in the action bar

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page-header")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(HEIGHT)
        self._stack = QStackedWidget(self)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._stack)

        normal = QWidget(self)
        self.breadcrumb = QToolButton(normal)
        self.breadcrumb.setObjectName("breadcrumb")
        self.breadcrumb.setFont(role_font(13, QFont.Weight.Medium))
        self.breadcrumb.clicked.connect(self.breadcrumbClicked)
        self._slash = QLabel("/", normal)
        self._slash.setObjectName("muted")
        self.title = QLabel(normal)
        self.title.setObjectName("page-title")
        self.title.setFont(role_font(20, QFont.Weight.DemiBold))
        self.count = QLabel(normal)
        self.count.setObjectName("muted")
        self.count.setFont(role_font(12))
        self.search_slot = QWidget(normal)
        self.search_slot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        slot_row = QHBoxLayout(self.search_slot)
        slot_row.setContentsMargins(0, 0, 0, 0)
        slot_row.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.filter_button = _icon_button(normal, "filter", "Filter")
        self.filter_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.filter_button.setText("Filter")
        self.filter_button.setFixedWidth(84)
        self.info_button = _icon_button(normal, "info", "Info (I)")
        self.info_button.setCheckable(True)
        self.more_button = _icon_button(normal, "ellipsis", "More")
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        for button in (self.filter_button, self.info_button, self.more_button):
            button.setVisible(False)  # each page shows the ones it uses
        row = QHBoxLayout(normal)
        row.setContentsMargins(24, 0, 16, 0)
        row.setSpacing(8)
        row.addWidget(self.breadcrumb)
        row.addWidget(self._slash)
        row.addWidget(self.title)
        row.addWidget(self.count)
        row.addSpacing(8)
        row.addWidget(self.search_slot, 1)
        self._page_widgets = QHBoxLayout()
        row.addLayout(self._page_widgets)
        row.addWidget(self.filter_button)
        row.addWidget(self.info_button)
        row.addWidget(self.more_button)
        self._stack.addWidget(normal)

        selection = QWidget(self)
        self.clear_button = _icon_button(selection, "x", "Clear selection (Esc)")
        self.clear_button.clicked.connect(self.selectionCleared)
        self.selected_label = QLabel(selection)
        self.selected_label.setFont(role_font(16, QFont.Weight.DemiBold))
        self._actions_row = QHBoxLayout()
        self._actions_row.setSpacing(4)
        row = QHBoxLayout(selection)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(8)
        row.addWidget(self.clear_button)
        row.addWidget(self.selected_label)
        row.addStretch(1)
        row.addLayout(self._actions_row)
        self._stack.addWidget(selection)

        self.set_title("")
        self._tint()

    # --- public API ----------------------------------------------------------------------

    def set_title(self, title: str, count: str = "", breadcrumb: str | None = None) -> None:
        """The page's title, its count text, and a breadcrumb back to ``breadcrumb``."""
        self.title.setText(title)
        self.set_count(count)
        self.breadcrumb.setText(f"‹ {breadcrumb}" if breadcrumb else "")
        self.breadcrumb.setVisible(bool(breadcrumb))
        self._slash.setVisible(bool(breadcrumb))

    def set_count(self, text: str) -> None:
        self.count.setText(text)

    def set_search_widget(self, widget: QWidget | None) -> None:
        """Put ``widget`` in the search slot (``None`` empties it; the widget is kept)."""
        layout = self.search_slot.layout()
        while layout.count():
            old = layout.takeAt(0).widget()
            if old is not None and old is not widget:
                old.setParent(None)
        if widget is not None:
            layout.addWidget(widget)
            widget.show()

    def add_page_widget(self, widget: QWidget) -> None:
        """A page's own buttons, before Filter, ⓘ and ⋯, hidden until the caller shows them."""
        self._page_widgets.addWidget(widget)
        widget.hide()

    def add_icon_button(self, name: str, tip: str) -> QToolButton:
        """Like :meth:`add_page_widget`, for a new icon button in the header's style."""
        button = _icon_button(self, name, tip)
        self.add_page_widget(button)
        self._tint()
        return button

    def set_menu(self, menu: QMenu | None) -> None:
        """The page's ⋯ menu; ``None`` hides ⋯."""
        self.more_button.setMenu(menu)
        self.more_button.setVisible(menu is not None)

    def set_selection(self, count: int) -> None:
        """Become the action bar while ``count`` photos are selected, else the header."""
        self.selected_label.setText(f"{count:,} selected")
        self._stack.setCurrentIndex(1 if count else 0)

    def in_selection_mode(self) -> bool:
        return self._stack.currentIndex() == 1

    def set_selection_actions(self, actions: Iterable[QAction]) -> None:
        """The action bar's buttons, one per action (they follow its text and enabled state).
        An action with an ``icon_name`` property gets that icon in the header's tint, and one
        with a menu opens it on click."""
        while self._actions_row.count():
            old = self._actions_row.takeAt(0).widget()
            if old is not None:
                old.deleteLater()
        for action in actions:
            button = QToolButton(self)
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            if action.menu() is not None:
                button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            self._actions_row.addWidget(button)
        self._tint()

    def selection_actions(self) -> list[QAction]:
        row = self._actions_row
        return [row.itemAt(i).widget().defaultAction() for i in range(row.count())]

    # --- internals -----------------------------------------------------------------------

    def _tint(self) -> None:
        colour = theme.tokens().text_secondary
        for button in self.findChildren(QToolButton, "header-icon"):
            button.setIcon(icon(button.property("icon_name"), colour, 16))
        for button in self.findChildren(QToolButton):
            action = button.defaultAction()
            if action is not None and action.property("icon_name"):
                action.setIcon(icon(action.property("icon_name"), colour, 16))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()
